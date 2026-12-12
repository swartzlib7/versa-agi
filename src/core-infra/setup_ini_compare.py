"""The two setup.ini files are brought to agree before setup reads either.

A machine has two: the installed one, `/etc/versa-agi/setup.ini`, which agitop
and `agictl` write, and the one beside `setup.sh`, which a person may edit and
which setup reads first. A run that started with the two apart could put an old
value back without anyone being told (state_coa_first_login.md §11.10).

At the start of a run on an installed machine, setup calls `compare` here. For
every setting whose value differs, the side that changed since the two last
agreed is taken, written to the other file, and named to the person. What the
two last agreed on is kept as one SHA-256 per value (never the value) in
`/etc/versa-agi/setup.ini.agreed`, written by `record` at the end of each run.

    changed on this machine only   -> this machine's value
    changed in the file only       -> the file's value
    changed on both                -> the value from the file written last
                                      (this machine's when they tie)
    no record of the last agreement-> the same, except that an empty value
                                      never replaces a filled one

A setting only this machine's file holds is added to the file beside setup.sh.
No value of a key, token or password is printed: its last four characters only.

At the end of a run the installed file holds what the run decided. `record`
writes its values over any the file beside setup.sh still holds differently,
then notes what the two agree on.

A key lives in more places than setup.ini: an agent's cycle gets a provider's
key from `/etc/versa-agi/provider_keys.env`, and the Gemini key from `coa.env`.
`agictl system set-key` is the one command that writes them all. So a key the
comparison takes from the file is noted by name (never by value) in
`/etc/versa-agi/setup.ini.pending`, and `apply` gives each one to `set-key` on
standard input once the run has put the new `agictl` in place. `apply` also
gives `set-key` a provider key that setup.ini holds and the keys file lacks
(COA-MDL-15, COA-MDL-16).

Run by setup.sh:
    python3 setup_ini_compare.py compare --source S --installed I --agreed A [--pending P] [--dry-run]
    python3 setup_ini_compare.py apply   --installed I --pending P [--keys-env K] [--agictl A]
    python3 setup_ini_compare.py record  --source S --installed I --agreed A
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass

MACHINE = "machine"
FILE = "file"

# A setting whose name holds one of these is shown by its last four characters.
SECRET_WORDS = ("key", "token", "secret", "password")

# Keys that live outside setup.ini too: (section, key) -> (set-key type, name,
# the line an agent's cycle reads in provider_keys.env; None when it is elsewhere).
# `set-key` switches a provider on with its key. That is the system's rule
# already: setup's _heal_keyed_third_party_providers switches on every provider
# that has a key, at every run, and switching a provider off clears its key.
# Not here on purpose: the VersaVoice token (the update checks it with VersaVoice
# and writes every agent's config itself), the search keys (the update renders
# SearXNG from setup.ini again) and the Hugging Face token (read from setup.ini
# at each download).
APPLY_KEYS = {
    ("third_party", "xai_api_key"): ("xai", "xAI", "XAI_API_KEY"),
    ("third_party", "openai_api_key"): ("openai", "OpenAI", "OPENAI_API_KEY"),
    ("third_party", "anthropic_api_key"): ("anthropic", "Anthropic", "ANTHROPIC_API_KEY"),
    ("third_party", "openrouter_api_key"): ("openrouter", "OpenRouter", "OPENROUTER_API_KEY"),
    ("third_party", "google_api_key"): ("gemini", "Gemini", None),
}
SET_KEY_TIMEOUT_SECONDS = 600


@dataclass
class Difference:
    section: str
    key: str
    file_value: str
    machine_value: str
    changed: str   # "machine", "file", "both" or "unknown"
    take: str      # MACHINE or FILE
    rule: str      # "changed" (one side changed), "newer" or "filled"


def _split(line: str):
    """(key, value) of a `key=value` line, or None for anything else."""
    stripped = line.strip()
    if not stripped or stripped[0] in "#;[" or "=" not in stripped:
        return None
    key, value = stripped.split("=", 1)
    return key.strip(), value.strip()


def read_ini(path: str) -> dict:
    """{(section, key): value}, the first of a repeated key, as setup's ini_get reads it."""
    values: dict = {}
    section = ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    section = stripped[1:-1]
                    continue
                pair = _split(line)
                if pair and section:
                    values.setdefault((section, pair[0]), pair[1])
    except OSError:
        return {}
    return values


