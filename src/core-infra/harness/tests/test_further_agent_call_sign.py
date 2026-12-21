"""A further agent carries the instance's call sign in its VersaVoice name.

Two instances can each have an agent of the same name; "(Agent)" did not tell
them apart. New agents register as "<Name> (call sign)"; agents registered
before are renamed with COA's identity step, at setup and at every update.
"""
from __future__ import annotations

# This module needs rich. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("rich") is None:
    raise _unittest.SkipTest("rich is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.dirname(os.path.dirname(_HERE))
for _p in (_CORE, os.path.join(_CORE, "agictl")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import identity  # noqa: E402


class FurtherAgentLastName(unittest.TestCase):
    def test_call_sign_in_brackets(self):
        self.assertEqual(identity.further_agent_last_name("abc123"), "(abc123)")
        self.assertEqual(identity.further_agent_last_name("(abc123)"), "(abc123)")

    def test_falls_back_to_coa_last_name(self):
        self.assertEqual(identity.further_agent_last_name("", "(abc123)"), "(abc123)")

    def test_no_call_sign_keeps_old_marker(self):
        self.assertEqual(identity.further_agent_last_name("", ""), "(Agent)")
        self.assertEqual(identity.further_agent_last_name("", "(COA)"), "(Agent)")


class RenameFurtherAgents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _cfg(self, name, last, sub="sub-" ):
        path = os.path.join(self.tmp.name, f"{name}.json")
        with open(path, "w") as f:
            json.dump({"identity": {"first_name": name.title(), "last_name": last},
                       "versavoice": {"sub_account_id": sub + name if sub else None}}, f)
        return name, path

    def _last(self, path):
        with open(path) as f:
            return json.load(f)["identity"]["last_name"]

    def _run(self, files, ok=True):
        calls = []

        def fake(endpoint, token, method="GET", body=None, **kw):
            calls.append((endpoint, method, body))
            return {"success": True} if ok else None

        with patch.object(identity.agent_paths, "config_files", return_value=files), \
                patch.object(identity, "api_request", side_effect=fake):
            renamed = identity.rename_further_agents("tok", "(abc123)", "coa")
        return renamed, calls

    def test_old_marker_is_renamed_with_its_call_sign(self):
        coa = self._cfg("coa", "(abc123)")
        web = self._cfg("web", "(Agent)")
        renamed, calls = self._run([coa, web])
        self.assertEqual(renamed, ["web"])
        self.assertEqual(calls, [("/accounts/sub-web", "PUT", {
            "firstName": "Web", "lastName": "(abc123)", "agiCallSign": "abc123"})])
        self.assertEqual(self._last(web[1]), "(abc123)")
        self.assertEqual(self._last(coa[1]), "(abc123)")

    def test_already_renamed_or_named_by_hand_is_left(self):
        done = self._cfg("web", "(abc123)")
        own = self._cfg("clerk", "Harbor")
        renamed, calls = self._run([done, own])
        self.assertEqual((renamed, calls), ([], []))
        self.assertEqual(self._last(own[1]), "Harbor")

    def test_failed_call_leaves_the_config_for_the_next_update(self):
        web = self._cfg("web", "(Agent)")
        renamed, _ = self._run([web], ok=False)
        self.assertEqual(renamed, [])
        self.assertEqual(self._last(web[1]), "(Agent)")

    def test_no_account_yet_changes_the_config_only(self):
        web = self._cfg("web", "(Agent)", sub=None)
        renamed, calls = self._run([web])
        self.assertEqual((renamed, calls), (["web"], []))
        self.assertEqual(self._last(web[1]), "(abc123)")

    def test_instance_without_call_sign_renames_nothing(self):
        web = self._cfg("web", "(Agent)")
        with patch.object(identity.agent_paths, "config_files", return_value=[web]):
            self.assertEqual(identity.rename_further_agents("tok", "(Agent)", "coa"), [])


if __name__ == "__main__":
    unittest.main()
