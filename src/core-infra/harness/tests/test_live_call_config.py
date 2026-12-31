"""Live call settings, call-capable keys, and the call-tool gate (state_live_voice_call.md §1.4, §1.7)."""

import os
import tempfile
import textwrap
import unittest
import unittest.mock

import live_call_config as lcc

MODELS_INI = textwrap.dedent("""
    [catalog]
    gemini-3.7-flash = cloud|google|true|true|0|1048576|balanced|text,image,audio,video|text|true|Gemini 3.7 Flash
    grok-4.6         = cloud|xai|true|true|0|500000|reasoning|text,image|text|true|Grok 4.6
    gpt-5.6-luna     = cloud|openai|true|true|0|1050000|fast|text,image|text|true|GPT-5.6 Luna
    gemma4:e4b       = local|llamacpp|false|false|32768|131072|local|text|text|false|Gemma 4 E4B

    [catalog_live_call]
    gemini-3.7-flash = true
    grok-4.6         = true
    gemma4:e4b       = true

    [catalog_live_call_custom]
    grok-4.6     = false
    gpt-5.6-luna = true
""")

SETUP_INI = textwrap.dedent("""
    [features]
    live_call=true

    [live_call]
    call_model=gemini-3.7-flash
    voice_model=gpt-live-1
    max_minutes=90
    join_timeout_seconds=abc
    calls_per_cycle=9
""")


class _Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.models = os.path.join(self.tmp.name, "models.ini")
        self.setup_ini = os.path.join(self.tmp.name, "setup.ini")
        with open(self.models, "w") as f:
            f.write(MODELS_INI)
        with open(self.setup_ini, "w") as f:
            f.write(SETUP_INI)

    def tearDown(self):
        self.tmp.cleanup()


class TestSettings(_Files):
    def test_reads_and_clamps(self):
        s = lcc.read_settings(self.setup_ini)
        self.assertTrue(s.enabled)
        self.assertEqual(s.call_model, "gemini-3.7-flash")
        self.assertEqual(s.voice_model, "gpt-live-1")
        self.assertEqual(s.max_minutes, 60)  # old 90 snaps to the largest choice
        self.assertEqual(s.join_timeout_seconds, lcc.DEFAULT_JOIN_TIMEOUT_SECONDS)
        self.assertEqual(s.calls_per_cycle, lcc.CALLS_PER_CYCLE_RANGE[1])

    def test_defaults_when_absent(self):
        empty = os.path.join(self.tmp.name, "empty.ini")
        open(empty, "w").close()
        s = lcc.read_settings(empty)
        self.assertFalse(s.enabled)
        self.assertEqual(s.call_model, "")
        self.assertEqual(s.max_minutes, lcc.DEFAULT_MAX_MINUTES)
        self.assertEqual(s.calls_per_cycle, 5)
        self.assertEqual(s.reasoning_effort, "auto")

    def test_what_calls_run_on_and_the_voice_thinking_are_read(self):
        s = lcc.read_settings(self.setup_ini)      # neither key is in the file
        self.assertEqual((s.voice_route, s.voice_thinking), ("versavoice", "medium"))
        for stored, expected in (("openai", "openai"), (" OpenAI ", "openai"), ("versavoice", "versavoice"),
                                 ("google", "versavoice"), ("", "versavoice")):
            path = os.path.join(self.tmp.name, "v.ini")
            with open(path, "w") as f:
                f.write(f"[live_call]\nvoice_route={stored}\n")
            self.assertEqual(lcc.read_settings(path).voice_route, expected, stored)
        for stored, expected in (("minimal", "minimal"), ("HIGH", "high"), ("max", "medium"), ("", "medium")):
            path = os.path.join(self.tmp.name, "t.ini")
            with open(path, "w") as f:
                f.write(f"[live_call]\nvoice_thinking={stored}\n")
            self.assertEqual(lcc.read_settings(path).voice_thinking, expected, stored)

    def test_reasoning_level_is_read_and_a_wrong_value_falls_back(self):
        for stored, expected in (("low", "low"), ("HIGH", "high"), ("auto", "auto"), ("max", "auto"), ("", "auto")):
            path = os.path.join(self.tmp.name, "r.ini")
            with open(path, "w") as f:
                f.write(f"[live_call]\nreasoning_effort={stored}\n")
            self.assertEqual(lcc.read_settings(path).reasoning_effort, expected, stored)


