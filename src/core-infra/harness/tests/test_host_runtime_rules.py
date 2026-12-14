"""What an agent is told about the machine it runs on (ui_lib.sh host_runtime_rules).

state_wsl_network.md rule 6: on WSL 2 the agent is told how a page becomes
reachable, that visitors look local, and whether Windows programs and files
can be used. A WSL 2 machine with Windows access switched off is still WSL 2.
"""
import os
import subprocess
import unittest

CORE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UI_LIB = os.path.join(CORE, "ui_lib.sh")


def _bash(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", f'source "{UI_LIB}" >/dev/null 2>&1; {script}'],
        capture_output=True, text=True, timeout=20,
    )


def _rules(host_class: str, interop: str) -> str:
    return _bash(f'host_runtime_rules "{host_class}" "{interop}"').stdout


class TestWsl2Rules(unittest.TestCase):
    def test_names_the_app_and_the_setting(self):
        text = _rules("wsl2", "true")
        self.assertIn("Versa AGi Installer and Runner", text)
        self.assertIn('"Reachable on the Network"', text)
        self.assertIn("0.0.0.0", text)

    def test_forbids_the_windows_side(self):
        text = _rules("wsl2", "true")
        self.assertIn("Never change `.wslconfig`", text)
        self.assertIn("wsl --shutdown", text)
        self.assertNotIn("mirrored", text.lower())

    def test_visitors_look_local(self):
        text = _rules("wsl2", "false")
        self.assertIn("as `127.0.0.1`", text)
        self.assertIn("Do not give `127.0.0.1` any special trust", text)

    def test_the_agent_configures_no_network(self):
        text = _rules("wsl2", "true")
        self.assertIn("needs no network configuration from you", text)
        self.assertIn("they open that port themselves", text)

    def test_windows_access_on(self):
        text = _rules("wsl2", "true")
        self.assertIn("are available from this machine", text)
        self.assertNotIn("switched off for this machine", text)

    def test_windows_access_off(self):
        text = _rules("wsl2", "false")
        self.assertIn("switched off for this machine", text)
        self.assertIn("Do not look for a way around it", text)
        self.assertIn('"Windows Programs and Files"', text)
        self.assertNotIn("are available from this machine", text)

    def test_keeps_the_rules_it_had(self):
        text = _rules("wsl2", "true")
        self.assertIn("Prefer developing *inside* WSL", text)
        self.assertIn("avoid heavy I/O on /mnt/c", text)


class TestOtherHosts(unittest.TestCase):
    def test_native_linux_gets_no_wsl_text(self):
        text = _rules("native_linux", "false")
        self.assertIn("native_linux:", text)
        for word in ("WSL", "Installer and Runner", "127.0.0.1", "Windows"):
            self.assertNotIn(word, text)

    def test_wsl1_is_unchanged(self):
        text = _rules("wsl1", "true")
        self.assertIn("wsl1:", text)
        self.assertNotIn("Installer and Runner", text)

    def test_text_survives_the_prompt(self):
        # Lifeline puts the text into a double-quoted string: backticks in a
        # variable's value must arrive as written.
        out = _bash('R="$(host_runtime_rules wsl2 false)"; P="rules:\n${R}"; printf "%s" "${P}"').stdout
        self.assertIn("`0.0.0.0`", out)


class TestKernelName(unittest.TestCase):
    def test_wsl2_kernel(self):
        self.assertEqual(_bash('kernel_is_wsl2 "6.6.87.2-microsoft-standard-WSL2"').returncode, 0)

    def test_wsl1_kernel(self):
        self.assertNotEqual(_bash('kernel_is_wsl2 "4.4.0-19041-Microsoft"').returncode, 0)

    def test_linux_kernel(self):
        self.assertNotEqual(_bash('kernel_is_wsl2 "7.0.0-44-generic"').returncode, 0)

    def test_lifeline_uses_the_function(self):
        with open(os.path.join(CORE, "lifeline.sh"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('host_runtime_rules "${HOST_CLASS}" "${WINDOWS_INTEROP}"', text)
        self.assertNotIn("networkingMode", text)


if __name__ == "__main__":
    unittest.main()
