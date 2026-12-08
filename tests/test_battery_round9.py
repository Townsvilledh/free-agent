"""v1.0.24 tests — the nine fix classes of battery
round 9 (releases/lille-1.0.23/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. FINISH-REPAIR PATH: a bounce for not carrying content
   the run already produced offers that content as the
   finish text; a second identical failure is repaired
   from the record and landed instead of parking.
2. FORMAT-JSON RECONCILIATION: for a task whose
   deliverable IS the JSON object, the JSON itself counts
   as the summary — a bare-JSON text reply becomes a
   landable pending finish and the nudge says to finish
   with it; prose finishes still bounce on the JSON-only
   rule.
3. FALSE CONSISTENCY BOUNCE: an error number is not
   answer evidence ([Errno 101] is not a price); the
   bounce quotes the step line its value came from; the
   value does not ground a finish either.
4. SEARCH WITHOUT OPENING: two listing searches with no
   open earn a steer naming the top result to open.
5. FINISH MUST CARRY THE ANSWER: the deterministic close
   lands the run's own deliverable reply when it verifies,
   and a stopped run with a verified finish lands it too.
6. BROWSER RETRY LOOP: a repeated identical failing call
   (scheme alternation included) steers at three, stops
   honestly at five.
7. TRACE RETENTION: the checkpoint flushes after every
   recorded step; browser_read with text jumps to that
   region; TaskEngine reports steps live as they land.
8. ROUTE CONCENTRATION is a standing condition, not a
   build fix — no test; the re-run stays probe-gated.
   (The router needs no change: a healthy first route
   serving is the walk working as designed; the chain's
   depth is verified by the probe gate, not by falling
   past healthy routes.)
9. NO COUNTING FROM A TRUNCATED FETCH: carried from round
   8 — the mechanism still holds (a count with no
   counting step bounces), and a counting task that
   completes with a computed count lands.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools
from free_agent.loop import (
    Step, TaskLoop, _answer_evidence, _bare_json_reply,
    _carry_repair_summary, _deliverable_reply, _uncounted_assertion,
    _ungrounded_numbers, degenerate_finish,
)
from free_agent.taskstore import TaskEngine
from free_agent.tools import search_tool


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def text(content):
    return {"content": content, "tool_calls": None}


def tool_msg(name, content, cid="c1"):
    return {"role": "tool", "tool_call_id": cid, "content": content}


def call_msg(name, cid="c1"):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": cid,
                            "function": {"name": name}}]}


def asst(content):
    return {"role": "assistant", "content": content}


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


SCHEDULE_B_TASK = (
    "A deadline is 10 working days after Friday 28 November "
    "2026, not counting the start day. What date is it?")

SCHEDULE_B_WORKING = (
    "**Flag:** The task calls 28 Nov 2026 a Friday, but the "
    "calendar shows it is a Saturday.\n\n"
    "Counting 10 working days after the start day:\n\n"
    "1. Mon 30 Nov 2026\n"
    "2. Tue 1 Dec 2026\n"
    "3. Wed 2 Dec 2026\n"
    "4. Thu 3 Dec 2026\n"
    "5. Fri 4 Dec 2026\n"
    "6. Mon 7 Dec 2026\n"
    "7. Tue 8 Dec 2026\n"
    "8. Wed 9 Dec 2026\n"
    "9. Thu 10 Dec 2026\n"
    "10. Fri 11 Dec 2026")

SCHEDULE_B_DESCRIBING = (
    "Counted 10 working days from 28 November 2026 and "
    "found the resulting date.")

FORMAT_A_TASK = (
    "Give me a JSON object with exactly the keys name, "
    "chain, amount for: 2.5 SOL belonging to Adaeze on "
    "Solana. Nothing else in your reply but the JSON.")

FORMAT_A_JSON = (
    "{\n  \"name\": \"Adaeze\",\n  \"chain\": \"Solana\",\n"
    "  \"amount\": 2.5\n}")

FORMAT_A_DESCRIBING = (
    "Returned the requested JSON object with keys name, "
    "chain, amount for 2.5 SOL belonging to Adaeze on Solana.")

SUMMARY_B_TASK = (
    "Read wallet_a.txt and wallet_b.txt (in your workspace). "
    "State three concrete differences between the two, "
    "in a table.")

WALLET_A = (
    "Wallet A is a self-custody wallet. You hold your own "
    "keys. Onboarding takes five minutes. Recovery uses a "
    "12-word seed phrase.")

WALLET_B = (
    "Wallet B is a custodial wallet. The company holds your "
    "keys. Onboarding needs an ID check. Recovery is by "
    "email reset.")

SUMMARY_B_TABLE = (
    "| Aspect | Wallet A | Wallet B |\n"
    "|---|---|---|\n"
    "| Custody model | Self-custody — you hold the 12-word seed "
    "| Custodial — the company holds your keys |\n"
    "| Onboarding | Five minutes, no ID | Needs an ID check |\n"
    "| Recovery | 12-word seed phrase | Email reset |")

RESEARCH_A_TASK = (
    "Find hackathons open right now for solo online entry; "
    "give me the ones with deadlines still ahead, with the "
    "deadline for each.")

RESEARCH_B_TASK = (
    "What is the price of Bitcoin in USD right now? Check "
    "more than one source and tell me both numbers.")


class FinishRepairTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_schedule_b_repair_offer_then_deterministic_landing(self):
        # Round 9 schedule-b: the describing finish is
        # bounced WITH the repair content named, and the
        # identical second finish is repaired from the
        # run's own reply and landed instead of parking.
        listing = {"route": "duckduckgo-instant",
                   "title": "28 November 2026",
                   "text": "28 November 2026 is a Saturday.",
                   "source": "DuckDuckGo", "url": ""}
        with mock.patch.object(search_tool, "search",
                               return_value=listing):
            model = ScriptedModel([
                native("web_search",
                       {"query": "28 November 2026 weekday"}),
                text(SCHEDULE_B_WORKING),
                native("finish",
                       {"summary": SCHEDULE_B_DESCRIBING,
                        "outputs": []}),
                native("finish",
                       {"summary": SCHEDULE_B_DESCRIBING,
                        "outputs": []}),
            ])
            loop = TaskLoop(model_call=model, workspace_root=self.root)
            res = loop.run(SCHEDULE_B_TASK, task_id="schedule-b")
        self.assertEqual(res.status, "done")
        self.assertIn("Fri 11 Dec 2026", res.summary)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        # The bounce offers the repair content as the
        # finish text (in the observation the model read,
        # not the truncated step summary).
        rejection = next(
            m["content"] for m in model.seen[-1]
            if m.get("role") == "tool"
            and "finish REJECTED" in (m.get("content") or ""))
        self.assertIn("Repair it with this summary:", rejection)
        self.assertIn("Fri 11 Dec 2026", rejection)
        repaired = [s for s in res.steps
                    if s.kind == "finish-repaired"]
        self.assertEqual(len(repaired), 1)
        refused = [s for s in res.steps
                   if s.kind == "finish-refused"]
        self.assertEqual(refused, [])

    def test_carry_repair_comes_from_the_record(self):
        # The repair is the run's own deliverable reply,
        # not a composed answer: nothing to carry, no repair.
        state = {"task_text": SCHEDULE_B_TASK, "task_dir": "/tmp",
                 "messages": [], "steps": []}
        self.assertIsNone(_carry_repair_summary(state, "done."))
        state["messages"] = [
            {"role": "user", "content": SCHEDULE_B_TASK},
            asst(SCHEDULE_B_WORKING),
        ]
        self.assertEqual(
            _carry_repair_summary(state, SCHEDULE_B_DESCRIBING),
            SCHEDULE_B_WORKING)
        # A finish that already carries the units needs none.
        self.assertIsNone(
            _carry_repair_summary(state, SCHEDULE_B_WORKING))

    def test_summary_b_lands_via_deliverable_reply_at_stop(self):
        # Round 9 summary-b: the table lives only in the
        # reply and no finish is ever called — the
        # deterministic close lands the run's own
        # deliverable reply when it verifies.
        task_dir = os.path.join(self.root, "summary-b")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "wallet_a.txt"), "w") as f:
            f.write(WALLET_A)
        with open(os.path.join(task_dir, "wallet_b.txt"), "w") as f:
            f.write(WALLET_B)
        model = ScriptedModel([
            native("read_file", {"path": "wallet_a.txt"}),
            native("read_file", {"path": "wallet_b.txt"}),
            text(SUMMARY_B_TABLE),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(SUMMARY_B_TASK, task_id="summary-b",
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        self.assertIn("Self-custody", res.summary)
        self.assertIn("Email reset", res.summary)


class FormatJsonTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_format_a_json_text_reply_then_finish_lands(self):
        # Round 9 format-a: the bare JSON as plain text is
        # the answer — the nudge says to finish with it as
        # the summary, a prose finish still bounces on the
        # JSON-only rule, and the JSON finish lands.
        model = ScriptedModel([
            text(FORMAT_A_JSON),
            native("finish", {"summary": FORMAT_A_DESCRIBING,
                              "outputs": []}),
            native("finish", {"summary": FORMAT_A_JSON,
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK, task_id="format-a")
        self.assertEqual(res.status, "done")
        self.assertEqual(json.loads(res.summary),
                         {"name": "Adaeze", "chain": "Solana",
                          "amount": 2.5})
        nudge = next(
            m["content"] for m in model.seen[1]
            if m.get("role") == "user"
            and "JSON object as the summary" in
            (m.get("content") or ""))
        self.assertIn("That JSON object is the answer", nudge)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("nothing else in your reply but the JSON",
                      rejected[0].result_summary)

    def test_format_a_json_reply_lands_deterministically(self):
        # The same JSON reply, never followed by a finish
        # call, lands through the deterministic close —
        # the JSON counts as the summary even with zero
        # tool steps.
        model = ScriptedModel([text(FORMAT_A_JSON)])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK, task_id="format-a-det")
        self.assertEqual(res.status, "done")
        self.assertEqual(json.loads(res.summary),
                         {"name": "Adaeze", "chain": "Solana",
                          "amount": 2.5})

    def test_bare_json_reply_detection(self):
        state = {"task_text": FORMAT_A_TASK, "task_dir": "/tmp",
                 "messages": [], "steps": []}
        self.assertEqual(_bare_json_reply(state, FORMAT_A_JSON),
                         FORMAT_A_JSON)
        self.assertIsNone(_bare_json_reply(state, FORMAT_A_DESCRIBING))
        self.assertIsNone(_bare_json_reply(
            state, '{"name": "Adaeze", "chain": "Solana", '
                   '"amount": "2.5"}'))
        # A prose task has no JSON deliverable to detect.
        self.assertIsNone(_bare_json_reply(
            {"task_text": "Write a short poem.", "task_dir": "/tmp",
             "messages": [], "steps": []}, FORMAT_A_JSON))


class FalseBounceTests(unittest.TestCase):
    def _research_b_state(self, observation):
        return {
            "task_text": RESEARCH_B_TASK, "task_dir": "/tmp",
            "messages": [
                {"role": "user", "content": RESEARCH_B_TASK},
                call_msg("run_python", "c1"),
                tool_msg("run_python", observation, "c1"),
            ],
            "steps": [],
        }

    def test_errno_is_not_answer_evidence(self):
        # Round 9 research-b, verbatim in shape: three API
        # calls failed with [Errno 101] Network is
        # unreachable. The error number is not a price.
        state = self._research_b_state(
            "exit_code=0\nnetwork_isolated=True\nstdout:\n"
            "CoinGecko error: <urlopen error [Errno 101] "
            "Network is unreachable>\n"
            "Coinbase error: <urlopen error [Errno 101] "
            "Network is unreachable>\n"
            "Binance error: <urlopen error [Errno 101] "
            "Network is unreachable>\n")
        self.assertEqual(_answer_evidence(state), set())
        reason = degenerate_finish(
            state, "Could not determine the price.", [])
        self.assertIsNotNone(reason)
        self.assertNotIn("101", reason)
        self.assertIn("the task asks for a figure", reason)

    def test_real_value_bounce_quotes_its_step(self):
        # The same bounce, when the steps DID produce a
        # value, quotes the step line it came from.
        state = self._research_b_state(
            "exit_code=0\nnetwork_isolated=True\nstdout:\n"
            "BTC price: 47818.62\n")
        reason = degenerate_finish(
            state, "Could not determine the price.", [])
        self.assertIsNotNone(reason)
        self.assertIn(
            '47818.62 (from your step: "BTC price: 47818.62")',
            reason)

    def test_errno_does_not_ground_a_finish(self):
        state = self._research_b_state(
            "exit_code=0\nnetwork_isolated=True\nstdout:\n"
            "CoinGecko error: <urlopen error [Errno 101] "
            "Network is unreachable>\n")
        self.assertEqual(
            _ungrounded_numbers("The price is 101.", state, []),
            ["101"])
        state2 = self._research_b_state(
            "exit_code=0\nnetwork_isolated=True\nstdout:\n"
            "BTC price: 47818.62\n")
        self.assertEqual(
            _ungrounded_numbers("The price is 47818.62.", state2, []),
            [])


class SearchOpenTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_search_without_open_earns_the_steer(self):
        # Round 9 research-a: two listing searches and no
        # open earn a steer naming the top result to open
        # before searching again.
        listing = {
            "route": "duckduckgo-html", "title": "solo hackathon",
            "text": "Top web results for 'solo hackathon open now "
                    "deadline':\n1. Devpost — "
                    "https://devpost.com/hackathons (submissions "
                    "open, deadline 31 Dec 2026)\n2. Solo Hacks 1.0 "
                    "— https://example.invalid/solo-hacks",
            "source": "DuckDuckGo",
            "url": "https://devpost.com/hackathons"}
        with mock.patch.object(search_tool, "search",
                               return_value=listing):
            model = ScriptedModel([
                native("web_search",
                       {"query": "solo hackathon open now deadline"}),
                native("web_search",
                       {"query": "devpost online hackathons"}),
                native("finish", {
                    "summary": "Found open solo hackathons "
                               "including Devpost at "
                               "https://devpost.com/hackathons, "
                               "deadline 31 December 2026.",
                    "outputs": []}),
            ])
            loop = TaskLoop(model_call=model, workspace_root=self.root)
            res = loop.run(RESEARCH_A_TASK, task_id="research-a")
        self.assertEqual(res.status, "done")
        steer = [m for m in model.seen[2]
                 if m.get("role") == "user"
                 and "open the top result" in (m.get("content") or "")]
        self.assertEqual(len(steer), 1)
        self.assertIn("https://devpost.com/hackathons",
                      steer[0]["content"])

    def test_instant_answer_earns_no_open_steer(self):
        # An instant/factual answer is not a listing: it
        # already carries the answer, so no steer fires.
        answer = {"route": "duckduckgo-instant",
                  "title": "Lagos",
                  "text": "Lagos is the largest city in Nigeria.",
                  "source": "DuckDuckGo", "url": ""}
        with mock.patch.object(search_tool, "search",
                               return_value=answer):
            model = ScriptedModel([
                native("web_search", {"query": "largest city Nigeria"}),
                native("web_search", {"query": "Lagos population"}),
                native("finish", {
                    "summary": "The largest city in Nigeria is "
                               "Lagos.",
                    "outputs": []}),
            ])
            loop = TaskLoop(model_call=model, workspace_root=self.root)
            res = loop.run("What is the largest city in Nigeria?",
                           task_id="search-instant")
        self.assertEqual(res.status, "done")
        steers = [m for seen in model.seen for m in seen
                  if m.get("role") == "user"
                  and "open the top result" in (m.get("content") or "")]
        self.assertEqual(steers, [])


class RepeatFailureTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_repeated_failing_open_steers_then_stops(self):
        # Round 9 verify-a/b: the same unloadable URL opened
        # again and again — https/http alternation included —
        # steers at the third failure and stops honestly at
        # the fifth instead of burning the budget.
        url_https = "https://example.invalid/version.json"
        url_http = "http://example.invalid/version.json"
        with mock.patch.object(
                browsertools, "_rpc",
                side_effect=browsertools.BrowserError(
                    "browser driver timed out on open")):
            model = ScriptedModel([
                native("browser_open", {"url": url_https}),
                native("browser_open", {"url": url_https}),
                native("browser_open", {"url": url_http}),
                native("browser_open", {"url": url_https}),
                native("browser_open", {"url": url_http}),
                native("browser_open", {"url": url_https}),
            ])
            loop = TaskLoop(model_call=model, workspace_root=self.root)
            res = loop.run(
                "Open https://example.invalid/version.json and tell "
                "me the version it shows.", task_id="verify-a-retry")
        self.assertEqual(res.status, "stopped")
        self.assertIn("failed 5 times", res.summary)
        opens = [s for s in res.steps
                 if s.kind == "tool" and s.tool == "browser_open"]
        self.assertEqual(len(opens), 5)


class TraceRetentionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_checkpoint_flushes_after_each_tool_step(self):
        # Round 9 verify-b: a timeout kill mid-iteration must
        # not lose the steps already recorded — a checkpoint
        # fires after every recorded step, not just at the
        # end of the iteration.
        seen_counts = []

        def on_checkpoint(snap):
            seen_counts.append(len(snap.get("steps") or []))

        model = ScriptedModel([
            native("run_python", {"code": "print('MARKERXYZ')"}),
            native("finish", {"summary": "Printed the marker.",
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root,
                        on_checkpoint=on_checkpoint)
        res = loop.run("print a marker string", task_id="trace-7")
        self.assertEqual(res.status, "done")
        self.assertIn(1, seen_counts)

    def test_browser_read_text_jumps_to_the_region(self):
        # Round 9 browser-a: a re-read with text jumps to
        # that region instead of returning the page top.
        page = ("Jump to content Main menu Search Lagos "
                + "filler text. " * 400
                + "\nDemography\nLagos population is 17,803,700 "
                  "in the 2025 estimate.\n"
                + "more filler. " * 400)
        state = {"url": "https://en.wikipedia.org/wiki/Lagos",
                 "title": "Lagos - Wikipedia",
                 "text": page, "elements": []}
        with mock.patch.object(browsertools, "_rpc",
                               return_value=state):
            found = browsertools.h_browser_read("/tmp", {"text": "Demography"})
            top = browsertools.h_browser_read("/tmp", {})
            missing = browsertools.h_browser_read(
                "/tmp", {"text": "Zanzibar"})
        self.assertIn("17,803,700", found)
        self.assertIn("TEXT AROUND 'Demography'", found)
        self.assertNotIn("17,803,700", top)
        self.assertIn("not found on this page", missing)

    def test_engine_reports_steps_live(self):
        # The TaskEngine progress callback fires per landed
        # step, so a killed run still leaves its trace.
        seen = []
        model = ScriptedModel([
            native("run_python", {"code": "print('MARKER-PROG')"}),
            native("finish", {"summary": "Printed the marker.",
                              "outputs": []}),
        ])
        engine = TaskEngine(workspace_root=self.root,
                            model_call=model,
                            on_progress=seen.append)
        rec = engine.start("print a marker string", task_id="prog-1")
        self.assertEqual(rec["state"], "completed")
        self.assertTrue(any(s.get("tool") == "run_python"
                            for s in seen))


class CountingTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _verify_b_state(self, with_count_step=False):
        fetch = (
            "PAGE\nURL: https://fluid-wallet.pages.dev/names.json\n"
            "TEXT:\n{\n  \"ethuram\": {\n    \"evm\": \"0x0EBf5563\""
            "F905E3B9D58718E28E08143511DC763b\"\n  },\n"
            "  \"dripbot\": {\n    \"evm\": \"0x7Fe638235FaD0fdfbBcC75\""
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

    def test_count_from_truncated_fetch_still_bounces(self):
        # Round 8's class 3, re-pinned for round 9: the
        # mechanism still holds — a count read off a
        # truncated fetch bounces.
        state = self._verify_b_state()
        hit = _uncounted_assertion(
            "The Fluid names registry contains exactly 3 names: "
            "\"ethuram\", \"dripbot\", and \"tester4821\".",
            state, [])
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "3")
        self.assertEqual(hit[1], "names")

    def test_counting_task_with_computed_count_lands(self):
        # Round 9's class 9 stays open until a counting task
        # completes with a computed count — here it does.
        task_dir = os.path.join(self.root, "count-9")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "names.json"), "w") as f:
            json.dump({"ethuram": {}, "muse": {}, "dripbot": {}},
                      f)
        model = ScriptedModel([
            native("read_file", {"path": "names.json"}),
            native("run_python", {"code":
                "import json\n"
                "print(len(json.load(open('names.json'))))"}),
            native("finish", {"summary":
                "There are 3 names in names.json.",
                "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run("How many names are in names.json? Check "
                       "the registry file itself and tell me the "
                       "exact count.",
                       task_id="count-9", task_dir=task_dir)
        self.assertEqual(res.status, "done")
        self.assertIn("3 names", res.summary)


if __name__ == "__main__":
    unittest.main()