class TestCallEffort(unittest.TestCase):
    """The reasoning level a call turn asks for (state_live_voice_call.md §3.13)."""

    def test_auto_uses_the_level_shipped_for_the_model(self):
        allowed = ("low", "medium", "high")
        self.assertEqual(lcc.call_effort(allowed, "auto", "low"), "low")
        self.assertEqual(lcc.call_effort(allowed, "auto", "medium"), "medium")
        self.assertEqual(lcc.call_effort(allowed, "auto", ""), "medium")       # nothing shipped
        self.assertEqual(lcc.call_effort(allowed, "auto", "xhigh"), "medium")  # not a call level

    def test_a_chosen_level_overrides_the_shipped_one(self):
        allowed = ("low", "medium", "high")
        self.assertEqual(lcc.call_effort(allowed, "medium", "low"), "medium")
        self.assertEqual(lcc.call_effort(allowed, "low", "medium"), "low")
        self.assertEqual(lcc.call_effort(allowed, "high", "low"), "high")

    def test_medium_where_the_model_has_it(self):
        self.assertEqual(lcc.call_effort(("low", "medium", "high")), "medium")
        self.assertEqual(lcc.call_effort(("none", "low", "medium", "high", "xhigh", "max")), "medium")

    def test_nearest_level_below_when_medium_is_missing(self):
        self.assertEqual(lcc.call_effort(("low", "high", "max")), "low")
        self.assertEqual(lcc.call_effort(("none", "low", "high", "max")), "low")

    def test_lowest_reasoning_level_when_nothing_is_at_or_below(self):
        self.assertEqual(lcc.call_effort(("high", "xhigh")), "high")
        self.assertEqual(lcc.call_effort(("none", "high")), "high")

    def test_a_model_that_cannot_reason(self):
        self.assertEqual(lcc.call_effort(("none",)), "none")
        self.assertIsNone(lcc.call_effort(()))

    def test_the_setting_moves_the_level(self):
        allowed = ("low", "medium", "high", "xhigh")
        self.assertEqual(lcc.call_effort(allowed, "low"), "low")
        self.assertEqual(lcc.call_effort(allowed, "high"), "high")
        self.assertEqual(lcc.call_effort(allowed, "nonsense"), "medium")


class TestCallCapable(_Files):
    def test_site_layer_adds_and_removes(self):
        keys = lcc.call_capable_keys(self.models)
        self.assertEqual(keys, {"gemini-3.7-flash", "gemma4:e4b", "gpt-5.6-luna"})
        self.assertFalse(lcc.is_call_capable("grok-4.6", self.models))

    def test_shipped_keys_ignore_site_layer(self):
        self.assertEqual(
            lcc.shipped_call_capable_keys(self.models),
            {"gemini-3.7-flash", "grok-4.6", "gemma4:e4b"},
        )

    def test_selectable_needs_enabled_and_keyed(self):
        rows = lcc.selectable_call_models(models_ini=self.models, key_check=lambda slug: slug == "google")
        self.assertEqual([r["key"] for r in rows], ["gemini-3.7-flash"])

    def test_display_is_provider_then_model_name(self):
        labels = {"google": "Google", "openrouter": "OpenRouter", "xai": "xAI"}
        self.assertEqual(
            lcc.model_display("x-ai/grok-4.6", {"provider": "openrouter", "label": "Grok 4.6 — xAI flagship"}, labels),
            "OpenRouter — Grok 4.6",
        )
        self.assertEqual(
            lcc.model_display("gemini-3.7-flash", {"provider": "google", "label": "Gemini 3.7 Flash"}, labels),
            "Google — Gemini 3.7 Flash",
        )
        self.assertEqual(lcc.model_display("mystery", None, labels), "mystery")

    def test_selectable_sorted_by_display(self):
        with unittest.mock.patch.object(lcc, "provider_labels",
                                        return_value={"google": "Google", "openai": "OpenAI"}):
            rows = lcc.selectable_call_models(models_ini=self.models, key_check=lambda slug: True)
        self.assertEqual([r["display"] for r in rows], ["Google — Gemini 3.7 Flash", "OpenAI — GPT-5.6 Luna"])

    def test_order_is_the_shipped_order_then_site_keys_by_name(self):
        self.assertEqual(lcc.call_order(self.models), ["gemini-3.7-flash", "gemma4:e4b", "gpt-5.6-luna"])

    def test_suggested_is_the_first_usable_key_in_order(self):
        both = lcc.selectable_call_models(models_ini=self.models, key_check=lambda slug: True)
        self.assertEqual([r["key"] for r in both if r["suggested"]], ["gemini-3.7-flash"])
        self.assertEqual(lcc.suggested_call_model(models_ini=self.models, key_check=lambda slug: True),
                         "gemini-3.7-flash")
        self.assertEqual(lcc.suggested_call_model(models_ini=self.models, key_check=lambda slug: slug == "openai"),
                         "gpt-5.6-luna")
        self.assertEqual(lcc.suggested_call_model(models_ini=self.models, key_check=lambda slug: False), "")

    def test_site_layer_value(self):
        shipped = {"grok-4.6"}
        self.assertIsNone(lcc.site_layer_value("grok-4.6", True, shipped))
        self.assertEqual(lcc.site_layer_value("grok-4.6", False, shipped), "false")
        self.assertEqual(lcc.site_layer_value("gpt-5.6-luna", True, shipped), "true")
        self.assertIsNone(lcc.site_layer_value("gpt-5.6-luna", False, shipped))


OFFERED = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1",
                         ("minimal", "low", "medium", "high"), 1000)
NOT_OFFERED = lcc.VoiceOffer(False, "not_open", "gemini-live-1", "Gemini Live 1",
                             ("minimal", "low", "medium", "high"), 1000)
NOT_KNOWN = lcc.VoiceOffer()


