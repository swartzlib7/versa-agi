#!/usr/bin/env python3
"""
sync_skills.py

Deploy shipped skills to all active agents. Executed by setup.sh during the
--update flow (behind the operator prompt).

1. Sub-agents — `agictl agent deploy-skills <name>` per active agent
   (rsync --delete mirror; excludes coa_only and agent-created skills).
2. COA — merge shipped skills into the COA skills dir (never --delete;
   the dir also holds agent_created and override skills that must survive).

Poise deployment lives in sync_poise.py (runs unconditionally in both setup
flows). The skills DB registry is reconciled by reconcile_skills_db.py.
Requires root.
"""

import os
import pwd
import re
import sys
import sqlite3
import subprocess
import glob
import shutil

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)
import db_connect  # noqa: E402
import system_accounts  # noqa: E402


def retired_shipped_skills(core_infra):
    """Names in config/retired_skills.txt: shipped skills that left the product.

    One name per line, without ".md"; "#" starts a comment. setup.sh reads the
    same file.
    """
    names = []
    path = os.path.join(core_infra, "config", "retired_skills.txt")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                name = line.split("#", 1)[0].strip()
                if name and re.fullmatch(r"[A-Za-z0-9_]+", name) and name not in names:
                    names.append(name)
    except OSError:
        pass
    return names


def _owner_name(path):
    try:
        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (OSError, KeyError):
        return ""


