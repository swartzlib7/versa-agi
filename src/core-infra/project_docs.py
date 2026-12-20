"""A project's own documents: where they are, who keeps them, what an agent is given.

Pure rules, no database and no process. agictl does the reading and the
writing and calls these for every decision, so each one has a test.

A project keeps three files in its document home:

    _project.yml         where the documents are
    shape_<dir>.md       the index, read first
    _project_skill.md    how to work on this project (the project skill)

The lead of the project keeps them. An agent whose cycle is on the project is
given the lead's copy of the project skill, at most SKILL_LIMIT characters.
"""

from __future__ import annotations

import posixpath

import agent_paths

DOC_HOME = "docs/production/state/"
ARCHIVE_HOME = DOC_HOME + "__archive/"
CONFIG_FILE = DOC_HOME + "_project.yml"
SKILL_FILE_NAME = "_project_skill.md"

SKILL_LIMIT = 8000          # characters of a project skill given to an agent
READ_BYTES = 40000          # read from the file: more than SKILL_LIMIT characters in any encoding
CONFIG_BYTES = 8000         # a _project.yml is a few lines
MAX_PASTED = 2              # project skills pasted into one prompt
IDE_LIST_MAX = 10           # projects named in the IDE seed

# The reserved project for tasks that belong to no project. It holds tasks,
# not work, so it has no document home.
GENERAL = "General"
GENERAL_DESCRIPTION = (
    "Tasks that belong to no project: a relay, an approval, a reminder, a security matter. "
    "Reserved: it cannot be renamed or archived."
)

# Template files under skills/production_statefold/templates/.
TEMPLATE_CONFIG = "_project.yml"
TEMPLATE_INDEX = "shape_solution.md"
TEMPLATE_SKILL = "_project_skill.md"

# What `project add` writes when the _project.yml template cannot be read.
# A test keeps it equal to the shipped template.
CONFIG_STUB = (
    "# Where this project's documents are kept (Versa AGi).\n"
    "# Every path is relative to the project root.\n"
    "doc_home: docs/production/state/\n"
    "archive_home: docs/production/state/__archive/\n"
    "shape_file: docs/production/state/shape_{PROJECT_DIR}.md\n"
    "project_skill: docs/production/state/_project_skill.md\n"
)

# Exit codes of the two programs below.
READ_OK, WRITTEN = 0, 0
MISSING = 3      # no such file, or the account cannot open it
OUTSIDE = 4      # not a regular file inside the project folder
KEPT = 5         # a file is already there; it was not changed

# Reads a file of a project as the account that owns the folder. The check is
# made on the opened file, so a link that leads out of the project is refused
# whatever happens to the path meanwhile. Arguments: root, relative path,
# most bytes to print (0 only checks that the file is there).
READER = r'''
import os, stat, sys
root, rel, limit = sys.argv[1], sys.argv[2], int(sys.argv[3])
base = os.path.realpath(root)
try:
    fd = os.open(os.path.join(base, rel), os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
except OSError:
    sys.exit(3)
real = os.path.realpath("/proc/self/fd/%d" % fd)
if not stat.S_ISREG(os.fstat(fd).st_mode) or not real.startswith(base.rstrip("/") + "/"):
    sys.exit(4)
left = limit
while left > 0:
    part = os.read(fd, min(left, 65536))
    if not part:
        break
    sys.stdout.buffer.write(part)
    left -= len(part)
'''

# Creates a file of a project as the account that owns the folder, from the
# text on standard input. Never over a file that is there, never through a
# link, never outside the project folder. Arguments: root, relative path.
WRITER = r'''
import os, sys
root, rel = sys.argv[1], sys.argv[2]
os.umask(0o002)
base = os.path.realpath(root)
if not os.path.isdir(base):
    sys.exit(3)
dest = os.path.join(base, rel)
parent = os.path.dirname(dest)
def inside(path):
    return (os.path.realpath(path) + "/").startswith(base.rstrip("/") + "/")
there = parent
while not os.path.exists(there):
    there = os.path.dirname(there)
if not inside(there):
    sys.exit(4)
try:
    os.makedirs(parent, exist_ok=True)
except OSError:
    sys.exit(3)
if not inside(parent):
    sys.exit(4)
try:
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o664)
except FileExistsError:
    sys.exit(5)
except OSError:
    sys.exit(3)
with os.fdopen(fd, "wb") as out:
    out.write(sys.stdin.buffer.read())
    os.fchmod(out.fileno(), 0o664)
'''


def has_documents(project_name: str) -> bool:
    """False for the reserved project that holds tasks only."""
    return (project_name or "") != GENERAL


def index_file_name(project_dir: str) -> str:
    """The index of a project: shape_<the project's folder name>.md."""
    return f"shape_{project_dir}.md"


