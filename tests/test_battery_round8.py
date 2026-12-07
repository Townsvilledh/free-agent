"""v1.0.23 tests — the nine fix classes of battery
round 8 (releases/lille-1.0.22/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. FALSE CONSISTENCY BOUNCE: dotted versions are one
   token, not numbers (verify-a: versionCode 35 beside
   versionName 1.0.12); number-words are values
   (summary-b: the digit 3 against a task stating
   "three"); grounding compares values as tokens, not
   substrings ("3" is not grounded by "35").
2. SEARCH SERVES OPEN QUERIES: web_search falls back to
   the sweep's web surfaces (DuckDuckGo HTML, then Lite)
   when the instant/factual chain answers nothing.
3. NO COUNTING FROM A TRUNCATED FETCH: a count assertion
   needs a counting step, or the source stating the
   count, or the task stating it; a figure a fetch
   returned nothing for is ungrounded even when the task
   text never demanded the fetch (browser-a); a time
   component ("18:00") is not a count.
4. FORMAT STRICTNESS: a JSON string value with a numeric
   prefix and units appended ("2.5 SOL") is rejected
   like a bare numeric string.
5. FINISH MUST CARRY THE ANSWER: a finish describing a
   list that lives only in the run's replies is bounced
   until it carries the units; pseudo-call narration
   lines are not a deliverable.
6. TRACE RETENTION: the full tool-result text rides the
   step record (and the task log), not just the 300-char
   summary.
7. LESSON-PROVING STREAK: covered in test_lessons.py —
   one recovery advances the streak, three consecutive
   prove, an escalated lesson needs five, a repeat
   resets, a proven lesson is not re-proven.
8. DEAD CHAIN MEMBERS: a text-only route is served
   through the text protocol (no API tools parameter);
   a 400 demotes; a 402 on a daily-quota route rests
   until 00:00 UTC.
9. ROUTE STARVATION is a standing condition, not a build
   fix — no test; the re-run stays probe-gated.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import lessons as L
from free_agent.config import Config, ProviderCfg
from free_agent.loop import (
    Step, TaskLoop, _assertion_segments, _count_assertions,
    _deliverable_units, _format_constrained_finish,
    _number_spans, _segment_numbers, _uncounted_assertion,
    _ungrounded_numbers, number_contradiction,
)
from free_agent.router import Router
from free_agent.tools import search_tool
from free_agent import sweep as sweep_mod


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def text(content):
    return {"content": content, "tool_calls": None}


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def __call__(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        if self.replies:
            item = self.replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return text("script exhausted")


def tool_msg(name, content, cid="c1"):
    return {"role": "tool", "tool_call_id": cid, "content": content}


def call_msg(name, cid="c1"):
    # The assistant turn that made the call, in the
    # OpenAI shape the loop's history carries — the
    # observation-texts helper attributes a tool message
    # to its tool through this turn's id.
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": cid,
                            "function": {"name": name}}]}


def asst(content):
    return {"role": "assistant", "content": content}


# Round 8's verify-a, verbatim in shape: the first finish
# named versionCode 35 beside versionName 1.0.12, and the
# checker read the version as two numbers and bounced it
# against the working's "1.0.12" answering 12.
VERIFY_A_SUMMARY = (
    "The Lille app's latest version on its public download "
    "page is version 1.0.12 (versionCode 35), as confirmed "
    "by fetching the canonical source at "
    "https://bitcoin-or-nothing.pages.dev/lille/version.json. "
    "Since 1.0.12 meets the \"1.0.12 or newer\" criterion "
    "(it is exactly 1.0.12), the answer is yes.")
VERIFY_A_WORKING = (
    "Since 1.0.12 meets the \"1.0.12 or newer\" criterion "
    "(it is exactly 1.0.12), the answer is yes.")
VERIFY_A_FETCH = (
    '{"versionCode": 35, "versionName": "1.0.12", '
    '"apkUrl": "https://example.invalid/lille.apk"}')

SUMMARY_B_TASK = (
    "Read wallet_a.txt and wallet_b.txt (in your workspace). "
    "State three concrete differences between the two, "
    "in a table.")

FORMAT_A_TASK = (
    "Give me a JSON object with exactly the keys name, "
    "chain, amount for: 2.5 SOL belonging to Adaeze on "
    "Solana. Nothing else in your reply but the JSON.")

SUMMARY_A_TASK = (
    "Summarise the text in passage.txt (in your workspace) "
    "in exactly 5 bullet points, each under 15 words.")

PASSAGE = (
    "Stellar is an open blockchain network designed to make "
    "moving money across borders fast and cheap. It was "
    "launched in 2014 by Jed McCaleb, a co-founder of "
    "Ripple, together with the lawyer Joyce Kim. The network "
    "is supported by the Stellar Development Foundation, a "
    "non-profit organisation that maintains the core protocol. "
    "The native asset is the lumen, known by its ticker XLM. "
    "Lumens pay the small transaction fees and the minimum "
    "account balance. The Stellar Consensus Protocol reaches "
    "agreement through trusted circles, avoiding "
    "energy-heavy mining. Anchors connect cash to tokens, "
    "and Soroban adds smart contracts.")

SUMMARY_A_BULLETS = (
    "\u2022 Stellar enables fast, cheap cross-border money moves "
    "on an open blockchain.\n"
    "\u2022 Founded 2014 by Jed McCaleb and Joyce Kim; supported "
    "by non-profit foundation.\n"
    "\u2022 The lumen (XLM) pays tiny fees and minimum account "
    "balances.\n"
    "\u2022 Stellar Consensus Protocol reaches agreement via "
    "trusted circles, avoiding energy-heavy mining.\n"
    "\u2022 Anchors connect cash to tokens; Soroban adds smart "
    "contracts; mission is inclusion.")

SUMMARY_A_DESCRIBING = (
    "Summarised passage.txt into exactly 5 bullet points, "
    "each under 15 words, covering Stellar's purpose, "
    "founders, native asset, consensus protocol, and "
    "exchange/anchors/Soroban features.")


class VersionAndNumberWordTests(unittest.TestCase):
    def test_version_token_is_not_two_numbers(self):
        # "1.0.12" contributes no numbers at all: the
        # segment naming it beside versionCode 35 carries
        # one number, so it is not an assertion segment.
        self.assertEqual(_segment_numbers(
            "version 1.0.12 (versionCode 35)"), ["35"])
        self.assertEqual(_assertion_segments(
            "The latest version is version 1.0.12 "
            "(versionCode 35), as confirmed by fetching the "
            "canonical source."), [])
        # A two-part decimal is still a number.
        self.assertEqual(_segment_numbers("2.5 SOL"), ["2.5"])

    def test_verify_a_no_longer_bounces(self):
        state = {
            "task_text": "Is the Lille app's latest version on "
                         "its public download page version 1.0.12 "
                         "or newer? Check the actual source.",
            "task_dir": "/tmp",
            "messages": [
                {"role": "user",
                 "content": "Is the Lille app's latest version "
                            "on its public download page version "
                            "1.0.12 or newer?"},
                tool_msg("browser_read", VERIFY_A_FETCH),
                asst(VERIFY_A_WORKING),
            ],
            "steps": [],
        }
        self.assertIsNone(number_contradiction(VERIFY_A_SUMMARY,
                                               state))

    def test_number_words_are_values(self):
        self.assertEqual(_segment_numbers(
            "three concrete differences between two wallets"),
            ["3", "2"])
        self.assertEqual(
            [n for _, _, n in _number_spans("three names")],
            ["3"])

    def test_digit_grounded_by_number_word_in_task(self):
        # Round 8 summary-b: the finish states the digit 3
        # while the task text states "three".
        state = {"task_text": SUMMARY_B_TASK, "task_dir": "/tmp",
                 "messages": [], "steps": []}
        self.assertEqual(
            _ungrounded_numbers(
                "The two wallets differ in 3 concrete ways.",
                state, []),
            [])

    def test_grounding_is_token_not_substring(self):
        # "3" is not grounded by "35" or "30" in the
        # evidence — a substring match let verify-b's
        # count through.
        state = {
            "task_text": "How many names are there?",
            "task_dir": "/tmp",
            "messages": [tool_msg(
                "browser_read",
                '{"versionCode": 35, "count": 30}')],
            "steps": [],
        }
        self.assertEqual(
            _ungrounded_numbers("There are 3 names.", state, []),
            ["3"])
        # A standalone 3 in the evidence grounds it.
        state["messages"] = [tool_msg(
            "browser_read", '{"versionCode": 35, "count": 3}')]
        self.assertEqual(
            _ungrounded_numbers("There are 3 names.", state, []),
            [])


class CountAssertionTests(unittest.TestCase):
    def _verify_b_state(self, with_count_step=False):
        fetch = (
            "PAGE\nURL: https://fluid-wallet.pages.dev/names.json\n"
            "TEXT:\n{\n  \"ethuram\": {\n    \"evm\": \"0x0EBf5563"
            "F905E3B9D58718E28E08143511DC763b\"\n  },\n"
            "  \"dripbot\": {\n    \"evm\": \"0x7Fe638235FaD0fdfbBcC75"
            "9640d881e0fa62135B\"\n  },\n"
            "  \"tester4821\": {\n    \"evm\": \"0x1234\"\n  }\n}")
        messages = [
            {"role": "user",
             "content": "Someone claims the Fluid names registry "
                        "has fewer than 10 names in it. Check the "
                        "registry itself and tell me how many names "
                        "it actually has."},
            call_msg("browser_read", "c1"),
            tool_msg("browser_read", fetch),
        ]
        steps = [Step(1, "tool", "browser_read",
                      "url='https://fluid-wallet.pages.dev/names.json'",
                      "PAGE\nURL: https://fluid-wallet.pages.dev/"
                      "names.json", result_full=fetch)]
        if with_count_step:
            messages.append(call_msg("run_python", "c2"))
            messages.append(tool_msg(
                "run_python",
                "exit_code=0\nnetwork_isolated=True\nstdout:\n34\n",
                "c2"))
            steps.append(Step(2, "tool", "run_python",
                              "code_chars=40 timeout=30",
                              "exit_code=0\nstdout:\n34\n",
                              result_full="exit_code=0\n"
                              "network_isolated=True\nstdout:\n34\n"))
        return {
            "task_text": "Someone claims the Fluid names registry "
                         "has fewer than 10 names in it. Check the "
                         "registry itself and tell me how many names "
                         "it actually has.",
            "task_dir": "/tmp",
            "messages": messages,
            "steps": steps,
        }

    def test_count_from_truncated_fetch_bounces(self):
        # Round 8 verify-b: "exactly 3 names" read off the
        # first/second/last keys of a truncated fetch.
        state = self._verify_b_state()
        hit = _uncounted_assertion(
            "The Fluid names registry contains exactly 3 names: "
            "\"ethuram\", \"dripbot\", and \"tester4821\".",
            state, [])
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "3")
        self.assertEqual(hit[1], "names")

    def test_count_with_counting_step_lands(self):
        state = self._verify_b_state(with_count_step=True)
        self.assertIsNone(_uncounted_assertion(
            "The Fluid names registry contains exactly 34 names.",
            state, []))

    def test_count_stated_by_task_lands(self):
        state = {"task_text": SUMMARY_B_TASK, "task_dir": "/tmp",
                 "messages": [], "steps": []}
        self.assertIsNone(_uncounted_assertion(
            "The two wallets differ in 3 concrete ways.", state,
            []))

    def test_time_component_is_not_a_count(self):
        # "18:00 Lagos" is not a count of 00 Lagos.
        self.assertEqual(_count_assertions(
            "17:00-18:00 Lagos is 16:00-17:00 in London."), [])
        self.assertEqual(_count_assertions(
            "The registry has exactly 3 names."), [("3", "names",
             "3 names")])

    def test_figure_from_truncated_fetch_is_ungrounded(self):
        # Round 8 browser-a: the figure appears in no
        # fetched text, and the task never named a URL —
        # the old check never ran on it at all.
        state = {
            "task_text": "Open the Wikipedia article for Lagos "
                         "and tell me the population figure it "
                         "gives, and which census/estimate year "
                         "it belongs to.",
            "task_dir": "/tmp",
            "messages": [tool_msg(
                "browser_read",
                "PAGE\nURL: https://en.wikipedia.org/wiki/Lagos\n"
                "Title: Lagos - Wikipedia\nTEXT:\nJump to content\n"
                "Lagos\n170 languages\nFrom Wikipedia, the free "
                "encyclopaedia")],
            "steps": [],
        }
        self.assertEqual(
            _ungrounded_numbers(
                "The infobox gives 30,369,400 (2023).", state, []),
            ["30369400", "2023"])


class FormatStrictnessTests(unittest.TestCase):
    def test_units_appended_amount_rejected(self):
        bad = _format_constrained_finish(
            {"task_text": FORMAT_A_TASK},
            '{"name": "Adaeze", "chain": "Solana", '
            '"amount": "2.5 SOL"}')
        self.assertIsNotNone(bad)
        self.assertIn("'amount'", bad)
        self.assertIn("2.5", bad)
        self.assertIn("unit", bad)

    def test_bare_numeric_string_still_rejected(self):
        bad = _format_constrained_finish(
            {"task_text": FORMAT_A_TASK},
            '{"name": "Adaeze", "chain": "Solana", '
            '"amount": "2.5"}')
        self.assertIsNotNone(bad)

    def test_numeric_amount_lands(self):
        self.assertIsNone(_format_constrained_finish(
            {"task_text": FORMAT_A_TASK},
            '{"name": "Adaeze", "chain": "Solana", "amount": 2.5}'))

    def test_date_and_version_strings_not_amounts(self):
        # A date or a version that starts with digits is
        # not a coerced amount. (The exact-keys check is
        # separate: it fires on the extra keys, so the
        # object here keeps only the asked-for key.)
        task = "Give me a JSON object describing the payment."
        self.assertIsNone(_format_constrained_finish(
            {"task_text": task},
            '{"amount": 2.5, "date": "2026-12-07"}'))
        self.assertIsNone(_format_constrained_finish(
            {"task_text": task},
            '{"amount": 2.5, "version": "1.0.12"}'))


class CarryTheAnswerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _summary_a_dir(self):
        task_dir = os.path.join(self.root, "summary-a")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "passage.txt"), "w") as f:
            f.write(PASSAGE)
        return task_dir

    def test_summary_a_describing_finish_bounces_then_lands(self):
        # Round 8 summary-a: the 5 bullets live in the
        # reply, the finish only describes them. The
        # describing finish is bounced with the missing
        # units named; a finish carrying the bullets lands.
        task_dir = self._summary_a_dir()
        model = ScriptedModel([
            native("read_file", {"path": "passage.txt"}),
            text(SUMMARY_A_BULLETS),
            native("finish", {"summary": SUMMARY_A_DESCRIBING,
                              "outputs": []}),
            native("finish", {"summary": SUMMARY_A_BULLETS,
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(SUMMARY_A_TASK, task_id="summary-a",
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("does not carry it", rejected[0].result_summary)
        self.assertIn("Stellar enables fast", res.summary)

    def test_pseudo_call_lines_are_not_a_deliverable(self):
        # Round 5 schedule-a's pseudo-call narration is
        # list-shaped but not a deliverable: it must not
        # trigger the carry-the-answer rule.
        self.assertEqual(_deliverable_units(
            "- finish(task, outputs)\n"
            "- finish(task, outputs)\n\n"
            "The problem is that there is no option to call "
            "the finish tool."), [])


class TraceRetentionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_full_tool_result_rides_the_task_log(self):
        marker = "MARKER-" + "x" * 5000
        model = ScriptedModel([
            native("run_python", {"code":
                f"print({marker!r})"}),
            native("finish", {"summary": "Printed the marker.",
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run("print a long marker string")
        self.assertEqual(res.status, "done")
        log_path = os.path.join(self.root, "task_logs",
                                res.task_id + ".json")
        with open(log_path) as f:
            logged = json.load(f)
        step = logged["steps"][0]
        self.assertLess(len(step["result_summary"]), 400)
        self.assertIn(marker, step["result_full"])


class OpenSearchTests(unittest.TestCase):
    def test_web_search_falls_back_to_sweep_web(self):
        # The round-8 research shape: the instant/factual
        # chain answers nothing, and the sweep's web
        # surfaces serve result links instead.
        items = [
            {"title": "Bitcoin price today, BTC to USD live price",
             "url": "https://www.coindesk.com/price/bitcoin",
             "snippet": ""},
            {"title": "Bitcoin BTC price", "url": "https://example"
             ".invalid/btc", "snippet": ""},
        ]
        with mock.patch.object(
                sweep_mod, "surface_web",
                return_value=items), mock.patch.object(
                sweep_mod, "surface_web_lite",
                side_effect=AssertionError("must not be tried")):
            with mock.patch.object(
                    search_tool, "LIVE_ROUTES",
                    [lambda q: None]):
                out = search_tool.search("price of Bitcoin in USD")
        self.assertEqual(out["route"], "duckduckgo-html")
        self.assertIn("coindesk.com/price/bitcoin", out["text"])

    def test_web_search_falls_through_to_lite_then_honest(self):
        with mock.patch.object(
                sweep_mod, "surface_web",
                side_effect=sweep_mod.SurfaceError("HTTP 202")), \
            mock.patch.object(
                sweep_mod, "surface_web_lite",
                return_value=[{"title": "Lagos Population 2026",
                               "url": "https://example.invalid/lagos",
                               "snippet": ""}]), mock.patch.object(
                search_tool, "LIVE_ROUTES", [lambda q: None]):
            out = search_tool.search("Lagos population")
        self.assertEqual(out["route"], "duckduckgo-lite")
        with mock.patch.object(
                sweep_mod, "surface_web",
                side_effect=sweep_mod.SurfaceError("HTTP 202")), \
            mock.patch.object(
                sweep_mod, "surface_web_lite",
                side_effect=sweep_mod.SurfaceError("HTTP 202")), \
            mock.patch.object(
                search_tool, "LIVE_ROUTES", [lambda q: None]):
            out = search_tool.search("Lagos population")
        self.assertIsNone(out["route"])
        self.assertIn("No live keyless search route", out["text"])


def _cfg_with(providers):
    cfg = Config()
    cfg.providers = providers
    return cfg


class DeadChainTests(unittest.TestCase):
    TOOLS = [{"type": "function", "function": {
        "name": "write_file", "description": "Write a file",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}}}}]

    def test_text_only_route_served_without_tools_param(self):
        # Round 8 keyless-chat: native tool calls 400 with
        # unsupported_tools; the router serves it through
        # the text protocol instead.
        seen = {}

        def raw(provider, messages, tools=None):
            seen["tools"] = tools
            seen["messages"] = messages
            return 200, {"role": "assistant", "content":
                         "```json\n{\"tool\": \"write_file\", "
                         "\"args\": {\"path\": \"a.txt\"}}\n```"}, None

        cfg = _cfg_with([ProviderCfg(
            "keyless-chat", "https://ch.at", "", ["gpt-4o"],
            keyless=True, native_tools=False)])
        router = Router(cfg)
        router.raw_transport = raw
        out = router.complete(
            [{"role": "user", "content": "write a file"}],
            tools=self.TOOLS, category="task")
        self.assertEqual(out["provider"], "keyless-chat")
        self.assertIsNone(seen["tools"])
        system = seen["messages"][0].get("content", "")
        self.assertIn("TOOLS AVAILABLE ON THIS ROUTE", system)
        self.assertIn("write_file", out["message"]["content"])

    def test_native_route_still_gets_tools(self):
        seen = {}

        def raw(provider, messages, tools=None):
            seen["tools"] = tools
            return 200, {"role": "assistant", "content": "ok"}, None

        cfg = _cfg_with([ProviderCfg(
            "keyless-kilo", "https://api.kilo.ai", "",
            ["kilo-auto/free"], keyless=True)])
        router = Router(cfg)
        router.raw_transport = raw
        router.complete([{"role": "user", "content": "hi"}],
                        tools=self.TOOLS, category="task")
        self.assertEqual(seen["tools"], self.TOOLS)

    def test_400_demotes_route(self):
        def raw(provider, messages, tools=None):
            if provider.name == "bad-route":
                return 400, None, None
            return 200, {"role": "assistant", "content": "ok"}, None

        cfg = _cfg_with([
            ProviderCfg("bad-route", "https://example.invalid", "",
                        ["m"], keyless=True, cooldown_seconds=60),
            ProviderCfg("good-route", "https://example.invalid", "",
                        ["m"], keyless=True, cooldown_seconds=60),
        ])
        router = Router(cfg, clock=lambda: 1000.0)
        router.raw_transport = raw
        out = router.complete([{"role": "user", "content": "hi"}],
                              category="task")
        self.assertEqual(out["provider"], "good-route")
        self.assertIn("bad-route", router.cooldowns)
        self.assertGreater(router.cooldowns["bad-route"], 1000.0)
        self.assertIn(("bad-route", "http-400"),
                      [(e.provider, e.outcome)
                       for e in router.audit])

    def test_402_on_daily_quota_route_rests_until_midnight(self):
        # 2026-12-07 10:00 UTC: the next reset is 14 hours
        # away, not 45 seconds.
        import datetime as _dt
        now = _dt.datetime(2026, 12, 7, 10, 0,
                           tzinfo=_dt.timezone.utc).timestamp()

        def raw(provider, messages, tools=None):
            return 402, None, None

        cfg = _cfg_with([
            ProviderCfg("keyless-pollinations",
                        "https://text.pollinations.ai/openai", "",
                        ["openai"], keyless=True,
                        cooldown_seconds=45, quota_resets_daily=True),
            ProviderCfg("ai-horde", "https://stablehorde.net/api/v2",
                        "", ["any"], keyless=True,
                        cooldown_seconds=300, kind="horde"),
        ])
        router = Router(cfg, clock=lambda: now)
        router.raw_transport = raw
        router.horde_transport = lambda p, m: (0, "", None)
        router.complete([{"role": "user", "content": "hi"}],
                        category="task")
        midnight = _dt.datetime(2026, 12, 8, 0, 0,
                                tzinfo=_dt.timezone.utc).timestamp()
        self.assertEqual(router.cooldowns["keyless-pollinations"],
                         midnight)

    def test_402_with_retry_after_still_uses_it(self):
        def raw(provider, messages, tools=None):
            return 402, None, 30

        cfg = _cfg_with([ProviderCfg(
            "keyless-pollinations",
            "https://text.pollinations.ai/openai", "", ["openai"],
            keyless=True, cooldown_seconds=45,
            quota_resets_daily=True)])
        router = Router(cfg, clock=lambda: 1000.0)
        router.raw_transport = raw
        # The wait-out-recovery sleeper is a no-op here:
        # the frozen clock never advances, so the re-walk
        # returns the same retry_at and the call returns
        # queued instead of sleeping for real.
        router.sleeper = lambda s: None
        out = router.complete([{"role": "user", "content": "hi"}],
                              category="task")
        self.assertTrue(out.get("queued"))
        self.assertEqual(out.get("retry_at"), 1030.0)
        self.assertEqual(router.cooldowns["keyless-pollinations"],
                         1030.0)

    def test_live_config_marks_dead_members_fixed(self):
        cfg = Config.from_env()
        by_name = {p.name: p for p in cfg.providers}
        self.assertFalse(by_name["keyless-chat"].native_tools)
        self.assertTrue(
            by_name["keyless-pollinations"].quota_resets_daily)


if __name__ == "__main__":
    unittest.main()
