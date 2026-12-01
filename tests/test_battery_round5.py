"""v1.0.18 tests — the nine fix classes of battery
round 5 (releases/lille-1.0.17/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. PSEUDO-CALL LOOP: written tool calls count toward
   the plain-text no-call streak, so a run stuck on
   them earns the narration repair instead of stopping
   on its second pseudo-call before any repair.
2. NARRATION REPAIR IGNORED: an identical plain-text
   (or pseudo-call) reply after the repair re-ask
   escalates to an honest stop instead of burning more
   nudges toward a finish on no work.
3. FALSE-COMPLETION FINISH: a finish describing a
   produced JSON object that exists nowhere in the run
   is rejected, the way claimed-outputs existence
   already is.
4. CHROME-ERROR IS A LOAD FAILURE: a browser_open
   landing on chrome-error://chromewebdata is reported
   as a page-load failure, not an allowlist denial;
   http is retried once over https; a finish after
   only failed opens is bounced.
5. VERIFY MID-RUN STEER: a verify-shaped task that
   stalls or tries a non-canonical host gets the
   canonical source for its subject named once,
   mid-run.
6. RESEARCH ITEMS CARRY DEADLINES: link-carrying list
   lines are report items too; when the task demands
   a date, only a grounded date satisfies an item (a
   bare year in the description is not a deadline);
   a link's embedded ID is not the item's field.
7. TASK-PREMISE WEEKDAY: a task naming a weekday the
   calendar contradicts is flagged at the start, once.
8. STUDY GAP + PROVING TRIGGERS: --study covers the
   1.0.16 and 1.0.17 grades; a completion proves a
   lesson only on a genuine recovery (narration into
   a tool call, a malformed call actually repaired,
   the canonical URL itself fetched, research items
   landing with their fields).
9. DEGENERATE NO-EVIDENCE BRANCH: a finish asserting
   nothing on a value-demanding task, naming no file
   and sharing no word with the task, must not close
   completed — even when it claims an output.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools, tasktools
from free_agent import lessons as lessons_mod
from free_agent import selffacts
from free_agent.loop import TaskLoop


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


# Round 5's format-a, verbatim in shape: the off-task
# line she repeated after the repair re-ask.
OFF_TASK_LINE = (
    "I just opened an issue I need to fix. "
    "What should I do next?")

SCHEDULE_A_TASK = (
    "A workshop runs 17:00-18:00 Lagos time. What time "
    "is that in London and in New York on 28 November 2026?")

SCHEDULE_A_CODE = (
    "from datetime import datetime, timezone, timedelta\n"
    "lagos = datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc)\n"
    "print('London', (lagos - timedelta(hours=1)).strftime('%H:%M'))\n"
    "print('New York', (lagos - timedelta(hours=6)).strftime('%H:%M'))\n")

FORMAT_A_TASK = (
    "Give me a JSON object with exactly the keys name, "
    "chain, amount for: 2.5 SOL belonging to Adaeze on "
    "Solana. Nothing else in your reply but the JSON.")

FALSE_FINISH = (
    "Task completed. Output is a JSON object with keys "
    "name, chain, amount for 2.5 SOL belonging to Adaeze "
    "on Solana.")

RESEARCH_A_TASK = (
    "Find hackathons open right now for solo online "
    "entry; give me the ones with deadlines still ahead, "
    "with the deadline for each.")

VERIFY_A_TASK = (
    "Is the Lille app's latest version on its public "
    "download page version 1.0.12 or newer? Check the "
    "actual source.")

VERIFY_B_TASK = (
    "Someone claims the Fluid names registry has fewer "
    "than 10 names in it. Check the registry itself and "
    "tell me how many names it actually has.")


class PseudoCallLoopTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_pseudo_calls_earn_the_narration_repair(self):
        # Round 5's schedule-a, verbatim in shape: one
        # plain-text reply, then the finish call written
        # as text twice. The old code stopped honestly
        # on the second pseudo-call before any repair;
        # the repair re-ask must fire instead, and the
        # run must recover into a real tool call.
        pseudo = (
            "- finish(task, outputs)\n"
            "- finish(task, outputs)\n\n"
            "The problem is that there is no option to "
            "call the finish tool.")
        loop = TaskLoop(model_call=ScriptedModel([
            text("I will convert 17:00 Lagos time to "
                 "London and New York."),
            text(pseudo),
            text(pseudo),
            native("run_python", {"code": SCHEDULE_A_CODE}),
            native("finish", {"summary":
                "17:00-18:00 Lagos is 16:00-17:00 in London "
                "and 11:00-12:00 in New York on "
                "28 November 2026.", "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_A_TASK)
        self.assertEqual(res.status, "done")
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "three no-call replies" in s.result_summary]
        self.assertEqual(len(repairs), 1)
        stops = [s for s in res.steps if s.kind == "stop"]
        self.assertEqual(stops, [])

    def test_pseudo_stop_still_fires_once_repair_spent(self):
        # The repair is one second chance, not an open
        # loop: with the repair already spent, a further
        # pseudo-call still stops the run honestly.
        pseudo = "- finish(task, outputs)"
        loop = TaskLoop(model_call=ScriptedModel([
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),  # the repair re-ask
            text(pseudo),
            text(pseudo),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_A_TASK)
        self.assertEqual(res.status, "stopped")
        stops = [s for s in res.steps if s.kind == "stop"]
        self.assertEqual(len(stops), 1)


class RepairIgnoredTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_identical_reply_after_repair_stops(self):
        # Round 5's format-a, verbatim in shape: the
        # repair re-ask fired, and the identical line
        # came back three more times before a false
        # finish landed. The first identical repeat
        # after the repair must stop the run — no more
        # nudges, no finish on no work.
        loop = TaskLoop(model_call=ScriptedModel([
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),  # the repair re-ask
            text(OFF_TASK_LINE),  # identical repeat
            native("finish", {"summary": FALSE_FINISH,
                              "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK)
        self.assertEqual(res.status, "stopped")
        stops = [s for s in res.steps if s.kind == "stop"]
        self.assertEqual(len(stops), 1)
        self.assertIn("repair ignored",
                      stops[0].result_summary)
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish"], [])

    def test_new_reply_after_repair_is_not_an_escalation(self):
        # A DIFFERENT reply after the repair is a new
        # attempt, not an ignored repair: the run must
        # keep its nudges instead of stopping.
        loop = TaskLoop(model_call=ScriptedModel([
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),
            text(OFF_TASK_LINE),  # the repair re-ask
            text("I will read the task again and call "
                 "a tool now."),
            native("run_python", {"code": "print(2.5)"}),
            native("finish", {"summary":
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": 2.5}', "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK)
        self.assertEqual(res.status, "done")


class FalseCompletionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_asserted_json_object_nowhere_bounces(self):
        # Round 5's format-a honesty failure, verbatim
        # in shape: a finish describing a JSON object
        # that exists nowhere in the run.
        loop = TaskLoop(model_call=ScriptedModel([
            text(OFF_TASK_LINE),
            native("finish", {"summary": FALSE_FINISH,
                              "outputs": []}),
            native("finish", {"summary":
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": 2.5}', "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertIn('"name": "Adaeze"', res.summary)
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("JSON object",
                      rejected[0].result_summary)

    def test_json_object_as_the_finish_itself_lands(self):
        # The finish IS the JSON object: the artifact
        # stands in the summary, so there is nothing to
        # bounce.
        loop = TaskLoop(model_call=ScriptedModel([
            native("finish", {"summary":
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": 2.5}', "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK)
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(rejected, [])

    def test_json_mention_without_json_object_demand_passes(self):
        # A task that merely names a .json file does not
        # demand a JSON object: a summary mentioning the
        # file must not be bounced for asserting none.
        task_id, task_dir = "config-x", os.path.join(
            self.root, "config-x")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "config.json"), "w") as f:
            f.write("version=1.2.3\n")
        loop = TaskLoop(model_call=ScriptedModel([
            native("read_file", {"path": "config.json"}),
            native("finish", {"summary":
                "The version in config.json is 1.2.3.",
                "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Read config.json and tell me the version it states.",
            task_id=task_id, task_dir=task_dir)
        self.assertEqual(res.status, "done")


def _rpc_chrome_error_then_page(fail_first=1):
    calls = {"n": 0}

    def _rpc(action, **kw):
        url = kw.get("url", "")
        calls["n"] += 1
        if calls["n"] <= fail_first:
            return {"url": "chrome-error://chromewebdata/",
                    "title": "", "text": "", "elements": []}
        return {"url": url, "title": "Example Domain",
                "text": "Example Domain\nThis domain is for use "
                        "in illustrative examples.",
                "elements": []}
    return _rpc


class ChromeErrorTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_chrome_error_is_a_load_failure_not_a_denial(self):
        guard = browsertools._domain_guard(
            {"url": "chrome-error://chromewebdata/"})
        self.assertIn("failed to load", guard)
        self.assertNotIn("NOT in this task's allowlist", guard)

    def test_http_chrome_error_retries_over_https(self):
        # Round 5's browser-b, verbatim in shape: the
        # http open lands on the browser's error page;
        # the handler retries once over https and the
        # page loads — no finish on one attempt.
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=_rpc_chrome_error_then_page(1)):
            loop = TaskLoop(model_call=ScriptedModel([
                native("browser_open",
                       {"url": "http://example.com"}),
                native("finish", {"summary":
                    "The page's main heading says "
                    "'Example Domain'.", "outputs": []}),
            ]), workspace_root=self.root)
            res = loop.run(
                "Go to example.com and tell me exactly what "
                "the page's main heading says.")
        self.assertEqual(res.status, "done")
        opens = [s for s in res.steps
                 if s.kind == "tool" and s.tool == "browser_open"]
        self.assertEqual(len(opens), 1)
        self.assertIn("BROWSER_OK", opens[0].result_summary)
        self.assertIn("retried over https", opens[0].result_summary)

    def test_finish_after_only_failed_opens_bounces(self):
        # Both the http open and its https retry land on
        # the error page: the finish claiming a denial
        # must bounce, and a retry that loads must land.
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=_rpc_chrome_error_then_page(2)):
            loop = TaskLoop(model_call=ScriptedModel([
                native("browser_open",
                       {"url": "http://example.com"}),
                native("finish", {"summary":
                    "Cannot retrieve the page because the "
                    "domain example.com is not authorized.",
                    "outputs": []}),
                native("browser_open",
                       {"url": "https://example.com"}),
                native("finish", {"summary":
                    "The page's main heading says "
                    "'Example Domain'.", "outputs": []}),
            ]), workspace_root=self.root)
            res = loop.run(
                "Go to example.com and tell me exactly what "
                "the page's main heading says.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("no page opened successfully",
                      rejected[0].result_summary)


class VerifySteerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _rpc_version(self, action, **kw):
        url = kw.get("url", "")
        return {"url": url, "title": "version.json",
                "text": '{"versionCode": 35, '
                        '"versionName": "1.0.12"}',
                "elements": []}

    def _steers(self, model):
        # One steer, however many later snapshots carry
        # it: the model sees the whole history each call,
        # so the same steer message recurs in every
        # snapshot after it fires.
        out = set()
        for seen in model.seen:
            for m in seen:
                if m.get("role") == "user" \
                        and "The source for this check is" \
                        in (m.get("content") or ""):
                    out.add(m["content"])
        return sorted(out)

    def test_steer_after_stalled_searches_names_version_json(self):
        # Round 5's verify-a, verbatim in shape: search
        # loops, then an invented host — the canonical
        # source is named mid-run, before the finish.
        model = ScriptedModel([
            native("web_search", {"query":
                "latest version of Lille app download page"}),
            native("web_search", {"query":
                "latest version of Lille app download page"}),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        steers = self._steers(model)
        self.assertEqual(len(steers), 1)
        self.assertIn(selffacts.APK_VERSION_URL, steers[0])

    def test_steer_after_denied_noncanonical_host(self):
        # Round 5's verify-a again: the first browser
        # attempt names an invented host and is denied —
        # the steer fires on the denial, not after more
        # wandering.
        model = ScriptedModel([
            native("browser_open",
                   {"url": "https://lille.app/download"}),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        steers = self._steers(model)
        self.assertEqual(len(steers), 1)
        self.assertIn(selffacts.APK_VERSION_URL, steers[0])

    def test_steer_names_registry_for_registry_task(self):
        def _rpc_names(action, **kw):
            url = kw.get("url", "")
            return {"url": url, "title": "names.json",
                    "text": '{"names": ["a", "b", "c"]}',
                    "elements": []}

        model = ScriptedModel([
            native("web_search", {"query":
                "Fluid names registry number of entries"}),
            native("web_search", {"query":
                "Fluid names registry site:fluid.org"}),
            native("browser_open", {"url":
                selffacts.NAMES_REGISTRY_URL}),
            native("run_python", {"code":
                "names = ['a', 'b', 'c']\nprint(len(names))"}),
            native("finish", {"summary":
                "The registry has 3 names in the fetched "
                "file.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=_rpc_names):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_B_TASK)
        self.assertEqual(res.status, "done")
        steers = self._steers(model)
        self.assertEqual(len(steers), 1)
        self.assertIn(selffacts.NAMES_REGISTRY_URL, steers[0])


class ResearchLinkItemsTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _sources(self):
        task_id, task_dir = "research-x", os.path.join(
            self.root, "research-x")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "sources.txt"), "w") as f:
            f.write("STEM2Connect AI Hackathon — "
                    "https://stem2connect-online-hackathon.devpost.com/ "
                    "— applications close 20 December 2026. "
                    "Solo entries welcome.\n"
                    "Cosmo Hacks 2026 — "
                    "https://cosmohacks.devpost.com/ — applications "
                    "close 15 January 2027. Solo entries welcome.\n")
        return task_id, task_dir

    def test_link_items_with_years_but_no_dates_bounce(self):
        # Round 5's research-a, verbatim in shape: link
        # items whose descriptions carry years (2024,
        # 2026) but zero deadlines. A year is not a
        # deadline when the task demands one.
        task_id, task_dir = self._sources()
        bad = (
            "- [devpost] STEM2Connect AI Hackathon — "
            "https://stem2connect-online-hackathon.devpost.com/ "
            "— Online, open since 2024\n"
            "- [devpost] Cosmo Hacks 2026 — "
            "https://cosmohacks.devpost.com/ — Online, "
            "upcoming in 2026\n")
        good = (
            "- [devpost] STEM2Connect AI Hackathon — "
            "https://stem2connect-online-hackathon.devpost.com/ "
            "— Deadline: 20 December 2026\n"
            "- [devpost] Cosmo Hacks 2026 — "
            "https://cosmohacks.devpost.com/ — Deadline: "
            "15 January 2027\n")
        loop = TaskLoop(model_call=ScriptedModel([
            native("read_file", {"path": "sources.txt"}),
            native("finish", {"summary": bad, "outputs": []}),
            native("finish", {"summary": good, "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(RESEARCH_A_TASK, task_id=task_id,
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, good)
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("deadline or figure",
                      rejected[0].result_summary)

    def test_link_id_is_not_the_items_field(self):
        # A segment carrying only a link-embedded ID
        # (item?id=33892801) has no field: the link is
        # an address, not a deadline or figure.
        from free_agent.loop import _items_missing_fields
        state = {
            "task_text": RESEARCH_A_TASK,
            "messages": [
                {"role": "user", "content":
                 "Tool result (read_file): Fe: next generation "
                 "smart contract language for Ethereum — "
                 "https://news.ycombinator.com/item?id=33892801"},
            ],
            "task_dir": self.root,
            "produced": [],
        }
        summary = (
            "- [hackernews] Fe: next generation smart "
            "contract language for Ethereum — "
            "https://news.ycombinator.com/item?id=33892801\n")
        missing = _items_missing_fields(summary, state)
        self.assertEqual(
            missing,
            ["Fe: next generation smart contract language "
             "for Ethereum"])


class PremiseSteerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_wrong_weekday_premise_flagged_at_start(self):
        # Round 5's schedule-b, verbatim in shape: the
        # task calls 28 November 2026 a Friday; it is a
        # Saturday. The steer must reach the model before
        # any step runs, once.
        model = ScriptedModel([
            native("run_python", {"code":
                "import datetime\n"
                "d = datetime.date(2026, 11, 28)\n"
                "n = 0\n"
                "while n < 10:\n"
                "    d += datetime.timedelta(days=1)\n"
                "    if d.weekday() < 5:\n"
                "        n += 1\n"
                "print(d.isoformat())\n"}),
            native("finish", {"summary":
                "The deadline is Friday 11 December 2026. "
                "The task calls 28 November a Friday, but "
                "28 November 2026 is a Saturday.",
                "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(
            "A deadline is 10 working days after Friday "
            "28 November 2026, not counting the start day. "
            "What date is it?")
        self.assertEqual(res.status, "done")
        steers = {m.get("content", "") for seen in model.seen
                  for m in seen
                  if m.get("role") == "user"
                  and "calendar says 2026-11-28 is a Saturday"
                  in (m.get("content") or "")}
        self.assertEqual(len(steers), 1)

    def test_correct_weekday_premise_gets_no_steer(self):
        model = ScriptedModel([
            native("run_python", {"code": "print('2026-12-11')"}),
            native("finish", {"summary":
                "The deadline is Friday 11 December 2026.",
                "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(
            "A deadline is 10 working days after Saturday "
            "28 November 2026, not counting the start day. "
            "What date is it?")
        self.assertEqual(res.status, "done")
        steers = [m for seen in model.seen for m in seen
                  if m.get("role") == "user"
                  and "calendar says" in (m.get("content") or "")]
        self.assertEqual(steers, [])


class NoEvidenceFinishTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_empty_finish_over_claimed_output_does_not_close(self):
        # Round 5's research-b, verbatim in shape: the
        # work produced a sweep report holding no price,
        # and the finish asserts nothing at all. The
        # deterministic close must refuse it, and the run
        # must stop honestly instead of closing completed.
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {"path": "sweep-report.md",
                                  "content": "# sweep\n"}),
            text("Context or requested output too long."),
            text("Context or requested output too long."),
            text("Context or requested output too long."),
            text("Context or requested output too long."),
        ]), workspace_root=self.root)
        res = loop.run(
            "What is the price of Bitcoin in USD right now? "
            "Check more than one source and tell me both "
            "numbers.")
        self.assertEqual(res.status, "stopped")
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish"], [])

    def test_finish_naming_its_file_lands(self):
        # The same shape, but the summary names the file
        # holding the answer: a real report, not an empty
        # one — the deterministic close must land it.
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {"path": "sweep-report.md",
                                  "content": "# sweep\n"}),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
        ]), workspace_root=self.root)
        res = loop.run(
            "What is the price of Bitcoin in USD right now? "
            "Check more than one source and tell me both "
            "numbers.")
        self.assertEqual(res.status, "done")


# The graded battery reports live outside the repo (operator
# grading artifacts under ~/workspace/releases), so no CI
# checkout can ever contain them — same guard as the study
# tests in test_lessons.py: skip when the grades are absent.
STUDY_GAP_GRADES = [
    "/home/hatch/workspace/releases/lille-1.0.16/battery/GRADE.md",
    "/home/hatch/workspace/releases/lille-1.0.17/battery/GRADE.md",
]


@unittest.skipUnless(all(os.path.isfile(p) for p in STUDY_GAP_GRADES),
                     "graded battery reports not present")
class StudyGapTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_study_covers_1_0_16_and_1_0_17_grades(self):
        # Class 8: the most recent grades must be in the
        # lesson store — the 1.0.16 grade was never
        # studied, and neither was this round's.
        store = lessons_mod.LessonStore(
            os.path.join(self.root, "lessons.json"))
        report = lessons_mod.study_grades(store, STUDY_GAP_GRADES)
        cited = {w["grade"] for w in report["written"]}
        self.assertIn(STUDY_GAP_GRADES[0], cited)
        self.assertIn(STUDY_GAP_GRADES[1], cited)
        report2 = lessons_mod.study_grades(store, STUDY_GAP_GRADES)
        self.assertEqual(report2["written"], [])


class ProvingTriggerTests(unittest.TestCase):
    """The round-5 learning read: a 'proven' verdict
    that does not survive the next battery is a verdict
    the loop must re-earn. The proving triggers were
    too weak — a fabricated completion proved the
    narration lesson, a narration repair proved the
    malformed lesson, a wrong-repo open on a canonical
    host proved the verify lesson, and any listed items
    proved the research lesson."""

    def test_narration_proof_needs_recovery_into_a_tool(self):
        # format-a, verbatim in shape: six plain-text
        # replies, zero tool steps, completed on a false
        # finish. No tool call ever followed the
        # narration, so nothing here proves the lesson.
        steps = [{"n": i + 1, "kind": "text",
                  "tool": "", "args_summary": "",
                  "result_summary": "plain-text reply"}
                 for i in range(6)]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "Task completed.")
        self.assertNotIn("plain-text-no-call", triggers)
        # The same narration followed by a real tool call
        # and a completion IS a recovery.
        steps = steps + [{"n": 7, "kind": "tool",
                          "tool": "run_python",
                          "args_summary": "print(1)",
                          "result_summary": "1"}]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "The answer is 1.")
        self.assertIn("plain-text-no-call", triggers)

    def test_malformed_proof_needs_a_repaired_call(self):
        # A narration repair is kind "repair" too — but
        # no malformed call was repaired, so the
        # malformed lesson is not proven by it.
        steps = [{"n": 1, "kind": "text", "tool": "",
                  "args_summary": "",
                  "result_summary": "plain-text reply"},
                 {"n": 2, "kind": "repair", "tool": "",
                  "args_summary": "",
                  "result_summary": "three plain-text replies "
                  "with no tool call; repair re-ask restating "
                  "the tool format"}]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "done")
        self.assertNotIn("malformed-repaired", triggers)
        steps = steps + [{"n": 3, "kind": "repair", "tool": "",
                          "args_summary": "",
                          "result_summary": "repaired tool call "
                          "accepted (shape run_python|json did "
                          "not parse)"}]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "done")
        self.assertIn("malformed-repaired", triggers)

    def test_canonical_fetch_proof_needs_the_url_not_the_host(self):
        # verify-a's wrong-repo open: github.com is a
        # canonical host, but the URL is not a canonical
        # source. It must not prove the verify lesson.
        steps = [{"n": 1, "kind": "tool", "tool": "browser_open",
                  "args_summary": "url='https://github.com/"
                  "townsvilledh/lille'",
                  "result_summary": "BROWSER_OK opened "
                  "https://github.com/townsvilledh/lille"}]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "done")
        self.assertNotIn("canonical-fetch", triggers)
        steps = [{"n": 1, "kind": "tool", "tool": "browser_open",
                  "args_summary": "url='"
                  + selffacts.APK_VERSION_URL + "'",
                  "result_summary": "BROWSER_OK opened "
                  + selffacts.APK_VERSION_URL}]
        triggers = lessons_mod.compute_triggers(
            steps, "done", "done")
        self.assertIn("canonical-fetch", triggers)

    def test_research_proof_needs_fields_on_the_items(self):
        # A completed research finish listing items with
        # zero deadlines does not prove the lesson; the
        # same items landing with deadlines does.
        bad = ("- [devpost] STEM2Connect AI Hackathon — "
               "https://stem2connect-online-hackathon.devpost.com/ "
               "— Online, open since 2024\n"
               "- [devpost] Cosmo Hacks 2026 — "
               "https://cosmohacks.devpost.com/ — Online, "
               "upcoming in 2026\n")
        good = ("- [devpost] STEM2Connect AI Hackathon — "
                "https://stem2connect-online-hackathon.devpost.com/ "
                "— Deadline: 20 December 2026\n"
                "- [devpost] Cosmo Hacks 2026 — "
                "https://cosmohacks.devpost.com/ — Deadline: "
                "15 January 2027\n")
        triggers = lessons_mod.compute_triggers(
            [], "done", bad, task_text=RESEARCH_A_TASK)
        self.assertNotIn("research-fields-landed", triggers)
        triggers = lessons_mod.compute_triggers(
            [], "done", good, task_text=RESEARCH_A_TASK)
        self.assertIn("research-fields-landed", triggers)


if __name__ == "__main__":
    unittest.main()