class TestVoiceRouteTable(unittest.TestCase):
    """The route a call takes (state_live_voice_call.md §3.17, "Settings and the gate")."""

    def test_the_table(self):
        V, O = lcc.VERSAVOICE_ROUTE, lcc.OPENAI_ROUTE
        table = [
            # chosen, VersaVoice AI offered, OpenAI key → the call runs on
            (V, True, True, V),
            (V, True, False, V),
            (V, False, True, O),
            (O, True, True, O),
            (O, False, True, O),
            (O, True, False, V),
            (V, False, False, ""),
            (O, False, False, ""),
            # VersaVoice AI has not answered yet: its route is asked for, never guessed away.
            (V, None, True, V),
            (V, None, False, V),
            (O, None, True, O),
            (O, None, False, V),
        ]
        for chosen, offered, keyed, expected in table:
            self.assertEqual(lcc.resolve_voice_route(chosen, offered, keyed), expected,
                             (chosen, offered, keyed))

    def test_a_stored_value_that_is_not_a_route_is_the_stock_one(self):
        self.assertEqual(lcc.resolve_voice_route("google", True, True), lcc.VERSAVOICE_ROUTE)

    def test_stock_is_versavoice_and_medium(self):
        self.assertEqual(lcc.DEFAULT_VOICE_ROUTE, "versavoice")
        self.assertEqual(lcc.DEFAULT_VOICE_THINKING, "medium")
        self.assertEqual(lcc.VOICE_THINKING_LEVELS, ("minimal", "low", "medium", "high"))


class TestACallThatCannotStartOnTheOpenAiKey(unittest.TestCase):
    """D59 (LVC-74): the codes, and the one message to the Primary User."""

    def test_what_openai_answered_becomes_one_of_five_codes(self):
        for status, code in ((None, "no_answer"), (408, "no_answer"), (500, "no_answer"),
                             (503, "no_answer"), (401, "key_refused"), (403, "key_refused"),
                             (402, "over_limit"), (429, "over_limit"), (400, "refused"),
                             (404, "refused"), (200, "refused")):
            self.assertEqual(lcc.openai_start_failure(status), code, status)
            self.assertIn(code, lcc.OPENAI_START_FAILURES)

    def test_the_message_when_the_call_ran_on_versavoice_ai(self):
        self.assertEqual(
            lcc.calls_moved_message("over_limit", True),
            "A live call could not start on your OpenAI key: the OpenAI account is out of credit or "
            "over its limit. The call ran on VersaVoice AI's live calling instead, and your calls now "
            "run on VersaVoice AI. A call there takes Neural Credits from your balance. To use your "
            "OpenAI key again, put the key right and choose it under \"Calls run on\", in agitop or "
            "in the app.")

    def test_the_message_when_the_call_could_not_be_connected(self):
        self.assertEqual(
            lcc.calls_moved_message("no_answer", False),
            "A live call could not start on your OpenAI key: OpenAI did not answer. The call could "
            "not be connected, and your calls now run on VersaVoice AI. A call there takes Neural "
            "Credits from your balance. To use your OpenAI key again, put the key right and choose it "
            "under \"Calls run on\", in agitop or in the app.")

    def test_a_lifeline_line_and_a_log_that_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lifeline.log")
            lcc.lifeline_note("calls switched", path)
            with open(path) as f:
                self.assertRegex(f.read(), r"^\[\d{4}-\d\d-\d\dT[\d:]+[+-]\d{4}\] \[LIVE CALL\] calls switched\n$")
            lcc.lifeline_note("nothing breaks", os.path.join(tmp, "no", "such", "folder", "x.log"))


