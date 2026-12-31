"""Setup's Live Call questions. The call model pick: best first, suggested by which
provider keys exist (state_live_voice_call.md §3.13), starting as COA's model where
that model can carry a call. The switch on for a new install, and the service calls
run on (§3.17). Runs the shell functions of install_acceptance.sh."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(CORE_INFRA, "install_acceptance.sh")
STOCK = os.path.join(os.path.dirname(CORE_INFRA), "models.ini.stock")

RUN = r'''
source "$SCRIPT"
INSTALL_ACCEPTANCE_SOURCE_INI="$WORK/setup.ini"
INSTALL_ACCEPTANCE_SETUP_INI="$WORK/deployed.ini"
_install_acceptance_read_line() { printf -v "$2" '%s' "$REPLY_TEXT"; }
"$@"
'''

# The whole set of feature questions, each answered with Enter unless a question's
# text holds the word in ANSWER_YES or ANSWER_NO. Prints what setup would store.
PROMPTS = r'''
source "$SCRIPT"
INSTALL_ACCEPTANCE_SOURCE_INI="$WORK/setup.ini"
INSTALL_ACCEPTANCE_SETUP_INI="$WORK/deployed.ini"
info() { echo "INFO $*"; }
warn() { echo "WARN $*"; }
machine_is_laptop() { return 1; }
_install_acceptance_read_line() {
  local answer=""
  echo "ASKED $1" >&2
  if [ -n "${ANSWER_YES:-}" ] && [[ "$1" == *"${ANSWER_YES}"* ]]; then answer="y"; fi
  if [ -n "${ANSWER_NO:-}" ] && [[ "$1" == *"${ANSWER_NO}"* ]]; then answer="n"; fi
  printf -v "$2" '%s' "${answer}"
}
install_acceptance_feature_prompts
echo "RESULT live_call=${VERSA_FEATURE_LIVE_CALL} model=${VERSA_LIVE_CALL_MODEL} route=${VERSA_LIVE_CALL_VOICE_ROUTE}"
if [ "${PERSIST:-}" = "1" ]; then
  ok() { :; }
  _install_acceptance_sync_source_ini() { :; }
  install_acceptance_persist_features
fi
'''


@unittest.skipUnless(shutil.which("bash") and os.path.isfile(SCRIPT) and os.path.isfile(STOCK),
                     "needs bash and the source tree")
class TestCallModelPick(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.work = self._dir.name
        shutil.copy(STOCK, os.path.join(self.work, "models.ini.stock"))

    def keys(self, **keys):
        lines = ["[third_party]"] + [f"{name}_api_key={value}" for name, value in keys.items()]
        with open(os.path.join(self.work, "setup.ini"), "w") as handle:
            handle.write("\n".join(lines) + "\n")

    def run_shell(self, *command, reply=""):
        env = dict(os.environ, SCRIPT=SCRIPT, WORK=self.work, REPLY_TEXT=reply)
        done = subprocess.run(["bash", "-c", RUN, "bash", *command], env=env, capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip(), done.stderr

    def pick(self, current="", reply="", coa=""):
        return self.run_shell("_install_acceptance_live_call_model_pick", current, coa, reply=reply)

    def test_list_is_in_order_of_preference(self):
        out, _ = self.run_shell("_install_acceptance_live_call_keys")
        rows = [line.split("\t") for line in out.split("\n")]
        self.assertEqual([row[1] for row in rows][:4],
                         ["claude-sonnet-5-5", "anthropic/claude-sonnet-5.5",
                          "gemini-4-hydrogen", "google/gemini-4-hydrogen"])
        self.assertEqual(rows[0], ["Anthropic — Claude Sonnet 5.5", "claude-sonnet-5-5", "anthropic"])
        self.assertEqual(rows[1], ["OpenRouter — Claude Sonnet 5.5", "anthropic/claude-sonnet-5.5", "openrouter"])
        self.assertEqual(rows[2][0], "Google — Gemini 4 Hydrogen")

    def test_keyed_providers_are_read_from_setup_ini(self):
        self.keys(anthropic="sk-a", openrouter="", google="g-1", xai="  ")
        out, _ = self.run_shell("_install_acceptance_keyed_providers")
        self.assertEqual(sorted(out.split()), ["anthropic", "google"])

    def test_provider_key_and_openrouter_suggests_the_providers_own_version(self):
        self.keys(anthropic="sk-a", openrouter="sk-or")
        chosen, shown = self.pick()
        self.assertEqual(chosen, "claude-sonnet-5-5")
        self.assertIn("the\n    provider's own version is suggested.", shown)
        self.assertIn("1) Anthropic — Claude Sonnet 5.5\n", shown)
        self.assertIn("3) Google — Gemini 4 Hydrogen (no API key yet)", shown)

    def test_openrouter_only_suggests_the_openrouter_version(self):
        self.keys(openrouter="sk-or")
        chosen, shown = self.pick()
        self.assertEqual(chosen, "anthropic/claude-sonnet-5.5")
        self.assertIn("1) Anthropic — Claude Sonnet 5.5 (no API key yet)", shown)

    def test_google_only_suggests_hydrogen(self):
        self.keys(google="g-1")
        self.assertEqual(self.pick()[0], "gemini-4-hydrogen")

    def test_no_key_known_offers_the_first_and_marks_nothing(self):
        self.keys()
        chosen, shown = self.pick()
        self.assertEqual(chosen, "claude-sonnet-5-5")
        self.assertNotIn("no API key yet", shown)

    def test_an_update_keeps_the_model_in_use(self):
        self.keys(anthropic="sk-a")
        self.assertEqual(self.pick(current="grok-4.6")[0], "grok-4.6")

    def test_a_typed_number_wins_and_zero_means_later(self):
        self.keys(anthropic="sk-a")
        self.assertEqual(self.pick(reply="5")[0], "claude-opus-5-5")
        self.assertEqual(self.pick(reply="0")[0], "")

    def test_the_call_model_starts_as_coas_model(self):
        """D56: COA's model is offered first where it can carry a call, also when another
        provider's model stands higher on the list."""
        self.keys(anthropic="sk-a", xai="x-1")
        chosen, shown = self.pick(coa="grok-4.6")
        self.assertEqual(chosen, "grok-4.6")
        self.assertIn("It starts as the\n    model chosen for COA where that model can carry a call.", shown)

    def test_a_coa_model_that_cannot_carry_a_call_gets_the_suggested_one(self):
        self.keys(google="g-1")
        self.assertEqual(self.pick(coa="gemini-4-carbon")[0], "gemini-4-hydrogen")
        self.keys(openai="sk-o")
        self.assertEqual(self.pick(coa="gpt-6.1-sol")[0], "claude-sonnet-5-5")

    def test_an_update_keeps_the_model_in_use_over_coas_model(self):
        self.keys(anthropic="sk-a", xai="x-1")
        self.assertEqual(self.pick(current="claude-opus-5-5", coa="grok-4.6")[0], "claude-opus-5-5")

    def test_a_typed_number_wins_over_coas_model(self):
        self.keys(anthropic="sk-a", xai="x-1")
        self.assertEqual(self.pick(coa="grok-4.6", reply="1")[0], "claude-sonnet-5-5")


