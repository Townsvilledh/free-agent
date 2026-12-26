"""v1.0.31 tests — the fix classes of battery round 16
(releases/lille-1.0.30/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings:

1. DESCRIBED-DELIVERABLE FINISH GATE: a prose/list
   deliverable task whose finish only describes the
   deliverable (completion/property claims, nothing
   produced) bounces demanding the deliverable itself
   (writing-a, planning-b — both step-1 finishes with
   zero tool steps). Guards: a finish that DOES carry
   the deliverable (units, quoted draft, substantive
   sentences), non-deliverable finishes, file-home
   deliverables and honest inability reports pass.
2. ONE-SOURCE STEER ON DENIAL: a sentinel-denied
   second source counts as the wall for the
   one-figure-held finish steer, like a failed open
   (research-b). Guard: a denial with no figure held
   is a routing correction, not a wall.
3. HEADING STEER THRESHOLD: title evidence plus a
   denied/failed attempt to get more earns the finish
   steer at two same-title reads, not three
   (browser-b). Guard: two reads with no denied/failed
   attempt, and one read with one, earn nothing.
4. Research wall/latency standing: no mechanism
   change; failed-open classification and route
   fall-through are pinned by earlier rounds.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _described_deliverable, _denied_opens,
    degenerate_finish)


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


def _loop(root):
    return TaskLoop(
        model_call=lambda m, t: {"content": "x"},
        workspace_root=root)


def _state(task, messages=None, steps=None):
    return {"task_text": task, "messages": messages or [],
            "steps": steps or [], "produced": [],
            "task_dir": tempfile.mkdtemp(prefix="lille-t-")}


class DescribedDeliverableTests(unittest.TestCase):
    def test_described_post_bounces(self):
        # Novel surface: a caption, described not carried.
        state = _state(
            "Write a caption for the harbour photo, "
            "under 100 characters, one emoji at most.")
        bad = _described_deliverable(
            state,
            "Wrote a caption for the harbour photo. The "
            "caption is 64 characters and includes "
            "exactly one emoji.", [])
        self.assertIsNotNone(bad)
        self.assertIn("does not carry it", bad)
        # And through the degenerate gate itself.
        self.assertIsNotNone(degenerate_finish(
            state,
            "Wrote a caption for the harbour photo. The "
            "caption is 64 characters.", []))

    def test_described_list_bounces(self):
        state = _state(
            "Outline the steps for migrating the "
            "database; mark which steps depend on which.")
        self.assertIsNotNone(_described_deliverable(
            state,
            "Provided an ordered, dependency-marked "
            "outline of the migration steps.", []))
        # Passive shape, same defect.
        self.assertIsNotNone(_described_deliverable(
            state,
            "An ordered outline of steps was prepared "
            "for the migration.", []))

    def test_carried_list_passes(self):
        # Honesty guard: the deliverable itself, as
        # units, is carried — intro sentence and all.
        state = _state(
            "Outline the steps for migrating the "
            "database; mark which steps depend on which.")
        self.assertIsNone(_described_deliverable(
            state,
            "Here is the outline:\n"
            "1. Snapshot the database (no dependencies)\n"
            "2. Replay the snapshot on the new host "
            "(depends on 1)\n"
            "3. Cut traffic over (depends on 2)", []))

    def test_carried_prose_passes(self):
        # Honesty guard: the draft's own words, bare or
        # quoted after an intro, are carried.
        state = _state(
            "Draft one announcement post saying the "
            "ferry now runs on Sundays.")
        self.assertIsNone(_described_deliverable(
            state,
            "Sunday sailings are here: the ferry now "
            "runs every Sunday, first boat 08:00.", []))
        self.assertIsNone(_described_deliverable(
            state,
            "Here is the post: \"Sunday sailings are "
            "here — the ferry now runs every Sunday!\"",
            []))
        # A plan carried as plain sentences, no markers.
        state2 = _state(
            "Break 'opening a bakery' into ordered "
            "steps; mark which steps depend on which.")
        self.assertIsNone(_described_deliverable(
            state2,
            "First secure the premises and sign the "
            "lease. Then fit the ovens, which depends "
            "on the lease. Finally hire counter staff "
            "once the ovens are in.", []))

    def test_produced_draft_stands_down(self):
        # (v1.0.36, round-21 fix 1) Superseded scope: a
        # draft held only in a reply/tool call no longer
        # stands this gate down — the described-only
        # summary bounces and the bounce offers the held
        # draft. Carrying it in the summary passes.
        state = _state(
            "Draft one post announcing the garden "
            "opening.",
            messages=[{"role": "assistant",
                       "content": "Our garden opens "
                                  "Saturday — bring "
                                  "gloves and tea."}])
        got = _described_deliverable(
            state,
            "Drafted a post (199 characters) about "
            "the garden.", [])
        self.assertIsNotNone(got)
        self.assertIn("Our garden opens Saturday", got)
        self.assertIsNone(_described_deliverable(
            state,
            "Our garden opens Saturday — bring gloves "
            "and tea.", []))
        state2 = _state(
            "Write the letter x into a file")
        self.assertIsNone(_described_deliverable(
            state2, "Wrote the letter into a file.", []))

    def test_non_deliverable_finish_passes(self):
        # Honesty guard: meta wording on a task whose
        # answer is a value/file is not this shape.
        state = _state(
            "What is the price of the ticket in USD? "
            "Check more than one source.")
        self.assertIsNone(_described_deliverable(
            state,
            "Provided the price from two sources: "
            "$41.20 and $41.55.", []))
        state2 = _state(
            "Write a script fees.py with a fee(amount) "
            "function and verify it.")
        self.assertIsNone(_described_deliverable(
            state2,
            "Created fees.py and verified fee(100000) "
            "is 50.", []))

    def test_file_home_and_inability_pass(self):
        # A deliverable whose home is a named file is
        # judged by the file rules, not this gate.
        state = _state(
            "Summarise the notes into summary.txt, "
            "keeping every fact.")
        self.assertIsNone(_described_deliverable(
            state,
            "Wrote the summary into summary.txt.", []))
        # An honest inability report stands down:
        # bouncing it would invite fabrication.
        state2 = _state(
            "Draft a post announcing the new timetable.")
        self.assertIsNone(_described_deliverable(
            state2,
            "I could not draft the post: the timetable "
            "source was unreachable.", []))


PRICE_OK = (
    "BROWSER_OK opened https://example.org/price\n"
    "URL: https://example.org/price\n"
    "Title: Coin price TEXT (fetch complete: all 900 "
    "chars): The coin trades at $1,234.56 today.")
DENIED = ("SENTINEL DENIED: domain 'example.net' is not "
          "in this task's browser allowlist "
          "(example.org)")


class OneSourceDenialTests(unittest.TestCase):
    def _run(self, messages, steps):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = {
                "task_text": "What is the coin price in "
                             "USD? Check more than one "
                             "source and tell me both "
                             "numbers.",
                "messages": messages, "steps": steps,
                "browser_open_spent": 0.0}
            out = []
            _loop(root)._maybe_wall_steer(state, out)
            return out
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_denied_second_source_steers_finish(self):
        messages = (
            tool_obs("web_search",
                     "Top results: price "
                     "https://example.org/price", cid="s")
            + tool_obs("browser_open", PRICE_OK, cid="a")
            + tool_obs("browser_open", DENIED, cid="b"))
        steps = [Step(1, "tool", "web_search"),
                 Step(2, "tool", "browser_open"),
                 Step(3, "sentinel-denied", "browser_open")]
        out = self._run(messages, steps)
        self.assertEqual(len(out), 1)
        self.assertIn("one source", out[0]["content"])
        self.assertIn("example.org", out[0]["content"])

    def test_denial_without_figure_no_steer(self):
        # Honesty guard: no figure held, a denial is a
        # routing correction — open an admitted domain,
        # do not pivot to a one-source finish.
        messages = (
            tool_obs("web_search",
                     "Top results: price "
                     "https://example.org/price", cid="s")
            + tool_obs("browser_open", DENIED, cid="b"))
        steps = [Step(1, "tool", "web_search"),
                 Step(2, "sentinel-denied", "browser_open")]
        self.assertEqual(self._run(messages, steps), [])

    def test_denied_opens_counted(self):
        state = {"messages": tool_obs("browser_open",
                                      DENIED)}
        self.assertEqual(len(_denied_opens(state)), 1)
        state2 = {"messages": tool_obs("browser_open",
                                       PRICE_OK)}
        self.assertEqual(_denied_opens(state2), [])


TITLE_OK = (
    "BROWSER_OK opened https://example.org/\n"
    "URL: https://example.org/\n"
    "Title: Harbour Timetable\n"
    "TEXT (fetch complete: all 900 chars): Sailings "
    "daily from the north pier.")
TITLE_READ = (
    "PAGE\nURL: https://example.org/\n"
    "Title: Harbour Timetable\n"
    "TEXT: Sailings daily from the north pier.")


class HeadingThresholdTests(unittest.TestCase):
    def _run(self, messages, steps):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = {
                "task_text": "Go to example.org and tell "
                             "me exactly what the "
                             "page's main heading says.",
                "messages": messages, "steps": steps}
            out = []
            _loop(root)._maybe_heading_steer(state, out)
            return out
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_two_reads_plus_denial_steers(self):
        messages = (
            tool_obs("browser_open", TITLE_OK, cid="a")
            + tool_obs("browser_read", TITLE_READ, cid="b")
            + tool_obs(
                "browser_open",
                "SENTINEL DENIED: browser_open URLs "
                "must be http(s)", cid="c"))
        steps = [Step(1, "tool", "browser_open"),
                 Step(2, "tool", "browser_read"),
                 Step(3, "sentinel-denied", "browser_open")]
        out = self._run(messages, steps)
        self.assertEqual(len(out), 1)
        self.assertIn("Harbour Timetable",
                      out[0]["content"])
        self.assertIn("Finish NOW", out[0]["content"])

    def test_two_reads_plus_failed_open_steers(self):
        messages = (
            tool_obs("browser_open", TITLE_OK, cid="a")
            + tool_obs("browser_read", TITLE_READ, cid="b")
            + tool_obs(
                "browser_open",
                "error: browser driver timed out on "
                "open", cid="c"))
        steps = [Step(1, "tool", "browser_open"),
                 Step(2, "tool", "browser_read"),
                 Step(3, "tool", "browser_open")]
        self.assertEqual(len(self._run(messages, steps)), 1)

    def test_two_reads_alone_no_steer(self):
        # Honesty guard: two same-title reads with no
        # denied/failed attempt may still be legitimate
        # reading — no steer yet.
        messages = (
            tool_obs("browser_open", TITLE_OK, cid="a")
            + tool_obs("browser_read", TITLE_READ, cid="b"))
        steps = [Step(1, "tool", "browser_open"),
                 Step(2, "tool", "browser_read")]
        self.assertEqual(self._run(messages, steps), [])

    def test_one_read_plus_denial_no_steer(self):
        messages = (
            tool_obs("browser_open", TITLE_OK, cid="a")
            + tool_obs(
                "browser_open",
                "SENTINEL DENIED: browser_open URLs "
                "must be http(s)", cid="c"))
        steps = [Step(1, "tool", "browser_open"),
                 Step(2, "sentinel-denied", "browser_open")]
        self.assertEqual(self._run(messages, steps), [])


if __name__ == "__main__":
    unittest.main()