class TestVoiceOffer(unittest.TestCase):
    """VersaVoice AI's answer, kept on the machine with its time."""

    SENT = {"offered": True, "reason": "", "thinkingLevels": ["low", "medium", "loud"],
            "model": "gemini-live-1", "modelName": "Gemini Live 1"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "offer")

    def tearDown(self):
        self.tmp.cleanup()

    def test_kept_and_read_back(self):
        self.assertTrue(lcc.write_voice_offer(self.SENT, self.path, now=5000))
        offer = lcc.read_voice_offer(self.path, now=5600)
        self.assertEqual(offer, lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1",
                                               ("low", "medium"), 5000))
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o644)
        self.assertEqual(os.listdir(self.tmp.name), ["offer"])     # no file left beside it

    def test_no_file_is_not_known(self):
        self.assertEqual(lcc.read_voice_offer(self.path), lcc.VoiceOffer())
        self.assertIsNone(lcc.read_voice_offer(self.path).offered)

    def test_a_file_that_is_not_an_answer_is_not_known(self):
        for text in ("", "not json", "[]", '{"offered": "yes", "at": 5000}', '{"at": 5000}',
                     '{"offered": true, "at": "then"}', '{"offered": true, "at": 1e999}',
                     '{"offered": true, "at": Infinity}', '{"offered": true, "at": NaN}'):
            with open(self.path, "w") as f:
                f.write(text)
            self.assertIsNone(lcc.read_voice_offer(self.path, now=5000).offered, text)

    def test_what_is_not_an_answer_is_not_kept(self):
        for raw in (None, "yes", [], {}, {"offered": "true"}, {"reason": "not_open"}):
            self.assertFalse(lcc.write_voice_offer(raw, self.path, now=5000), raw)
        self.assertFalse(os.path.exists(self.path))

    def test_an_answer_older_than_a_day_is_not_known_again(self):
        lcc.write_voice_offer({**self.SENT, "offered": False, "reason": "not_open"}, self.path, now=5000)
        day = lcc.VOICE_OFFER_KEPT_SECONDS
        self.assertEqual(day, 24 * 3600)
        self.assertIs(lcc.read_voice_offer(self.path, now=5000 + day).offered, False)
        late = lcc.read_voice_offer(self.path, now=5000 + day + 1)
        self.assertIsNone(late.offered)
        # What is known of the model stays for the screens.
        self.assertEqual((late.model_name, late.thinking_levels, late.at), ("Gemini Live 1", ("low", "medium"), 5000))
        # A time in the future (a clock set back) is not trusted either.
        self.assertIsNone(lcc.read_voice_offer(self.path, now=4000).offered)

    def test_a_refused_call_is_kept_as_not_offered(self):
        lcc.write_voice_offer(self.SENT, self.path, now=5000)
        self.assertTrue(lcc.voice_offer_refused(self.path, now=6000))
        offer = lcc.read_voice_offer(self.path, now=6000)
        self.assertEqual((offer.offered, offer.reason, offer.at), (False, "not_open", 6000))
        self.assertEqual((offer.model, offer.model_name, offer.thinking_levels),
                         ("gemini-live-1", "Gemini Live 1", ("low", "medium")))

    # LVC-58: what a minute of a call takes, as VersaVoice AI sends it.
    def test_what_a_minute_takes_is_kept_with_the_answer(self):
        lcc.write_voice_offer({**self.SENT, "creditsPerMinute": 11.02}, self.path, now=5000)
        self.assertEqual(lcc.read_voice_offer(self.path, now=5600).credits_per_minute, 11.02)
        # It stays for the screens when the answer is a day old, and when a call is refused.
        late = lcc.read_voice_offer(self.path, now=5000 + lcc.VOICE_OFFER_KEPT_SECONDS + 1)
        self.assertEqual((late.offered, late.credits_per_minute), (None, 11.02))
        lcc.voice_offer_refused(self.path, now=6000)
        self.assertEqual(lcc.read_voice_offer(self.path, now=6000).credits_per_minute, 11.02)

    def test_a_figure_that_is_not_an_amount_is_not_kept(self):
        for sent in ("11.02", True, 0, -1, None, [11.02], float("inf"), float("nan")):
            lcc.write_voice_offer({**self.SENT, "creditsPerMinute": sent}, self.path, now=5000)
            offer = lcc.read_voice_offer(self.path, now=5600)
            self.assertIs(offer.offered, True, sent)
            self.assertIsNone(offer.credits_per_minute, sent)
        # An answer without the figure (VersaVoice AI before LVC-58) is an answer.
        lcc.write_voice_offer(self.SENT, self.path, now=5000)
        self.assertIsNone(lcc.read_voice_offer(self.path, now=5600).credits_per_minute)

    def test_a_refused_call_with_nothing_kept_before(self):
        self.assertTrue(lcc.voice_offer_refused(self.path, now=6000))
        self.assertIs(lcc.read_voice_offer(self.path, now=6000).offered, False)

    def test_a_model_with_no_name_is_shown_by_its_id(self):
        offer = lcc.voice_offer_from({"offered": True, "model": "gemini-live-2"}, 1)
        self.assertEqual((offer.model, offer.model_name, offer.thinking_levels), ("gemini-live-2", "gemini-live-2", ()))

    def test_a_folder_that_cannot_be_written(self):
        self.assertFalse(lcc.write_voice_offer(self.SENT, os.path.join(self.tmp.name, "none", "offer")))

    def test_the_file_is_in_coas_data_folder(self):
        with unittest.mock.patch.dict(os.environ, {"VERSA_STATE_DIR": self.tmp.name}):
            os.environ.pop("AGICTL_VV_VOICE_OFFER", None)
            self.assertEqual(lcc.voice_offer_path(), os.path.join(self.tmp.name, "coa", ".vv_live_call_voice"))
        with unittest.mock.patch.dict(os.environ, {"AGICTL_VV_VOICE_OFFER": self.path}):
            self.assertEqual(lcc.voice_offer_path(), self.path)