def value_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _name(section: str, key: str) -> str:
    return f"{section}\x1f{key}"


def load_agreed(path: str) -> dict:
    """{"section\\x1fkey": sha256} from the record, or {} when there is none."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        values = data.get("values") if isinstance(data, dict) else None
        return values if isinstance(values, dict) else {}
    except (OSError, ValueError):
        return {}


def differences(file_values: dict, machine_values: dict, agreed: dict,
                file_is_newer: bool) -> list:
    """Every setting both files hold with different values, and which side to take."""
    found = []
    for (section, key), machine_value in machine_values.items():
        if (section, key) not in file_values:
            continue
        file_value = file_values[(section, key)]
        if file_value == machine_value:
            continue
        was = agreed.get(_name(section, key))
        newer = FILE if file_is_newer else MACHINE
        if was is None:
            changed, take, rule = "unknown", newer, "newer"
            if not file_value or not machine_value:
                take, rule = (MACHINE if machine_value else FILE), "filled"
        elif value_hash(machine_value) == was:
            changed, take, rule = FILE, FILE, "changed"
        elif value_hash(file_value) == was:
            changed, take, rule = MACHINE, MACHINE, "changed"
        else:
            changed, take, rule = "both", newer, "newer"
        found.append(Difference(section, key, file_value, machine_value, changed, take, rule))
    return found


def only_on_machine(file_values: dict, machine_values: dict) -> list:
    """(section, key, value) for settings the file beside setup.sh does not hold."""
    return [(s, k, v) for (s, k), v in machine_values.items() if (s, k) not in file_values]


def set_values(path: str, changes: list) -> None:
    """Write (section, key, value) into the file, leaving every other line as it is.

    A key the section does not hold is added at the section's end; a section the
    file does not hold is added at the file's end. The file is rewritten in
    place, so its owner and mode stay.
    """
    if not changes:
        return
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    for section, key, value in changes:
        start = end = None
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                if start is not None:
                    end = i
                    break
                if stripped[1:-1] == section:
                    start = i
        if start is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.extend([f"\n[{section}]\n", f"{key}={value}\n"])
            continue
        if end is None:
            end = len(lines)
        for i in range(start + 1, end):
            pair = _split(lines[i])
            if pair and pair[0] == key:
                lines[i] = f"{key}={value}\n"
                break
        else:
            at = end
            while at > start + 1 and not lines[at - 1].strip():
                at -= 1
            if at > 0 and not lines[at - 1].endswith("\n"):
                lines[at - 1] += "\n"
            lines.insert(at, f"{key}={value}\n")
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def is_secret(key: str) -> bool:
    return any(word in key.lower() for word in SECRET_WORDS)


def shown(key: str, value: str) -> str:
    """A value as the person may see it."""
    if value == "":
        return "(empty)"
    if is_secret(key):
        return "…" + value[-4:] if len(value) > 8 else "(set)"
    return value if len(value) <= 60 else value[:57] + "…"


_WHY = {
    MACHINE: "changed on this machine",
    FILE: "changed in the file beside setup.sh",
    "both": "changed on both sides",
    "unknown": "differs, with no record of when the two last agreed",
}
_RULE = {
    "changed": "",
    "newer": ", so the one written last is used",
    "filled": ", so the one that holds a value is used",
}


def report(found: list, added: int, dry_run: bool = False) -> list:
    """The lines setup prints: one per setting, then what was done."""
    if not found and not added:
        return []
    lines = []
    if found:
        lines.append("Settings that differ between this machine and the setup.ini beside setup.sh:")
    for d in found:
        if d.take == MACHINE:
            done = "would be kept" if dry_run else "kept"
            outcome = (f"this machine's value {done} ({shown(d.key, d.machine_value)}); "
                       f"the file had {shown(d.key, d.file_value)}")
        else:
            done = "would be taken" if dry_run else "taken"
            outcome = (f"the file's value {done} ({shown(d.key, d.file_value)}); "
                       f"this machine had {shown(d.key, d.machine_value)}")
        lines.append(f"  [{d.section}] {d.key}: {_WHY[d.changed]}{_RULE[d.rule]}: {outcome}")
    if added:
        what = "would be copied" if dry_run else "copied"
        lines.append(f"  {added} setting(s) only this machine holds {what} to the file beside setup.sh.")
    lines.append("Nothing was changed (dry run)." if dry_run else "Both files now agree.")
    return lines


def load_pending(path: str) -> list:
    """[(section, key)] still to be given to set-key, or [] when there is no note."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    names = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(names, list):
        return []
    found = []
    for name in names:
        section, _, key = str(name).partition("\x1f")
        if (section, key) in APPLY_KEYS and (section, key) not in found:
            found.append((section, key))
    return found


