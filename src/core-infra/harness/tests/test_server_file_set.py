"""`agictl` starts on a server-only install.

A server-only install does not get the whole of core-infra. `setup.sh` copies
`agictl/`, a few harness files and the modules in `_VERSA_LIB_SHARED_PY`.
`agictl/cli.py` loads modules from the folder above it in its first lines, so a
module it loads at start that is not in that file set stops every command.

The file set is read from `setup.sh` itself, so the test follows the script.
"""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)

_COPY_CALL = '_deploy_server_agictl_shared_py "${SOURCE_CORE_INFRA}" "${DEPLOYED_CORE_INFRA}"'
_BLOCK_START = 'mkdir -p "${DEPLOYED_CORE_INFRA}/agictl"'


def _setup_text() -> str:
    with open(os.path.join(SRC, "setup.sh"), encoding="utf-8") as handle:
        return handle.read()


def shared_modules(setup: str) -> list[str]:
    """The names in `_VERSA_LIB_SHARED_PY`."""
    block = setup[setup.index("_VERSA_LIB_SHARED_PY=("):]
    return re.findall(r"[a-z_]+\.py", block[:block.index("\n)")])


def server_blocks(setup: str) -> list[str]:
    """The text of each place where setup copies the server file set."""
    blocks = []
    end = 0
    while True:
        end = setup.find(_COPY_CALL, end)
        if end < 0:
            return blocks
        start = setup.rfind(_BLOCK_START, 0, end)
        blocks.append(setup[start:end])
        end += len(_COPY_CALL)


def harness_files(block: str) -> set[str]:
    """The harness files one such place copies."""
    names = set(re.findall(r"/harness/([a-z][a-z_]*\.py)", block))
    for listed in re.findall(r"for hfile in ([a-z_. ]+); do", block):
        names.update(listed.split())
    return names


_MAY_BE_MISSING = {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}


def _catches_a_missing_module(node: ast.Try) -> bool:
    for handler in node.handlers:
        caught = handler.type
        names = [caught] if not isinstance(caught, ast.Tuple) else list(caught.elts)
        if caught is None or any(getattr(name, "id", "") in _MAY_BE_MISSING for name in names):
            return True
    return False


def start_imports(path: str) -> list[str]:
    """The modules a file must find when it is loaded.

    Not the ones inside a function, and not the ones the file itself tries and
    does without (`try: import x` / `except ImportError`).
    """
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    found = []
    pending = list(tree.body)
    while pending:
        node = pending.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append(node.module)
            if node.module == "harness":
                found += ["harness." + alias.name for alias in node.names]
        fields = ("body", "orelse", "finalbody", "handlers")
        if isinstance(node, ast.Try) and _catches_a_missing_module(node):
            fields = ("orelse", "finalbody", "handlers")
        for field in fields:
            pending += [child for child in getattr(node, field, []) if isinstance(child, ast.AST)]
    return found


class TestTheServerFileSetStartsAgictl(unittest.TestCase):

    def setUp(self):
        self.setup = _setup_text()
        self.shared = shared_modules(self.setup)
        self.blocks = server_blocks(self.setup)

    def test_setup_copies_the_file_set_at_a_new_install_and_at_an_update(self):
        self.assertEqual(len(self.blocks), 2)
        for block in self.blocks:
            self.assertIn('"${SOURCE_CORE_INFRA}/agictl/"*', block)
            self.assertEqual(harness_files(block),
                             {"model_context.py", "model_params.py", "model_traits.py"})

    def test_every_listed_module_is_a_file(self):
        for name in self.shared:
            self.assertTrue(os.path.isfile(os.path.join(CORE_INFRA, name)), name)

    def test_the_caller_check_is_in_the_file_set(self):
        self.assertIn("caller_identity.py", self.shared)

    def test_every_module_loaded_at_start_is_in_the_file_set(self):
        harness = harness_files(self.blocks[0]) & harness_files(self.blocks[1])
        missing = []
        seen = set()
        pending = [os.path.join(CORE_INFRA, "agictl", "cli.py")]
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            for name in start_imports(path):
                parts = name.split(".")
                head = parts[0] + ".py"
                in_agictl = os.path.join(CORE_INFRA, "agictl", head)
                beside = os.path.join(CORE_INFRA, head)
                if parts[0] == "harness":
                    if len(parts) > 1:
                        if parts[1] + ".py" not in harness:
                            missing.append(f"{name} (loaded by {os.path.basename(path)})")
                        else:
                            pending.append(os.path.join(CORE_INFRA, "harness", parts[1] + ".py"))
                elif os.path.isfile(in_agictl) and os.path.dirname(path).endswith("agictl"):
                    pending.append(in_agictl)
                elif os.path.isfile(beside):
                    if head not in self.shared:
                        missing.append(f"{name} (loaded by {os.path.basename(path)})")
                    else:
                        pending.append(beside)
                elif os.path.isfile(in_agictl):
                    pending.append(in_agictl)
        self.assertEqual(missing, [],
                         "agictl loads these at start and a server-only install does not get them: "
                         "add each to _VERSA_LIB_SHARED_PY in setup.sh, or move it into agictl/")

    def test_agictl_is_loaded_from_the_file_set_alone(self):
        try:
            import click  # noqa: F401
            import rich  # noqa: F401
        except ImportError:
            self.skipTest("click and rich are not in this Python")
        folder = tempfile.mkdtemp(prefix="server_file_set_")
        self.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "agictl"))
        os.makedirs(os.path.join(folder, "harness"))
        for name in os.listdir(os.path.join(CORE_INFRA, "agictl")):
            if name.endswith(".py"):
                shutil.copy(os.path.join(CORE_INFRA, "agictl", name), os.path.join(folder, "agictl", name))
        for name in harness_files(self.blocks[0]) & harness_files(self.blocks[1]):
            shutil.copy(os.path.join(CORE_INFRA, "harness", name), os.path.join(folder, "harness", name))
        open(os.path.join(folder, "harness", "__init__.py"), "w").close()
        for name in self.shared:
            shutil.copy(os.path.join(CORE_INFRA, name), os.path.join(folder, name))
        shutil.copytree(os.path.join(CORE_INFRA, "model_drivers"), os.path.join(folder, "model_drivers"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        # As bin/agictl starts it: the folder of cli.py first, then the folder above it.
        code = ("import sys; sys.path[:0] = [%r, %r]; import cli; print(cli.__file__)"
                % (os.path.join(folder, "agictl"), folder))
        environment = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              cwd=folder, env=environment, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        self.assertTrue(done.stdout.strip().startswith(folder), done.stdout)

    def test_the_check_finds_a_module_that_is_left_out(self):
        # The same file set without the caller check: the start fails, as it did.
        self.shared.remove("caller_identity.py")
        with self.assertRaises(AssertionError):
            self.test_every_module_loaded_at_start_is_in_the_file_set()


if __name__ == "__main__":
    unittest.main()