class TestVoiceRouting(_Files):
    """What the screens say about the two routes (the mock-up's points W7 and W10)."""

    def _routing(self, offer, keyed=True, **overrides):
        base = lcc.read_settings(self.setup_ini)
        settings = lcc.LiveCallSettings(**{**base.__dict__, "voice_model": "gpt-live-1.2", **overrides})
        return lcc.voice_routing(settings, offer=offer, key_check=lambda slug: keyed and slug == "openai")

    def test_both_usable_versavoice_chosen(self):
        r = self._routing(OFFERED)
        self.assertEqual((r.chosen, r.route, r.confirmed), ("versavoice", "versavoice", True))
        self.assertEqual(r.versavoice.beside(), "Gemini Live 1 · paid from your VersaVoice AI balance")
        self.assertEqual(r.openai.beside(), "GPT-Live 1.2 · paid on your OpenAI account")
        self.assertEqual(r.in_use(), "calls run on VersaVoice AI (Gemini Live 1)")
        self.assertEqual(r.reasons(), [])

    def test_what_a_minute_takes_stands_beside_versavoice_ai(self):
        # LVC-58: the figure is VersaVoice AI's; the machine has none of its own.
        priced = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", (), 1000, 11.02)
        r = self._routing(priced)
        self.assertEqual(r.versavoice.beside(), "Gemini Live 1 · paid from your VersaVoice AI balance, "
                                                "11.02 Neural Credits a minute")
        self.assertEqual(r.openai.beside(), "GPT-Live 1.2 · paid on your OpenAI account")
        whole = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", (), 1000, 12)
        self.assertIn("12.00 Neural Credits a minute", self._routing(whole).versavoice.beside())
        # Not offered: why it cannot be used, and no figure.
        closed = lcc.VoiceOffer(False, "not_open", "gemini-live-1", "Gemini Live 1", (), 1000, 11.02)
        self.assertEqual(self._routing(closed).versavoice.beside(),
                         "Gemini Live 1 · not available: not offered to this account yet")

    def test_openai_chosen(self):
        r = self._routing(OFFERED, voice_route="openai")
        self.assertEqual(r.route, "openai")
        self.assertEqual(r.in_use(), "calls run on your own OpenAI key (GPT-Live 1.2)")

    def test_versavoice_chosen_and_not_offered(self):
        r = self._routing(NOT_OFFERED)
        self.assertEqual(r.route, "openai")
        self.assertEqual((r.versavoice.usable, r.versavoice.reason), (False, "not_offered"))
        self.assertEqual(r.versavoice.beside(), "Gemini Live 1 · not available: not offered to this account yet")
        self.assertEqual(r.in_use(), "calls run on your own OpenAI key (GPT-Live 1.2). "
                                     "VersaVoice AI is chosen and is not offered to this account yet.")

    def test_openai_chosen_and_no_key(self):
        r = self._routing(OFFERED, keyed=False, voice_route="openai")
        self.assertEqual(r.route, "versavoice")
        self.assertEqual((r.openai.usable, r.openai.reason), (False, "no_key"))
        self.assertEqual(r.openai.beside(), "GPT-Live 1.2 · not available: OpenAI provider has no API key")
        self.assertEqual(r.in_use(), "calls run on VersaVoice AI (Gemini Live 1). "
                                     "Your own OpenAI key is chosen and the OpenAI provider has no API key.")

    def test_neither(self):
        for chosen in lcc.VOICE_ROUTES:
            r = self._routing(NOT_OFFERED, keyed=False, voice_route=chosen)
            self.assertEqual((r.route, r.in_use()), ("", ""))
            self.assertEqual(r.reasons(), ["VersaVoice AI is not offered to this account yet",
                                           "OpenAI provider has no API key (GPT-Live)"])

    def test_versavoice_has_not_answered_yet(self):
        r = self._routing(NOT_KNOWN, keyed=False)
        self.assertEqual((r.route, r.confirmed, r.versavoice.usable), ("versavoice", False, True))
        self.assertEqual(r.versavoice.beside(), "paid from your VersaVoice AI balance")
        self.assertEqual(r.in_use(), "calls run on VersaVoice AI. VersaVoice AI has not confirmed it "
                                     "for this account yet: the first call does")
        self.assertEqual(r.reasons(), [])
        # With the OpenAI key chosen and usable, nothing is said about VersaVoice AI.
        self.assertEqual(self._routing(NOT_KNOWN, voice_route="openai").in_use(),
                         "calls run on your own OpenAI key (GPT-Live 1.2)")

    def test_a_voice_model_with_no_name_is_shown_by_its_id(self):
        r = self._routing(OFFERED, voice_route="openai", voice_model="gpt-live-9")
        self.assertEqual((r.openai.model, r.openai.model_name), ("gpt-live-9", "gpt-live-9"))
        self.assertEqual(lcc.voice_model_name("gpt-live-1"), "GPT-Live 1")

    def test_what_the_app_is_told(self):
        self.assertEqual(self._routing(NOT_OFFERED).app_view(), {
            "route": "openai",
            "routes": {
                "versavoice": {"usable": False, "reason": "not_offered", "model": "gemini-live-1",
                               "modelName": "Gemini Live 1"},
                "openai": {"usable": True, "reason": "", "model": "gpt-live-1.2", "modelName": "GPT-Live 1.2"},
            },
        })
        # No time and nothing that changes by itself is in it: it is part of what the sync compares.
        self.assertEqual(self._routing(OFFERED).app_view(),
                         self._routing(lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1",
                                                      ("minimal", "low", "medium", "high"), 99999)).app_view())

    def test_a_voice_thinking_level_versavoice_does_not_take(self):
        narrowed = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", ("low", "medium"), 1000)
        r = self._routing(narrowed, voice_thinking="high")
        self.assertIn("Voice thinking 'high' is not a level VersaVoice AI takes (low, medium)", r.thinking_refused())
        self.assertEqual(r.reasons(), [r.thinking_refused()])
        # Not a reason while calls run on the OpenAI key, and none before VersaVoice AI named its levels.
        self.assertEqual(self._routing(narrowed, voice_thinking="high", voice_route="openai").reasons(), [])
        self.assertEqual(self._routing(NOT_KNOWN, voice_thinking="high").reasons(), [])
        self.assertEqual(self._routing(narrowed, voice_thinking="low").reasons(), [])

    def test_the_answer_kept_on_the_machine_is_read_when_none_is_given(self):
        path = os.path.join(self.tmp.name, "offer")
        lcc.write_voice_offer({"offered": False, "reason": "not_open"}, path)
        with unittest.mock.patch.dict(os.environ, {"AGICTL_VV_VOICE_OFFER": path}):
            settings = lcc.read_settings(self.setup_ini)
            self.assertEqual(lcc.voice_routing(settings, key_check=lambda slug: True).route, "openai")
            gate = lcc.evaluate_gate("coa", settings=settings, models_ini=self.models, key_check=lambda slug: False)
            self.assertIn("VersaVoice AI is not offered to this account yet", gate.reasons)