def save_pending(path: str, names: list) -> None:
    """Note the names (no values). With nothing left to note, the file is removed."""
    if not names:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"keys": [_name(s, k) for s, k in names]}, f)
    os.replace(tmp, path)


def compare(source: str, installed: str, agreed_path: str, dry_run: bool = False,
            pending_path: str = "") -> list:
    """Bring the two files to agree and return the lines to show. [] when they already do."""
    if not (os.path.isfile(source) and os.path.isfile(installed)):
        return []
    if os.path.realpath(source) == os.path.realpath(installed):
        return []
    file_values, machine_values = read_ini(source), read_ini(installed)
    file_is_newer = os.path.getmtime(source) > os.path.getmtime(installed)
    found = differences(file_values, machine_values, load_agreed(agreed_path), file_is_newer)
    missing = only_on_machine(file_values, machine_values)
    if not dry_run:
        to_file = [(d.section, d.key, d.machine_value) for d in found if d.take == MACHINE]
        to_machine = [(d.section, d.key, d.file_value) for d in found if d.take == FILE]
        # The machine's file first: if that fails nothing has been written.
        set_values(installed, to_machine)
        set_values(source, to_file + missing)
        if pending_path:
            taken = [(d.section, d.key) for d in found
                     if d.take == FILE and (d.section, d.key) in APPLY_KEYS]
            if taken:
                noted = load_pending(pending_path)
                save_pending(pending_path, noted + [n for n in taken if n not in noted])
    return report(found, len(missing), dry_run)


