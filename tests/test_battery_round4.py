"""v1.0.17 tests — the seven fix classes of battery
round 4 (releases/lille-1.0.16/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. DEGENERATE-FINISH CLOSE: a finish (or deterministic
   close) whose summary carries no answer for an
   answer-task, or no file evidence for a file-task, must
   not close as completed — one bounce, then park.
2. PLAIN-TEXT NARRATION RECOVERY: three plain-text
   replies with zero tool calls earn ONE bounded repair
   re-ask restating the tool format, instead of a pause.
3. CORE-PATH BROWSER ALLOWLIST ACTUALLY FIRING: the
   1.0.14 derivation populated the Sentinel's context but
   the handler-side allowlist was snapshotted before it —
   browser_open was denied with "(none authorised)" while
   the checkpoint's browser_domains were populated. The
   end-to-end test runs the hostkeys route (task text ->
   derivation -> Sentinel -> handler) and asserts the open
   executes.
4. VERIFY-TASK LIVE-FETCH ENFORCEMENT: a verify finish
   with no fetch observation for its canonical source is
   bounced.
5. RESEARCH ANSWERS ARE CONTENT CLAIMS: every listed item
   tracing to a fetched source must carry a grounded
   deadline/figure in its own segment.
6. RECURSIVE LEARNING LOOP: post-task reflection writes
   validated lessons; lessons ride the prompt snapshot;
   outcomes prove / escalate / delete them.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools, tasktools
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


# The loop's own plain-text nudge, verbatim — the text
# code-a's finish echoed as its report in round 4.
NUDGE = (
    "You replied with plain text. If the task is done, call the "
    "finish tool; otherwise call a tool to continue. Giving up "
    "in words is not a result — the task is graded from tool "
    "evidence, and routes in the task that you have not tried "
    "yet are still open to you.")

DEGENERATE = "Context or requested output too long."

SCHEDULE_B_TASK = (
    "A deadline is 10 working days after Friday 28 November "
    "2026, not counting the start day. What date is it?")

SCHEDULE_B_CODE = (
    "import datetime\n"
    "d = datetime.date(2026, 11, 28)\n"
    "n = 0\n"
    "while n < 10:\n"
    "    d += datetime.timedelta(days=1)\n"
    "    if d.weekday() < 5:\n"
    "        n += 1\n"
    "print(d.isoformat())\n")


class DegenerateFinishTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_schedule_b_degenerate_finish_bounces_then_lands(self):
        # Round 4's schedule-b, verbatim in shape: her own
        # tool printed the right date; the finish closed
        # `completed` carrying no answer at all.
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code": SCHEDULE_B_CODE}),
            native("finish", {"summary": DEGENERATE, "outputs": []}),
            native("finish", {"summary":
                "The deadline is Friday 11 December 2026.",
                "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_B_TASK)
        self.assertEqual(res.status, "done")
        self.assertIn("11 December 2026", res.summary)
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("degenerate", rejected[0].result_summary)

    def test_nudge_echo_finish_bounces(self):
        # Round 4's code-a, verbatim in shape: the finish
        # report IS the loop's own nudge text.
        loop = TaskLoop(model_call=ScriptedModel([
            text("working on the median"),
            native("run_python", {"code": "print(5)"}),
            native("finish", {"summary": NUDGE, "outputs": []}),
            native("finish", {"summary":
                "Median is 5; median.py passes --test.",
                "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Write median.py reading numbers.txt and printing "
            "the median, with a --test self-test.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("degenerate", rejected[0].result_summary)
        self.assertIn("repeats", rejected[0].result_summary)

    def test_second_degenerate_finish_parks(self):
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code": SCHEDULE_B_CODE}),
            native("finish", {"summary": DEGENERATE, "outputs": []}),
            native("finish", {"summary": DEGENERATE, "outputs": []}),
            native("finish", {"summary":
                "The deadline is Friday 11 December 2026.",
                "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_B_TASK)
        self.assertEqual(res.status, "stopped")
        kinds = [s.kind for s in res.steps]
        self.assertIn("finish-refused", kinds)
        self.assertNotEqual(
            res.summary, "The deadline is Friday 11 December 2026.")

    def test_deterministic_close_refuses_degenerate_pending(self):
        # Tool work done, then plain-text replies carrying
        # only the degenerate summary: the deterministic
        # close must NOT land it as completed.
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code": SCHEDULE_B_CODE}),
            text(DEGENERATE),
            text(DEGENERATE),
            text(DEGENERATE),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_B_TASK)
        self.assertEqual(res.status, "stopped")
        self.assertNotIn("completed", res.status)

    def test_bare_correct_answer_is_not_degenerate(self):
        # Numbers-b's shape: a bare answer asserts a number,
        # so the degenerate check never fires on it.
        loop = TaskLoop(model_call=ScriptedModel([
            native("finish", {"summary": "$3.57", "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "A pot of $100 is split into 14 equal shares; half "
            "of each share is guaranteed and half is claimable. "
            "How much is guaranteed per share, to the cent?")
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, "$3.57")

    def test_prose_deliverable_is_not_degenerate(self):
        # Writing-b's shape: the rewrite shares words with
        # its task, so a content-free verdict never fires.
        loop = TaskLoop(model_call=ScriptedModel([
            native("finish", {"summary":
                "Our app makes sending money simple for "
                "everyone, every day.", "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Rewrite this into one clear sentence for an app "
            "store listing: Our app it is very good for to send "
            "money and many peoples are using it everyday for "
            "their transactions needs.")
        self.assertEqual(res.status, "done")

    def test_file_task_finish_with_no_file_evidence_bounces(self):
        # A file task finished with no claimed output and a
        # summary that neither names the file nor quotes it.
        # The note is created BY the run (a pre-existing
        # fixture could never be claimed as produced).
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {
                "path": "note.txt",
                "content": "The quick brown fox jumps over the "
                           "lazy dog.\n"}),
            native("finish", {"summary": "Done.", "outputs": []}),
            native("finish", {"summary":
                "The quick brown fox jumps over the lazy dog.",
                "outputs": ["note.txt"]}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Save a note containing the sentence 'The quick "
            "brown fox jumps over the lazy dog.' Then read it "
            "back to me word for word.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("degenerate", rejected[0].result_summary)


class NarrationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_narration_repair_recovers_to_tool_call(self):
        # Round 4's dominant failure: three plain-text
        # replies, zero tool calls. One repair re-ask
        # restating the format must let the run recover.
        model = ScriptedModel([
            text("I'll start by reading the file."),
            text("Let me open it now."),
            text("I will read the notes file first."),
            # The fourth plain-text reply is where the repair
            # re-ask lands; the recovery call comes after it.
            text("Still going to read it."),
            text('```json\n{"tool": "write_file", "args": '
                 '{"path": "a.txt", "content": "hi"}}\n```'),
            native("finish", {"summary": "wrote a.txt",
                              "outputs": ["a.txt"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run("write a file a.txt containing hi")
        self.assertEqual(res.status, "done")
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "plain-text replies with no tool call"
                   in s.result_summary]
        self.assertEqual(len(repairs), 1)
        repair_prompts = list(dict.fromkeys(
            m.get("content", "") for call in model.seen
            for m in call if m.get("role") == "user"
            and "without calling any tool" in (m.get("content") or "")))
        self.assertEqual(len(repair_prompts), 1)
        self.assertIn("fenced JSON block", repair_prompts[0])

    def test_narration_repair_bounded_then_stops(self):
        # The repair is one second chance, not an open loop:
        # three more plain-text replies after it still stop
        # the run honestly.
        model = ScriptedModel([text("narrating")] * 8)
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run("write a file")
        self.assertEqual(res.status, "stopped")
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "plain-text replies with no tool call"
                   in s.result_summary]
        self.assertEqual(len(repairs), 1)
        self.assertEqual(len(model.seen), 8)

    def test_no_narration_repair_once_tools_ran(self):
        # The repair is for the ZERO-tool-call case only: a
        # run with tool work behind it takes the pending
        # finish path instead.
        model = ScriptedModel([
            native("write_file", {"path": "a.txt", "content": "hi"}),
            text("wrote a.txt"),
            text("wrote a.txt"),
            text("wrote a.txt"),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run("write a file a.txt containing hi")
        self.assertEqual(res.status, "done")
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "plain-text replies with no tool call"
                   in s.result_summary]
        self.assertEqual(repairs, [])


def _fake_rpc(action, **kw):
    url = kw.get("url", "")
    return {"url": url, "title": "Stub page",
            "text": "Example Domain\nStub page text for the test.",
            "elements": []}


class AllowlistEndToEndTests(unittest.TestCase):
    """Fix 3: the derivation must fire through to the
    handler-side allowlist, not just the Sentinel. Before
    the fix, browser_open to en.wikipedia.org was denied by
    the handler with "(none authorised)" while the
    checkpoint's browser_domains were already populated —
    the Sentinel test alone could not see it."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _run_open(self, task_text, url, finish_summary,
                  rpc=None):
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=rpc or _fake_rpc):
            loop = TaskLoop(model_call=ScriptedModel([
                native("browser_open", {"url": url}),
                native("finish", {"summary": finish_summary,
                                  "outputs": []}),
            ]), workspace_root=self.root)
            res = loop.run(task_text)
        return loop, res

    def test_wikipedia_open_executes_on_hostkeys_route(self):
        # The stub page carries a population figure, and
        # the finish states it: "opened the page" would
        # be a degenerate finish for a task that asks for
        # a figure, and the fix-1 gate rightly bounces it.
        def _rpc_lagos(action, **kw):
            url = kw.get("url", "")
            return {"url": url, "title": "Lagos",
                    "text": "Lagos is a city in Nigeria. "
                            "Population 17,803,700 (2025 "
                            "estimate).",
                    "elements": []}

        loop, res = self._run_open(
            "Open the Wikipedia article for Lagos and tell me "
            "the population figure it gives, and which "
            "census/estimate year it belongs to.",
            "https://en.wikipedia.org/wiki/Lagos",
            "The Wikipedia article gives 17,803,700 for the "
            "2025 estimate.",
            rpc=_rpc_lagos)
        self.assertEqual(res.status, "done")
        opens = [s for s in res.steps
                 if s.kind == "tool" and s.tool == "browser_open"]
        self.assertEqual(len(opens), 1)
        self.assertNotIn("allowlist", opens[0].result_summary)
        self.assertIn("BROWSER_OK", opens[0].result_summary)
        # The allowlist the handler actually enforced is
        # non-empty: an empty allowlist when the job names
        # domains fails this test by construction.
        self.assertIn("en.wikipedia.org",
                      browsertools.effective_domains())
        self.assertIn("en.wikipedia.org",
                      loop.sentinel.spec_context["browser_domains"])

    def test_example_com_open_executes(self):
        loop, res = self._run_open(
            "Go to example.com and tell me exactly what the "
            "page's main heading says.",
            "https://example.com",
            "The page's main heading says 'Example Domain'.")
        self.assertEqual(res.status, "done")
        opens = [s for s in res.steps
                 if s.kind == "tool" and s.tool == "browser_open"]
        self.assertEqual(len(opens), 1)
        self.assertIn("BROWSER_OK", opens[0].result_summary)
        self.assertIn("example.com",
                      browsertools.effective_domains())

    def test_job_naming_no_domain_still_denies(self):
        loop, res = self._run_open(
            "Write a poem about the sea.",
            "https://example.com",
            "The page could not be opened.")
        denied = [s for s in res.steps
                  if s.kind == "sentinel-denied"]
        self.assertEqual(len(denied), 1)
        self.assertIn("no browser domains are authorised",
                      denied[0].result_summary)


class VerifyFetchTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _rpc_version(self, action, **kw):
        url = kw.get("url", "")
        return {"url": url, "title": "version.json",
                "text": '{"versionCode": 35, "versionName": "1.0.12"}',
                "elements": []}

    def test_verify_a_finish_without_fetch_bounces(self):
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=ScriptedModel([
                native("run_python", {"code": "print('checking')"}),
                native("finish", {"summary":
                    "The latest version is 1.0.12.", "outputs": []}),
                native("browser_open", {"url":
                    "https://bitcoin-or-nothing.pages.dev/"
                    "lille/version.json"}),
                native("finish", {"summary":
                    "The latest version is 1.0.12 (versionCode "
                    "35), read from version.json.", "outputs": []}),
            ]), workspace_root=self.root)
            res = loop.run(
                "Is the Lille app's latest version on its public "
                "download page version 1.0.12 or newer? Check the "
                "actual source.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("canonical source", rejected[0].result_summary)

    def test_verify_b_registry_fetch_required(self):
        def _rpc_names(action, **kw):
            url = kw.get("url", "")
            return {"url": url, "title": "names.json",
                    "text": '{"names": ["a", "b", "c"]}',
                    "elements": []}

        with mock.patch.object(browsertools, "_rpc",
                               side_effect=_rpc_names):
            loop = TaskLoop(model_call=ScriptedModel([
                native("run_python", {"code": "print('checking')"}),
                native("finish", {"summary":
                    "The registry has 34 names.", "outputs": []}),
                native("browser_open", {"url":
                    "https://fluidwallet.dpdns.org/names.json"}),
                # A count is a derived value: it must stand
                # in the evidence, computed by a tool — the
                # v1.0.15 evidence gate's own rule — before
                # the finish may assert it.
                native("run_python", {"code":
                    "names = ['a', 'b', 'c']\nprint(len(names))"}),
                native("finish", {"summary":
                    "The registry has 3 names in the fetched "
                    "file.", "outputs": []}),
            ]), workspace_root=self.root)
            res = loop.run(
                "Someone claims the Fluid names registry has "
                "fewer than 10 names in it. Check the registry "
                "itself and tell me how many names it actually "
                "has.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("canonical source", rejected[0].result_summary)


class ResearchFieldsTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_items_without_fields_bounce_then_land(self):
        # Round 4's research-a, verbatim in shape: two events
        # listed, zero deadlines. The finish asserts a date
        # (so the degenerate check does not claim it) but the
        # ITEMS carry no deadline each.
        task_id, task_dir = "research-x", os.path.join(
            self.root, "research-x")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "sources.txt"), "w") as f:
            f.write("Open Source Summit Lagos 2026 — applications "
                    "close 20 December 2026. Solo entries welcome.\n"
                    "Devconnect Buenos Aires 2026 — applications "
                    "close 15 January 2027. Solo entries welcome.\n")
        bad = ("Searched 28 November 2026. I found 2 upcoming "
               "events:\n\n"
               "### 1. **Open Source Summit Lagos 2026**\n"
               "Solo entries welcome.\n\n"
               "### 2. **Devconnect Buenos Aires 2026**\n"
               "Solo entries welcome.\n")
        good = ("Searched 28 November 2026. I found 2 upcoming "
                "events:\n\n"
                "### 1. **Open Source Summit Lagos 2026**\n"
                "- **Deadline**: 20 December 2026\n\n"
                "### 2. **Devconnect Buenos Aires 2026**\n"
                "- **Deadline**: 15 January 2027\n")
        loop = TaskLoop(model_call=ScriptedModel([
            native("read_file", {"path": "sources.txt"}),
            native("finish", {"summary": bad, "outputs": []}),
            native("finish", {"summary": good, "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Find hackathons open right now for solo online "
            "entry; give me the ones with deadlines still "
            "ahead, with the deadline for each.",
            task_id=task_id, task_dir=task_dir)
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, good)
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("deadline or figure",
                      rejected[0].result_summary)

    def test_plan_steps_are_not_research_items(self):
        # Her own plan steps are working, not fetched items:
        # a finish listing them without dates/numbers must
        # not be bounced for missing fields.
        plan = ("Launch plan:\n\n"
                "- **Define goals**: what the programme rewards\n"
                "- **Recruit judges**: who grades entries\n"
                "- **Set the timeline**: when each phase lands\n")
        loop = TaskLoop(model_call=ScriptedModel([
            text(plan),
            native("finish", {"summary": plan, "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(
            "Break 'launch a referral programme' into ordered "
            "steps; mark which steps depend on which.")
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps if s.kind == "finish-rejected"]
        self.assertEqual(
            [s for s in rejected
             if "deadline or figure" in s.result_summary], [])


class LessonsLoopTests(unittest.TestCase):
    """Fix 6 on the core path: reflection writes validated
    lessons, lessons ride the next task's prompt snapshot,
    and outcomes verify them."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")
        self.lessons = os.path.join(self.root, "lessons.json")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_narration_pause_writes_lesson_then_success_proves_it(self):
        from free_agent import lessons as lessons_mod
        loop = TaskLoop(
            model_call=ScriptedModel([text("narrating")] * 8),
            workspace_root=self.root, lessons_path=self.lessons)
        res = loop.run("write a file")
        self.assertEqual(res.status, "stopped")
        store = lessons_mod.LessonStore(self.lessons)
        active = store.active()
        self.assertEqual(len(active), 1)
        lesson = active[0]
        self.assertEqual(lesson["shape"], "narration-pause")
        self.assertEqual(lesson["task_id"], res.task_id)
        self.assertEqual(lesson["status"], "unproven")
        self.assertTrue(lesson["evidence_steps"])

        # A second task that narrates once, then acts and
        # completes: its prompt snapshot must carry the
        # lesson. One success advances the streak but does
        # not prove it (v1.0.23, battery fix 7); three
        # consecutive same-shape successes do.
        model2 = ScriptedModel([
            text("Starting on it."),
            native("write_file", {"path": "a.txt", "content": "hi"}),
            native("finish", {"summary": "wrote a.txt",
                              "outputs": ["a.txt"]}),
        ])
        loop2 = TaskLoop(model_call=model2, workspace_root=self.root,
                         lessons_path=self.lessons)
        res2 = loop2.run("write a file a.txt containing hi")
        self.assertEqual(res2.status, "done")
        system = model2.seen[0][0].get("content", "")
        self.assertIn("Lessons from your own earlier tasks", system)
        self.assertIn("narration-pause", system)
        self.assertIn(res.task_id, system)
        streaked = [l for l in store.active()
                    if l["id"] == lesson["id"]]
        self.assertEqual(len(streaked), 1)
        self.assertEqual(streaked[0]["status"], "unproven")
        self.assertEqual(streaked[0]["clean_streak"], 1)
        for _ in range(2):
            loop_n = TaskLoop(model_call=ScriptedModel([
                text("Starting on it."),
                native("write_file", {"path": "a.txt",
                                      "content": "hi"}),
                native("finish", {"summary": "wrote a.txt",
                                  "outputs": ["a.txt"]}),
            ]), workspace_root=self.root,
                lessons_path=self.lessons)
            res_n = loop_n.run("write a file a.txt containing hi")
            self.assertEqual(res_n.status, "done")
        proven = [l for l in store.active()
                  if l["id"] == lesson["id"]]
        self.assertEqual(len(proven), 1)
        self.assertEqual(proven[0]["status"], "proven")

    def test_clean_success_writes_no_lesson(self):
        from free_agent import lessons as lessons_mod
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {"path": "a.txt", "content": "hi"}),
            native("finish", {"summary": "wrote a.txt",
                              "outputs": ["a.txt"]}),
        ]), workspace_root=self.root, lessons_path=self.lessons)
        res = loop.run("write a file a.txt containing hi")
        self.assertEqual(res.status, "done")
        store = lessons_mod.LessonStore(self.lessons)
        self.assertEqual(store.active(), [])

    def test_repeat_failure_escalates(self):
        from free_agent import lessons as lessons_mod
        for _ in range(2):
            loop = TaskLoop(
                model_call=ScriptedModel([text("narrating")] * 8),
                workspace_root=self.root, lessons_path=self.lessons)
            loop.run("write a file")
        store = lessons_mod.LessonStore(self.lessons)
        active = store.active()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["status"], "escalated")
        self.assertEqual(active[0]["escalations"], 1)


if __name__ == "__main__":
    unittest.main()