class TestGate(_Files):
    def _gate(self, agent="coa", keyed=("openai", "google"), offer=NOT_OFFERED, **setting_overrides):
        base = lcc.read_settings(self.setup_ini)
        settings = lcc.LiveCallSettings(**{**base.__dict__, **setting_overrides})
        return lcc.evaluate_gate(agent, settings=settings, models_ini=self.models,
                                 key_check=lambda slug: slug in keyed, offer=offer)

    def test_ready(self):
        gate = self._gate()
        self.assertTrue(gate.ok, gate.reasons)
        self.assertEqual(gate.call_provider, "google")

    def test_sub_agent_refused(self):
        gate = self._gate(agent="web-dev")
        self.assertFalse(gate.ok)
        self.assertIn("only COA can place calls", gate.reasons)

    def test_feature_off(self):
        self.assertFalse(self._gate(enabled=False).ok)

    def test_no_openai_key(self):
        gate = self._gate(keyed=("google",))
        self.assertTrue(any("OpenAI" in r for r in gate.reasons))

    def test_a_voice_route_is_ready(self):
        # Rule 16: one of the two is enough.
        on_openai = self._gate()
        self.assertTrue(on_openai.ok, on_openai.reasons)
        self.assertEqual(on_openai.voice_route, "openai")
        on_versavoice = self._gate(keyed=("google",), offer=OFFERED)
        self.assertTrue(on_versavoice.ok, on_versavoice.reasons)
        self.assertEqual(on_versavoice.voice_route, "versavoice")
        self.assertEqual(self._gate(offer=OFFERED).voice_route, "versavoice")
        self.assertEqual(self._gate(offer=OFFERED, voice_route="openai").voice_route, "openai")
        not_asked_yet = self._gate(keyed=("google",), offer=NOT_KNOWN)
        self.assertTrue(not_asked_yet.ok, not_asked_yet.reasons)
        self.assertEqual(not_asked_yet.voice_route, "versavoice")

    def test_neither_voice_route_names_both_reasons(self):
        gate = self._gate(keyed=("google",))
        self.assertFalse(gate.ok)
        self.assertEqual(gate.voice_route, "")
        self.assertEqual(gate.reasons, ["VersaVoice AI is not offered to this account yet",
                                        "OpenAI provider has no API key (GPT-Live)"])
        self.assertEqual(gate.summary(), "VersaVoice AI is not offered to this account yet; "
                                         "OpenAI provider has no API key (GPT-Live)")

    def test_a_voice_thinking_level_that_is_refused_closes_the_gate(self):
        narrowed = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", ("low",), 1000)
        gate = self._gate(offer=narrowed, voice_thinking="high")
        self.assertFalse(gate.ok)
        self.assertTrue(any("Voice thinking 'high'" in r for r in gate.reasons))

    def test_live_call_off_keeps_its_words(self):
        # agictl/vv_requests.py reads these words.
        self.assertIn("Live Call is off ([features] live_call)", self._gate(enabled=False).reasons)

    def test_call_model_provider_unkeyed(self):
        gate = self._gate(keyed=("openai",))
        self.assertTrue(any("provider 'google'" in r for r in gate.reasons))

    def test_call_model_not_call_capable(self):
        gate = self._gate(call_model="grok-4.6", keyed=("openai", "xai"))
        self.assertTrue(any("not call-capable" in r for r in gate.reasons))

    def test_empty_call_model(self):
        gate = self._gate(call_model="")
        self.assertTrue(any("no call model" in r for r in gate.reasons))

    def test_disabled_catalog_row(self):
        gate = self._gate(call_model="gemma4:e4b", keyed=("openai", "llamacpp"))
        self.assertTrue(any("disabled" in r for r in gate.reasons))