def _keys_env_has(path: str, env_var: str) -> bool:
    """True when the keys file holds a value on that line."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for raw in f:
                line = raw.strip()
                if line.startswith("export "):
                    line = line[len("export "):].lstrip()
                name, sep, value = line.partition("=")
                if sep and name.strip() == env_var and value.strip().strip('"').strip("'"):
                    return True
    except OSError:
        pass
    return False


def _set_key(agictl: str, key_type: str, value: str, runner=subprocess.run):
    """Give one key to `agictl system set-key` on standard input. (ok, what it said)."""
    try:
        done = runner([agictl, "system", "set-key", key_type, "--stdin"],
                      input=value + "\n", capture_output=True, text=True,
                      timeout=SET_KEY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return False, "set-key did not finish in time"
    except OSError as exc:
        return False, f"agictl could not be run ({exc.strerror or exc})"
    answer = {}
    for line in reversed((done.stdout or "").strip().splitlines()):
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            answer = parsed
            break
    if done.returncode == 0 and answer.get("success"):
        return True, str(answer.get("note") or "")
    said = str(answer.get("error") or "").strip()
    if not said:
        tail = ((done.stderr or "").strip().splitlines() or [""])[-1]
        said = tail or f"set-key ended with code {done.returncode}"
    return False, said.replace(value, "(the key)")


def apply(installed: str, pending_path: str, keys_env: str = "", agictl: str = "agictl",
          runner=subprocess.run) -> list:
    """Give set-key each key that setup.ini holds and the other places do not. The lines to show.

    Two kinds: a key the comparison took from the file beside setup.sh (noted
    in `pending_path`), and a provider key setup.ini holds while the keys file
    has none on that provider's line. A key that could not be given stays
    noted, and the next run tries again.
    """
    values = read_ini(installed)
    pending = load_pending(pending_path)
    missing = []
    if keys_env:
        for name, (_, _, env_var) in APPLY_KEYS.items():
            if env_var and name not in pending and values.get(name) \
                    and not _keys_env_has(keys_env, env_var):
                missing.append(name)
    lines, still = [], []
    for name in pending + missing:
        section, key = name
        key_type, title, _ = APPLY_KEYS[name]
        value = values.get(name, "")
        from_file = name in pending
        if not value:
            lines.append(f"  {title} key: cleared in the file beside setup.sh. The key agents use was "
                         f"left as it is; to stop using {title}, switch the provider off.")
            continue
        ok, said = _set_key(agictl, key_type, value, runner)
        why = ("changed in the file beside setup.sh" if from_file
               else "in setup.ini but not in the keys file agents use")
        if ok:
            lines.append(f"  {title} key ({shown(key, value)}), {why}: now in use on this machine.")
        else:
            if from_file:
                still.append(name)
            lines.append(f"  {title} key ({shown(key, value)}), {why}: could NOT be put in use. {said} "
                         f"To do it by hand: sudo agictl system set-key {key_type} --stdin")
    save_pending(pending_path, still)
    return lines


def record(installed: str, agreed_path: str, source: str = "") -> int:
    """End of a run: the file beside setup.sh takes the installed values, then note them.

    One hash per value goes in the record. Returns how many.
    """
    values = read_ini(installed)
    if source and os.path.isfile(source) and os.path.realpath(source) != os.path.realpath(installed):
        file_values = read_ini(source)
        set_values(source, [(s, k, v) for (s, k), v in values.items()
                            if file_values.get((s, k)) != v])
    data = {"values": {_name(s, k): value_hash(v) for (s, k), v in values.items()}}
    tmp = agreed_path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True)
    try:
        st = os.stat(installed)
        os.chown(tmp, st.st_uid, st.st_gid)
    except OSError:
        pass
    os.replace(tmp, agreed_path)
    return len(values)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--source", required=True)
    c.add_argument("--installed", required=True)
    c.add_argument("--agreed", required=True)
    c.add_argument("--pending", default="")
    c.add_argument("--dry-run", action="store_true")
    a = sub.add_parser("apply")
    a.add_argument("--installed", required=True)
    a.add_argument("--pending", required=True)
    a.add_argument("--keys-env", default="")
    a.add_argument("--agictl", default="agictl")
    r = sub.add_parser("record")
    r.add_argument("--source", default="")
    r.add_argument("--installed", required=True)
    r.add_argument("--agreed", required=True)
    args = parser.parse_args(argv)
    if args.command == "compare":
        for line in compare(args.source, args.installed, args.agreed, args.dry_run, args.pending):
            print(line)
        return 0
    if args.command == "apply":
        if not os.path.isfile(args.installed):
            return 0
        for line in apply(args.installed, args.pending, args.keys_env, args.agictl):
            print(line)
        return 0
    if not os.path.isfile(args.installed):
        return 0
    record(args.installed, args.agreed, args.source)
    return 0


if __name__ == "__main__":
    sys.exit(main())
