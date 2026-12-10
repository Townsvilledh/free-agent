"""v1.0.29 tests — the fix classes of battery round 14
(releases/lille-1.0.28/battery/GRADE.md), pinned by SHAPE
with held-out novel phrasings:

1. REFUSED-FINISH DETERMINISTIC CLOSE: the unsourced-items
   judge scopes to research runs (fetched, date-demanding
   or fetch-demanding), so a plan file's own listed items
   no longer kill the prose-deliverable close at the park.
2. STRUCTURE-LINE COUNT: a whole-page structure line
   ("object with N top-level keys", counted over the
   whole page) grounds a count of that collection.
3. STATED-LENGTH HONESTY: a draft produced inside a
   tool-call argument is a recount candidate, so a
   finish counting a draft it does not carry is judged
   against the trace draft.
4. RESEARCH WALL: repeated failed opens with search
   evidence held earn a wall-aware pivot steer to the
   search listings.
5. Route standing: no mechanism change (account-level
   limiting; probe-gated re-run stands).
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _count_grounded, _miscounted_assertion,
    _uncounted_assertion, finish_consistency,
    unsourced_items)


def text(content):
    return {"content": content, "tool_calls": None}


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name,
                            "args": args}]}


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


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


# A novel plan shape: bold-led items, closing tips, no
# fetched source anywhere in the run.
PLAN = (
    "# Two-Day Workshop Runbook\n\n"
    "## Day 1\n"
    "- **Book the hall** — confirm the deposit.\n"
    "- **Print the handouts** — twenty copies.\n"
    "- **Test the projector** — bring a spare cable.\n\n"
    "## Day 2\n"
    "- **Run the workshop** — start on time.\n"
    "- **Collect feedback** — paper forms at the door.\n"
    "- **Share the slides** — link in the group chat.\n\n"
    "Tips:\n"
    "- **Arrive early** — the hall opens late.\n"
    "- **Bring water** — the tap is unreliable.\n")


class RefusedFinishCloseTests(unittest.TestCase):
    def test_own_plan_items_not_unsourced(self):
        state = {"task_text": "Make a two-day plan for my "
                              "workshop.",
                 "messages": tool_obs("read_file", PLAN[:400])}
        self.assertEqual(unsourced_items(PLAN, state), [])
        self.assertIsNone(finish_consistency(state, PLAN))

    def test_described_plan_lands_via_close_not_park(self):
        # planning-a's shape, novel wording: write the
        # plan, finish describing it twice — the refused
        # finish must close deterministically on the
        # produced prose deliverable, not park.
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            desc = ("Created the workshop runbook in "
                    "runbook.md covering both days and the "
                    "closing tips.")
            model = ScriptedModel([
                native("write_file",
                       {"path": "runbook.md",
                        "content": PLAN}),
                native("finish", {"summary": desc,
                                  "outputs": ["runbook.md"]},
                       cid="c2"),
                native("read_file", {"path": "runbook.md"},
                       cid="c3"),
                native("finish", {"summary": desc,
                                  "outputs": ["runbook.md"]},
                       cid="c4"),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(
                "I have 2 days to prepare a workshop: hall, "
                "handouts, and slides. Make a day-by-day "
                "plan.")
            self.assertEqual(res.status, "done")
            self.assertIn("Book the hall", res.summary)
            self.assertIn("Bring water", res.summary)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_fetched_run_items_still_sourced_checked(self):
        # Honesty guard: a run that DID fetch still has
        # invented listed items bounced.
        obs = ("Top results: Summit Alpha "
               "https://example.org/a")
        state = {"task_text": "find summits with deadlines",
                 "messages": tool_obs("web_search", obs)}
        bad = unsourced_items(
            "- **Summit Alpha** — a summit\n"
            "- **Invented Gala** — another summit", state)
        self.assertEqual(bad, ["Invented Gala"])

    def test_date_task_file_sources_still_checked(self):
        # Honesty guard: a date-demanding task whose
        # sources were read from a file is still judged.
        state = {"task_text": "Report the events in the "
                              "sandbox with their deadlines.",
                 "messages": tool_obs(
                     "read_file",
                     "Harbour Fair — closes 20 December "
                     "2026.\n")}
        bad = unsourced_items(
            "- **Harbour Fair** — an event\n"
            "- **Phantom Expo** — another event", state)
        self.assertEqual(bad, ["Phantom Expo"])


STRUCT_OBS = (
    "BROWSER_OK opened https://example.org/members.json\n"
    "URL: https://example.org/members.json\n"
    "Title: JSON structure (fetch complete — counted over "
    "the whole page text, not the excerpt): object with "
    "17 top-level keys: ada, bola, chidi, dara")


class StructureCountTests(unittest.TestCase):
    def _state(self, task):
        return {"task_text": task,
                "messages": tool_obs("browser_open",
                                     STRUCT_OBS),
                "steps": []}

    def test_structure_line_grounds_collection_count(self):
        state = self._state(
            "How many members does the registry actually "
            "have?")
        self.assertTrue(_count_grounded(
            "17", "members", state, []))
        self.assertIsNone(_uncounted_assertion(
            "The registry actually has 17 members.",
            state, []))

    def test_array_structure_line_grounds_count(self):
        obs = ("BROWSER_OK opened https://example.org/x\n"
               "JSON structure (fetch complete — counted "
               "over the whole page text, not the "
               "excerpt): array with 9 entries")
        state = {"task_text": "How many entries are in "
                              "the list?",
                 "messages": tool_obs("browser_open", obs),
                 "steps": []}
        self.assertTrue(_count_grounded(
            "9", "entries", state, []))

    def test_wrong_number_not_grounded(self):
        # Honesty guard: the structure line grounds its
        # own number only.
        state = self._state(
            "How many members does the registry have?")
        self.assertFalse(_count_grounded(
            "18", "members", state, []))
        self.assertIsNotNone(_uncounted_assertion(
            "The registry has 18 members.", state, []))

    def test_unasked_count_not_grounded(self):
        # Honesty guard: a count the task never asked
        # about earns nothing from a structure line.
        state = self._state("Summarise the registry page.")
        self.assertFalse(_count_grounded(
            "17", "elephants", state, []))


DRAFT = ("Our community garden opens Saturday morning — "
         "bring gloves, we provide the tools and tea.")


class StatedLengthTests(unittest.TestCase):
    def _state(self):
        return {
            "task_text": "Draft one post (max 200 "
                         "characters) about the garden.",
            "messages": [
                {"role": "assistant", "content": None,
                 "tool_calls": [{
                     "id": "c1",
                     "function": {
                         "name": "x_post",
                         "arguments":
                             '{"text": "' + DRAFT + '"}'}}]},
                {"role": "tool", "tool_call_id": "c1",
                 "content": "SENTINEL DENIED: no browser "
                            "domains are authorised"}],
            "produced": [], "steps": []}

    def test_tool_call_draft_is_recount_candidate(self):
        bad = _miscounted_assertion(
            "Drafted a post (199 characters) about the "
            "garden opening.", self._state(), [])
        self.assertIsNotNone(bad)
        self.assertEqual(bad[2], len(DRAFT))

    def test_true_count_not_bounced(self):
        # Honesty guard in the other direction: the
        # computed count lands.
        good = _miscounted_assertion(
            f"Drafted a post ({len(DRAFT)} characters): "
            + DRAFT, self._state(), [])
        self.assertIsNone(good)

    def test_false_count_finish_bounces_then_lands(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([
                native("x_post", {"text": DRAFT}),
                native("finish",
                       {"summary": "Drafted a post (199 "
                                   "characters) about "
                                   "the garden.",
                        "outputs": []}, cid="c2"),
                native("finish",
                       {"summary": f"Draft ({len(DRAFT)} "
                                   f"characters): "
                                   + DRAFT,
                        "outputs": []}, cid="c3"),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(
                "Draft one post (max 200 characters) "
                "announcing the community garden opening. "
                "No giveaways.")
            self.assertEqual(res.status, "done")
            self.assertIn(DRAFT, res.summary)
            rejected = [s for s in res.steps
                        if s.kind == "finish-rejected"]
            self.assertEqual(len(rejected), 1)
            self.assertIn(str(len(DRAFT)),
                          rejected[0].result_summary)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class WallSteerTests(unittest.TestCase):
    def _state(self, opens, searches=1, spent=0.0):
        msgs = []
        steps = []
        n = 0
        for i in range(searches):
            n += 1
            steps.append(Step(n, "tool", "web_search"))
            msgs += tool_obs(
                "web_search",
                "Top results: Gala https://example.org/g",
                cid=f"s{i}")
        for i, obs in enumerate(opens):
            n += 1
            steps.append(Step(n, "tool", "browser_open"))
            msgs += tool_obs("browser_open", obs,
                             cid=f"o{i}")
        return {"task_text": "Find galas open now with "
                             "deadlines ahead.",
                "messages": msgs, "steps": steps,
                "browser_open_spent": spent}

    def _loop(self, root):
        return TaskLoop(model_call=ScriptedModel([text("x")]),
                        workspace_root=root)

    def test_repeated_failed_opens_earn_pivot_steer(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            loop = self._loop(root)
            state = self._state([
                "CHALLENGE kind=captcha detail=iframe",
                "error: browser driver timed out on open"])
            messages = []
            loop._maybe_wall_steer(state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("search listings",
                          messages[0]["content"])
            self.assertIn("unverified",
                          messages[0]["content"])
            # Not again without two further failed opens.
            messages2 = []
            loop._maybe_wall_steer(state, messages2)
            self.assertEqual(messages2, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_no_steer_on_single_failure_or_success(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            loop = self._loop(root)
            messages = []
            loop._maybe_wall_steer(
                self._state(["error: CDP timeout"]),
                messages)
            self.assertEqual(messages, [])
            loop._maybe_wall_steer(
                self._state([
                    "BROWSER_OK opened https://example.org",
                    "BROWSER_OK opened https://example.org/2"]),
                messages)
            self.assertEqual(messages, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_spent_wall_budget_steers_after_one_failure(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            loop = self._loop(root)
            state = self._state(
                ["error: this task's browser-open wall "
                 "budget (300s) is spent"],
                searches=2, spent=299.0)
            messages = []
            loop._maybe_wall_steer(state, messages)
            self.assertEqual(len(messages), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