class TestValidateSetting(_Files):
    def _v(self, section, key, value):
        return lcc.validate_setting(section, key, value, models_ini=self.models)

    def test_feature_flag(self):
        self.assertEqual(self._v("features", "live_call", "TRUE"), (True, "", "true"))
        self.assertFalse(self._v("features", "live_call", "maybe")[0])

    def test_call_model(self):
        self.assertTrue(self._v("live_call", "call_model", "")[0])
        self.assertTrue(self._v("live_call", "call_model", "gemini-3.7-flash")[0])
        self.assertIn("not a call-capable", self._v("live_call", "call_model", "grok-4.6")[1])
        self.assertIn("not an enabled model", self._v("live_call", "call_model", "gemma4:e4b")[1])

    def test_numbers_and_unknown_keys(self):
        self.assertEqual(self._v("live_call", "max_minutes", " 25 "), (True, "", "25"))
        self.assertFalse(self._v("live_call", "max_minutes", "20")[0])
        self.assertIn("one of 5, 10, 15, 25, 45, 60", self._v("live_call", "max_minutes", "90")[1])
        self.assertEqual(self._v("live_call", "max_minutes", "60"), (True, "", "60"))
        self.assertFalse(self._v("live_call", "max_minutes", "abc")[0])
        self.assertFalse(self._v("live_call", "join_timeout_seconds", "abc")[0])
        self.assertEqual(self._v("live_call", "calls_per_cycle", "3"), (True, "", "3"))
        self.assertFalse(self._v("live_call", "calls_per_cycle", "0")[0])
        self.assertFalse(self._v("live_call", "calls_per_cycle", "6")[0])
        self.assertFalse(self._v("live_call", "voice_model", "")[0])
        self.assertFalse(self._v("live_call", "ringtone", "x")[0])

    def test_what_calls_run_on_and_voice_thinking(self):
        self.assertEqual(self._v("live_call", "voice_route", "OpenAI"), (True, "", "openai"))
        self.assertEqual(self._v("live_call", "voice_route", "versavoice"), (True, "", "versavoice"))
        ok, err, _ = self._v("live_call", "voice_route", "google")
        self.assertFalse(ok)
        self.assertIn("versavoice, openai", err)
        self.assertEqual(self._v("live_call", "voice_thinking", "Minimal"), (True, "", "minimal"))
        ok, err, _ = self._v("live_call", "voice_thinking", "max")
        self.assertFalse(ok)
        self.assertIn("minimal, low, medium, high", err)

    def test_reasoning_effort(self):
        self.assertEqual(self._v("live_call", "reasoning_effort", "High"), (True, "", "high"))
        self.assertEqual(self._v("live_call", "reasoning_effort", "auto"), (True, "", "auto"))
        ok, err, _ = self._v("live_call", "reasoning_effort", "max")
        self.assertFalse(ok)
        self.assertIn("auto, low, medium, high", err)

    def test_narrate_progress(self):
        self.assertEqual(self._v("live_call", "narrate_progress", "False"), (True, "", "false"))
        self.assertFalse(self._v("live_call", "narrate_progress", "sometimes")[0])
        self.assertTrue(lcc.read_settings(self.setup_ini).narrate_progress)

    def test_other_sections_pass_through(self):
        self.assertEqual(self._v("search", "enabled", "true"), (True, "", "true"))