@unittest.skipUnless(shutil.which("bash") and os.path.isfile(SCRIPT) and os.path.isfile(STOCK),
                     "needs bash and the source tree")
class TestLiveCallQuestions(unittest.TestCase):
    """Live Call at setup (§3.17): on for a new install (D55); VersaVoice AI is the
    standard and the owner's OpenAI key the override (D56); the update's line (D47)."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.work = self._dir.name
        shutil.copy(STOCK, os.path.join(self.work, "models.ini.stock"))

    def source(self, **keys):
        lines = ["[third_party]"] + [f"{name}_api_key={value}" for name, value in keys.items()]
        with open(os.path.join(self.work, "setup.ini"), "w") as handle:
            handle.write("\n".join(lines) + "\n")

    def deployed(self, live_call="true", call_model="grok-4.6", voice_route=None, **keys):
        lines = ["[features]", f"live_call={live_call}", "", "[live_call]", f"call_model={call_model}"]
        if voice_route is not None:
            lines.append(f"voice_route={voice_route}")
        lines += ["", "[third_party]"] + [f"{name}_api_key={value}" for name, value in keys.items()]
        with open(os.path.join(self.work, "deployed.ini"), "w") as handle:
            handle.write("\n".join(lines) + "\n")

    def stored(self):
        with open(os.path.join(self.work, "deployed.ini")) as handle:
            return handle.read()

    def ask(self, update=False, **env):
        run_env = dict(os.environ, SCRIPT=SCRIPT, WORK=self.work,
                       UPDATE_MODE="true" if update else "false", DRY_RUN="false")
        for name in ("VERSA_FEATURE_LIVE_CALL", "VERSA_LIVE_CALL_MODEL", "VERSA_LIVE_CALL_VOICE_ROUTE",
                     "INI_SYSTEM_MODEL", "ANSWER_YES", "ANSWER_NO", "PERSIST"):
            run_env.pop(name, None)
        run_env.update(env)
        done = subprocess.run(["bash", "-c", PROMPTS], env=run_env, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = [line for line in done.stdout.split("\n") if line.startswith("RESULT ")]
        self.assertEqual(len(result), 1, done.stdout)
        return dict(part.split("=", 1) for part in result[0].split()[1:]), done.stdout, done.stderr

    def test_a_new_install_is_offered_yes(self):
        self.source(anthropic="sk-a")
        result, shown, asked = self.ask()
        self.assertEqual(result["live_call"], "true")
        self.assertIn("ASKED   Enable Live Call? [Y/n]", asked)
        self.assertIn("Calls run on VersaVoice AI, paid from your", shown)
        # LVC-59: the Primary User can call COA too.
        self.assertIn("COA can call you in the VersaVoice app, and you can call COA,", shown)
        self.assertNotIn("Needs an OpenAI API key", shown)
        self.assertIn("Live Call default ON", shown)

    def test_a_new_install_can_say_no(self):
        self.source(anthropic="sk-a", openai="sk-o")
        result, _, asked = self.ask(ANSWER_NO="Enable Live Call?")
        self.assertEqual(result, {"live_call": "false", "model": "", "route": ""})
        self.assertNotIn("OpenAI key instead", asked)

    def test_the_call_model_starts_as_the_model_chosen_for_coa(self):
        self.source(anthropic="sk-a", xai="x-1")
        self.assertEqual(self.ask(INI_SYSTEM_MODEL="grok-4.6")[0]["model"], "grok-4.6")
        self.assertEqual(self.ask(INI_SYSTEM_MODEL="grok-4.7")[0]["model"], "claude-sonnet-5-5")
        self.assertEqual(self.ask()[0]["model"], "claude-sonnet-5-5")

    def test_the_openai_question_is_asked_only_with_an_openai_key(self):
        self.source(anthropic="sk-a")
        result, _, asked = self.ask()
        self.assertNotIn("OpenAI key instead", asked)
        self.assertEqual(result["route"], "")       # nothing written: the stock value stands
        self.source(anthropic="sk-a", openai="sk-o")
        result, _, asked = self.ask()
        self.assertIn("ASKED   Run live calls on your own OpenAI key instead? [y/N]", asked)
        self.assertEqual(result["route"], "versavoice")
        self.assertEqual(self.ask(ANSWER_YES="OpenAI key instead")[0]["route"], "openai")

    def test_a_value_from_the_installer_is_the_answer(self):
        self.source(anthropic="sk-a")
        result, shown, asked = self.ask(VERSA_FEATURE_LIVE_CALL="true", VERSA_LIVE_CALL_MODEL="grok-4.6",
                                        VERSA_LIVE_CALL_VOICE_ROUTE="openai")
        self.assertEqual(result, {"live_call": "true", "model": "grok-4.6", "route": "openai"})
        self.assertNotIn("Live Call", asked)
        self.assertNotIn("OpenAI key instead", asked)
        self.assertIn("Live Call's service supplied by the installer: openai", shown)
        self.assertEqual(self.ask(VERSA_LIVE_CALL_VOICE_ROUTE=" VersaVoice ")[0]["route"], "versavoice")

    def test_a_value_that_is_not_a_service_is_not_used(self):
        self.source(anthropic="sk-a", openai="sk-o")
        result, shown, asked = self.ask(VERSA_LIVE_CALL_VOICE_ROUTE="google")
        self.assertIn('WARN VERSA_LIVE_CALL_VOICE_ROUTE must be versavoice or openai; "google" is not used', shown)
        self.assertIn("OpenAI key instead", asked)
        self.assertEqual(result["route"], "versavoice")

    def test_the_installers_service_is_kept_with_live_call_off(self):
        self.source(openai="sk-o")
        result, _, _ = self.ask(VERSA_FEATURE_LIVE_CALL="false", VERSA_LIVE_CALL_VOICE_ROUTE="openai")
        self.assertEqual(result, {"live_call": "false", "model": "", "route": "openai"})

    def test_an_update_keeps_the_switch_the_model_and_the_service(self):
        self.source()
        self.deployed(live_call="false", call_model="", voice_route="versavoice", anthropic="sk-a")
        result, _, asked = self.ask(update=True)
        self.assertIn("ASKED   Enable Live Call? [y/N]", asked)
        self.assertEqual(result["live_call"], "false")
        self.deployed(voice_route="openai", xai="x-1", openai="sk-o")
        result, shown, asked = self.ask(update=True, INI_SYSTEM_MODEL="claude-opus-5-5")
        self.assertIn("ASKED   Enable Live Call? [Y/n]", asked)
        self.assertIn("ASKED   Run live calls on your own OpenAI key instead? [Y/n]", asked)
        self.assertEqual(result, {"live_call": "true", "model": "grok-4.6", "route": "openai"})
        self.assertNotIn("calls now run on VersaVoice AI", shown)

    def test_a_stored_service_stays_when_the_openai_key_is_gone(self):
        self.source()
        self.deployed(voice_route="openai", xai="x-1")
        result, _, asked = self.ask(update=True)
        self.assertNotIn("OpenAI key instead", asked)
        self.assertEqual(result["route"], "openai")

    def test_the_update_that_brings_the_setting_says_where_calls_run(self):
        """D47: on a machine where Live Call was on, once: the stored file has no
        service yet, and after this update it has."""
        self.source()
        self.deployed(xai="x-1", openai="sk-o")
        result, shown, _ = self.ask(update=True)
        self.assertEqual(result["route"], "versavoice")
        self.assertIn("INFO Live Call: calls now run on VersaVoice AI, paid from your VersaVoice AI balance.", shown)
        self.assertIn("To keep calls on your own OpenAI key, choose it in agitop under System Settings,", shown)
        self.assertIn("Live Call, or in the VersaVoice app.", shown)

    def test_no_line_when_the_owner_keeps_the_openai_key(self):
        self.source()
        self.deployed(xai="x-1", openai="sk-o")
        result, shown, _ = self.ask(update=True, ANSWER_YES="OpenAI key instead")
        self.assertEqual(result["route"], "openai")
        self.assertNotIn("calls now run on VersaVoice AI", shown)

    def test_no_line_where_live_call_was_off_or_is_switched_off(self):
        self.source()
        self.deployed(live_call="false", call_model="", xai="x-1", openai="sk-o")
        self.assertNotIn("calls now run on", self.ask(update=True, ANSWER_YES="Enable Live Call?")[1])
        self.deployed(xai="x-1", openai="sk-o")
        self.assertNotIn("calls now run on", self.ask(update=True, ANSWER_NO="Enable Live Call?")[1])

    def test_no_line_on_a_new_install(self):
        self.source(anthropic="sk-a", openai="sk-o")
        self.assertNotIn("calls now run on", self.ask()[1])

    def test_the_answers_are_stored(self):
        self.source()
        self.deployed(xai="x-1", openai="sk-o")
        self.ask(update=True, ANSWER_YES="OpenAI key instead", PERSIST="1")
        stored = self.stored()
        self.assertIn("live_call=true\n", stored)
        self.assertIn("call_model=grok-4.6\n", stored)
        self.assertIn("voice_route=openai\n", stored)

    def test_no_service_is_stored_when_none_was_decided(self):
        self.source()
        self.deployed(live_call="false", call_model="", xai="x-1")
        self.ask(update=True, PERSIST="1")
        self.assertNotIn("voice_route", self.stored())


if __name__ == "__main__":
    unittest.main()