def fill(template: str, project_name: str, project_dir: str) -> str:
    """A template with the project's name and folder name put in."""
    return (template or "").replace("{PROJECT_NAME}", project_name).replace("{PROJECT_DIR}", project_dir)


def parse_config(text: str) -> dict[str, str]:
    """The keys of a _project.yml. One `key: value` a line; `#` starts a comment."""
    keys: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip("'\"").strip()
        if key and key.replace("_", "").isalnum():
            keys[key] = value
    return keys


def relative_ok(path: str) -> bool:
    """True for a path that stays inside the project: not absolute, no `..`."""
    if not path or path.startswith(("/", "~")) or "\\" in path or "\x00" in path:
        return False
    return ".." not in path.split("/")


def _folder(path: str) -> str:
    return posixpath.normpath(path).strip("/") + "/"


def doc_paths(config: dict[str, str] | None, project_dir: str) -> dict[str, str]:
    """Where a project's documents are, relative to its root.

    A key that is missing, empty, absolute or leaves the project means the default.
    """
    config = config or {}
    home = config.get("doc_home", "")
    home = _folder(home) if relative_ok(home) else DOC_HOME
    index = config.get("shape_file", "")
    skill = config.get("project_skill", "")
    return {
        "doc_home": home,
        "index": posixpath.normpath(index) if relative_ok(index) else home + index_file_name(project_dir),
        "skill": posixpath.normpath(skill) if relative_ok(skill) else home + SKILL_FILE_NAME,
    }


def cut(text: str, file: str, limit: int = SKILL_LIMIT) -> tuple[str, bool]:
    """The text as it is given: whole, or cut at the limit with a closing line."""
    text = text or ""
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip() + f"\n\n[Cut at {limit:,} characters. The whole file: {file}]\n", True


def checklist(file: str) -> str:
    """The reminder shown when a task on a project closes."""
    return (
        "Before you move on: did this task show a pitfall, a step or a convention worth keeping "
        f"for the project? If so, and you lead the project, add it to the project skill ({file}); "
        "if not, note it in the task journal for the lead. If you already did, ignore this."
    )


def lead_of(project_path: str, members: list[dict], coa: str = agent_paths.COA) -> tuple[str, str]:
    """(agent, folder) of the copy that counts: the first owner's, else COA's.

    members: the project's agent rows, oldest first, with member_id, roles
    and workspace_path.
    """
    for row in members or []:
        roles = [r.strip() for r in str(row.get("roles") or "").split(",")]
        if "owner" in roles and row.get("member_id"):
            return str(row["member_id"]), str(row.get("workspace_path") or project_path)
    return coa, project_path


def may_read(caller: str, is_system: bool, members: list[dict], coa: str = agent_paths.COA) -> bool:
    """The Primary User, COA and the project's members; nobody else."""
    if is_system or caller == coa:
        return True
    return any(str(row.get("member_id") or "") == caller for row in members or [])


def refusal_not_member(caller: str, project_name: str) -> str:
    return (f"Agent '{caller}' is not a member of project '{project_name}'. "
            "A project skill is given to the project's members only.")


def refusal_general() -> str:
    return f"'{GENERAL}' holds tasks that belong to no project. It has no project skill."


def refusal_missing(project_name: str, project_id: int, file: str) -> str:
    return (f"Project '{project_name}' has no project skill yet (looked for {file}). "
            f"Its lead writes the missing documents with: agictl project scaffold {project_id}")


def refusal_outside(project_name: str, file: str) -> str:
    return f"The project skill of '{project_name}' is not a file inside the project folder ({file})."


SCAFFOLD_NOTE = (
    "Nothing was committed. On a git project commit the new files yourself. In a repository that is "
    "public or not the owner's, ask the Primary User before the first commit of these documents."
)


def ide_list(rows: list[dict]) -> str:
    """The "Project skills" part of the IDE seed; "" when there is no project to name.

    rows: project_id, project, file, exists.
    """
    rows = [r for r in rows or [] if r.get("project_id") is not None]
    if not rows:
        return ""
    lines = [
        "## Project skills",
        "",
        "Each project has one file that says how it is worked: its project skill. "
        "Read it before you work on that project.",
        "",
        "Projects you have open tasks on:",
    ]
    for row in rows[:IDE_LIST_MAX]:
        head = f"- {row.get('project')} (#{row['project_id']}): "
        if row.get("exists"):
            lines.append(head + f"`agictl project skill {row['project_id']}` (file: {row.get('file')})")
        else:
            lines.append(head + "no project skill yet. "
                         f"`agictl project scaffold {row['project_id']}` writes the missing documents.")
    if len(rows) > IDE_LIST_MAX:
        lines.append(f"- and {len(rows) - IDE_LIST_MAX} more: `agictl project list`")
    return "\n".join(lines) + "\n"