def coa_wrote_skill(agents_db, name):
    """Whether the registry holds a skill of this name that the product did not ship.

    True: a row whose origin is not 'shipped' (a skill COA wrote). False: no such
    row. None: the registry cannot be read (no file, no table), and the caller
    falls back to the file's owner. setup.sh asks the same question.
    """
    if not os.path.isfile(agents_db):
        return None
    try:
        conn = db_connect.connect_compat(agents_db, timeout=5)
        try:
            row = conn.execute(
                "SELECT 1 FROM skills WHERE name=? AND origin!='shipped' LIMIT 1", (name,)
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    return row is not None


def remove_retired_coa_copies(coa_skills_dest, core_infra, shipped_md_names, shipped_dir_names,
                              agents_db, watchdog_user):
    """Take retired shipped skills out of COA's folder; return the names taken out.

    COA's merge is never --delete, so a skill that left the product would stay.
    The registry tells setup's copy from a skill COA wrote under the same name:
    that one stays. The owner alone cannot tell them apart, because setup's
    deploy of the COA environment re-owned the whole folder to COA before
    3.17.1 (SLP-10); it decides only when the registry cannot be read.
    A folder goes with its file, or when no file of that name is left.
    """
    removed = []
    for retired_stem in retired_shipped_skills(core_infra):
        retired_md = f"{retired_stem}.md"
        if retired_md in shipped_md_names:
            continue
        retired_path = os.path.join(coa_skills_dest, retired_md)
        retired_dir_path = os.path.join(coa_skills_dest, retired_stem)
        if not os.path.isfile(retired_path) and not os.path.isdir(retired_dir_path):
            continue
        coa_wrote = coa_wrote_skill(agents_db, retired_stem)
        if coa_wrote:
            continue
        if os.path.isfile(retired_path):
            if coa_wrote is None and _owner_name(retired_path) != watchdog_user:
                continue
            os.remove(retired_path)
        if retired_stem not in shipped_dir_names and os.path.isdir(retired_dir_path):
            shutil.rmtree(retired_dir_path)
        removed.append(retired_stem)
    return removed


def sync():
    if os.geteuid() != 0:
        print("sync_skills requires root privileges.")
        sys.exit(1)

    core_infra = system_accounts.core_infra()

    if not os.path.isdir(core_infra):
        print(f"Core infra not found at {core_infra}")
        sys.exit(1)

    import configparser
    ini = configparser.ConfigParser()
    setup_ini_path = "/etc/versa-agi/setup.ini"
    if not os.path.isfile(setup_ini_path):
        setup_ini_path = os.path.join(os.path.dirname(core_infra), "setup.ini")

    ini.read(setup_ini_path)
    watchdog_user = ini.get("users", "watchdog", fallback="") or system_accounts.watchdog_user()
    coa_user = ini.get("users", "coa", fallback="") or system_accounts.coa_user()

    results = {
        "skills_deployed_to": [],
        "errors": []
    }

    # 1. Sync skills to active sub-agents via agictl (single rsync implementation)
    agents_db = os.getenv("AGICTL_AGENTS_DB", "/var/lib/versa-agi/agents.db")
    try:
        conn = db_connect.connect_compat(agents_db, timeout=5)
        conn.row_factory = sqlite3.Row
        active_agents = conn.execute(
            "SELECT name FROM agents WHERE status != 'removed' AND name NOT IN (?, ?)",
            (watchdog_user, coa_user)
        ).fetchall()
        conn.close()

        for agent in active_agents:
            name = agent["name"]
            try:
                res = subprocess.run(
                    ["/usr/local/bin/agictl", "agent", "deploy-skills", name],
                    capture_output=True, text=True
                )
                if res.returncode == 0:
                    results["skills_deployed_to"].append(name)
                else:
                    results["errors"].append(f"Failed to deploy skills to {name}: {res.stderr.strip()}")
            except Exception as e:
                results["errors"].append(f"Skills deploy error for {name}: {e}")

    except Exception as e:
        results["errors"].append(f"Agent DB error: {e}")

    # 2. Sync COA skills directly (merge shipped copies — never --delete; COA dir
    # also holds agent_created and override skills that must survive setup --update)
    coa_skills_dest = f"/home/{coa_user}/coa-env/.agent/skills/"
    try:
        _conn = db_connect.connect_compat(agents_db, timeout=5)
        _row = _conn.execute("SELECT workspace FROM agents WHERE name='coa'").fetchone()
        _conn.close()
        if _row and _row[0]:
            coa_skills_dest = os.path.join(_row[0], ".agent", "skills") + os.sep
    except Exception:
        pass
    coa_skills_src = os.path.join(core_infra, "skills/")
    shipped_md_names = set()
    if os.path.isdir(coa_skills_src):
        shipped_md_names = {
            os.path.basename(p)
            for p in glob.glob(os.path.join(coa_skills_src, "*.md"))
            if os.path.basename(p).lower() != "readme.md"
        }
    shipped_dir_names = set()
    if os.path.isdir(coa_skills_src):
        shipped_dir_names = {
            d for d in os.listdir(coa_skills_src)
            if os.path.isdir(os.path.join(coa_skills_src, d))
        }
    if os.path.isdir(coa_skills_src) and os.path.isdir(os.path.dirname(coa_skills_dest.rstrip(os.sep))):
        try:
            os.makedirs(coa_skills_dest, exist_ok=True)
            subprocess.run(["chown", f"{coa_user}:agi_agents", coa_skills_dest], check=False)
            subprocess.run(["chmod", "775", coa_skills_dest], check=False)

            rsync_cmd = [
                "rsync", "-a",
                "--exclude", "README.md",
                coa_skills_src, coa_skills_dest
            ]
            res = subprocess.run(rsync_cmd, capture_output=True, text=True)
            if res.returncode == 0:
                subprocess.run(["chown", f"{coa_user}:agi_agents", coa_skills_dest], check=False)
                subprocess.run(["chmod", "775", coa_skills_dest], check=False)
                for skill_file in glob.glob(os.path.join(coa_skills_dest, "*.md")):
                    if os.path.basename(skill_file) not in shipped_md_names:
                        continue  # agent_created / override — leave COA-owned perms
                    subprocess.run(["chown", f"{watchdog_user}:agi_agents", skill_file], check=False)
                    subprocess.run(["chmod", "440", skill_file], check=False)
                for item in os.listdir(coa_skills_dest):
                    item_path = os.path.join(coa_skills_dest, item)
                    if os.path.isdir(item_path) and item in shipped_dir_names:
                        subprocess.run(["chown", "-R", f"{coa_user}:agi_agents", item_path], check=False)
                        subprocess.run(["chmod", "-R", "755", item_path], check=False)

                # Retired shipped names: COA merge is never --delete, so drop
                # leftovers that are no longer in the shipped source; a skill
                # COA wrote under the same name stays (the registry says so).
                remove_retired_coa_copies(coa_skills_dest, core_infra, shipped_md_names,
                                          shipped_dir_names, agents_db, watchdog_user)

                results["skills_deployed_to"].append(coa_user)
            else:
                results["errors"].append(f"Failed to deploy skills to COA: {res.stderr.strip()}")
        except Exception as e:
            results["errors"].append(f"COA skills deploy error: {e}")

    if results["errors"]:
        print("Completed with errors:")
        for err in results["errors"]:
            print(f"  ✗ {err}")

    # ── Verbose output ──
    skills_count = len(results["skills_deployed_to"])
    print(f"\nDeployed Skills to Agents: {skills_count}")
    if skills_count > 0:
        for s in results["skills_deployed_to"]:
            print(f"  ✓ {s}")

    if results["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    sync()