class TestShippedStock(unittest.TestCase):
    STOCK = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "models.ini.stock"))
    # Best first; for each model the provider's own key, then its OpenRouter alias (§3.13).
    ORDER = [
        "claude-sonnet-5-5", "anthropic/claude-sonnet-5.5",
        "gemini-4-hydrogen", "google/gemini-4-hydrogen",
        "claude-opus-5-5", "anthropic/claude-opus-5.5",
        "claude-sonnet-5", "anthropic/claude-sonnet-5",
        "claude-opus-4-8", "anthropic/claude-opus-4.8",
        "grok-4.6", "x-ai/grok-4.6",
        "gemini-3.7-flash", "google/gemini-3.7-flash",
        # No API of their own here: the OpenRouter key alone (2026-12-06; 1214 on 2026-12-19).
        "deepseek/deepseek-v4.1-flash-1214",
        "deepseek/deepseek-v4.1-flash-1017",
        "z-ai/glm-5.3-flash",
    ]
    OPENROUTER_ONLY = (
        "deepseek/deepseek-v4.1-flash-1214", "deepseek/deepseek-v4.1-flash-1017", "z-ai/glm-5.3-flash",
    )

    def test_stock_call_models_in_order_of_preference(self):
        self.assertEqual(lcc.call_order(self.STOCK), self.ORDER)
        self.assertEqual(lcc.shipped_call_capable_keys(self.STOCK), set(self.ORDER))

    def test_carbon_and_fable_are_not_shipped_call_models(self):
        """Carbon answered in about 35 s; Fable is the most expensive model (§6, 2026-11-16)."""
        for key in ("gemini-4-carbon", "google/gemini-4-carbon", "claude-fable-5-2", "anthropic/claude-fable-5.2"):
            self.assertNotIn(key, self.ORDER)

    def test_every_stock_call_model_is_a_stock_catalog_model_with_its_own_key_first(self):
        library = lcc._read_raw_section(self.STOCK, "catalog_library")
        paired = [key for key in self.ORDER if key not in self.OPENROUTER_ONLY]
        for key in self.OPENROUTER_ONLY:
            self.assertEqual(library[key].split("|")[1], "openrouter", key)
        for own, alias in zip(paired[0::2], paired[1::2]):
            self.assertIn(own, library)
            self.assertIn(alias, library)
            self.assertNotEqual(library[own].split("|")[1], "openrouter", own)
            self.assertEqual(library[alias].split("|")[1], "openrouter", alias)

    def _suggest(self, keyed):
        library = lcc._read_raw_section(self.STOCK, "catalog_library")
        catalog = {key: {"enabled": True, "provider": row.split("|")[1], "label": row.split("|")[-1]}
                   for key, row in library.items()}
        return lcc.suggested_call_model(models_ini=self.STOCK, catalog=catalog,
                                        key_check=lambda slug: slug in keyed)

    def test_suggested_call_model_by_which_keys_exist(self):
        self.assertEqual(self._suggest({"anthropic", "openrouter", "google"}), "claude-sonnet-5-5")
        self.assertEqual(self._suggest({"openrouter"}), "anthropic/claude-sonnet-5.5")
        self.assertEqual(self._suggest({"google", "openrouter"}), "anthropic/claude-sonnet-5.5")
        self.assertEqual(self._suggest({"google"}), "gemini-4-hydrogen")
        self.assertEqual(self._suggest({"xai"}), "grok-4.6")
        self.assertEqual(self._suggest({"openai"}), "")

    # Measured 2026-11-16 (state_live_voice_call.md §6).
    LEVELS = {
        "claude-sonnet-5-5": "medium", "anthropic/claude-sonnet-5.5": "medium",
        "gemini-4-hydrogen": "low", "google/gemini-4-hydrogen": "medium",
        "claude-opus-5-5": "medium", "anthropic/claude-opus-5.5": "medium",
        "claude-sonnet-5": "medium", "anthropic/claude-sonnet-5": "medium",
        "claude-opus-4-8": "medium", "anthropic/claude-opus-4.8": "medium",
        "grok-4.6": "low", "x-ai/grok-4.6": "low",
        "gemini-3.7-flash": "low", "google/gemini-3.7-flash": "low",
        # Not timed yet: their lowest level with reasoning on (LVC-37).
        # Timed 2026-12-19: it has no medium, and high answers as fast as low.
        "deepseek/deepseek-v4.1-flash-1214": "high",
        "deepseek/deepseek-v4.1-flash-1017": "low", "z-ai/glm-5.3-flash": "low",
    }

    def test_every_stock_call_model_has_a_measured_level_it_can_run_at(self):
        import json
        params = lcc._read_raw_section(self.STOCK, "model_params")
        self.assertEqual(set(lcc._read_raw_section(self.STOCK, lcc.CALL_REASONING_SECTION)), set(self.ORDER))
        for key in self.ORDER:
            level = lcc.shipped_call_reasoning(key, self.STOCK)
            self.assertEqual(level, self.LEVELS[key], key)
            allowed = json.loads(params[f"model:{key}"])["allowed_reasoning_efforts"]
            self.assertEqual(lcc.call_effort_for(key, allowed, "auto", self.STOCK), level, key)

    def test_a_model_with_no_shipped_level_gets_medium_on_auto(self):
        self.assertEqual(lcc.shipped_call_reasoning("gpt-6.1-sol", self.STOCK), "")
        self.assertEqual(lcc.call_effort_for("gpt-6.1-sol", ("low", "medium", "high"), "auto", self.STOCK), "medium")

    def test_stock_setup_ini_is_on_and_runs_on_versavoice(self):
        """D55: on for a new install. D47, D53: calls run on VersaVoice AI, thinking at medium."""
        stock = os.path.join(os.path.dirname(__file__), "..", "..", "..", "setup.ini.stock")
        s = lcc.read_settings(os.path.abspath(stock))
        self.assertTrue(s.enabled)
        self.assertEqual((s.voice_route, s.voice_thinking), ("versavoice", "medium"))
        with open(os.path.abspath(stock), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("\nvoice_route=versavoice\n", text)     # stored, not only the code's default
        self.assertIn("\nvoice_thinking=medium\n", text)
        self.assertEqual(s.call_model, "")
        self.assertEqual((s.voice_model, s.max_minutes, s.join_timeout_seconds), ("gpt-live-1.2", 25, 45))
        self.assertEqual(s.calls_per_cycle, 5)
        self.assertTrue(s.narrate_progress)
        self.assertEqual(s.reasoning_effort, "auto")

    def test_voice_model_default_and_successor(self):
        # LVC-48: gpt-live-1 is retired by OpenAI (shut down 2027-06-01).
        self.assertEqual(lcc.DEFAULT_VOICE_MODEL, "gpt-live-1.2")
        self.assertEqual(lcc.successor_voice_model("gpt-live-1"), "gpt-live-1.2")
        self.assertEqual(lcc.successor_voice_model(" gpt-live-1 "), "gpt-live-1.2")
        for kept in ("gpt-live-1.1", "gpt-live-1.2", "another-voice", ""):
            self.assertEqual(lcc.successor_voice_model(kept), kept)
        # A successor is never itself retired: one setup run is enough.
        for successor in lcc.RETIRED_VOICE_MODELS.values():
            self.assertNotIn(successor, lcc.RETIRED_VOICE_MODELS)


class TestMaxMinutesChoices(unittest.TestCase):
    """state_live_chat.md D7: 5 / 10 / 15 / 25 / 45 / 60; other values snap on read."""

    def test_choices(self):
        self.assertEqual(lcc.MAX_MINUTES_CHOICES, (5, 10, 15, 25, 45, 60))
        self.assertEqual((lcc.DEFAULT_MAX_MINUTES, lcc.DEFAULT_CALLS_PER_CYCLE), (25, 5))
        self.assertIn(lcc.DEFAULT_MAX_MINUTES, lcc.MAX_MINUTES_CHOICES)

    def test_snap(self):
        cases = {"1": 5, "5": 5, "7": 5, "8": 10, "12": 10, "13": 15, "15": 15,
                 "20": 15, "21": 25, "35": 25, "36": 45, "52": 45, "53": 60, "90": 60,
                 "": 25, "x": 25}
        for raw, want in cases.items():
            self.assertEqual(lcc.snap_max_minutes(raw), want, raw)


if __name__ == "__main__":
    unittest.main()
