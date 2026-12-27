"""Round-32 fix classes (v1.0.47): plan paraphrase
dedupe (plan explosion), per-class step economy,
contradiction recovery on table-heavy finishes
(label-value items, derived rounding, carry-repair
sanitise), research enumeration depth (second dated
steer), still-running honesty at the budget boundary,
and the R8/shrink structural guards."""
import os
import unittest

from free_agent import loop as loop_mod
from free_agent import planstate
from free_agent.loop import (
    Step, TaskLoop, _items_missing_fields,
    _strip_ungrounded_sentences, _ungrounded_numbers)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


class PlanParaphraseDedupe(unittest.TestCase):
    def test_tense_drift_is_same_work(self):
        self.assertTrue(planstate.same_work(
            "Write PLAN.md to workspace and verify by "
            "reading it back",
            "PLAN.md written and verified via read-back"))

    def test_clause_swap_is_same_work(self):
        self.assertTrue(planstate.same_work(
            "Define entry: Gatekeeper — Track 1 "
            "inbox/calendar agent, written 100% from "
            "scratch during the window",
            "Define entry: Gatekeeper — Track 1 "
            "inbox/calendar agent, written fresh "
            "in-window"))

    def test_shared_topic_stays_distinct(self):
        self.assertFalse(planstate.same_work(
            "check www consistency",
            "check apex consistency"))
        self.assertFalse(planstate.same_work(
            "Verify names.json validation rules",
            "Verify names.json registry drift"))

    def test_done_paraphrase_closes_open_item(self):
        plan, _ = planstate.apply_plan_note([], {
            "subgoals": [
                "Write PLAN.md to workspace and verify "
                "by reading it back"]})
        plan, obs = planstate.apply_plan_note(plan, {
            "done": ["PLAN.md written and verified "
                     "via read-back"]},
            evidence=["agentware-2026/PLAN.md"])
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["status"], "done")
        self.assertIn("open=0", obs)

    def test_replan_paraphrase_does_not_inflate(self):
        plan, _ = planstate.apply_plan_note([], {
            "subgoals": [
                "Identify pre-kickoff prep work allowed "
                "(planning docs, prompt sketches, test "
                "accounts)"]})
        plan, _ = planstate.apply_plan_note(plan, {
            "subgoals": [
                "Identify pre-kickoff prep work allowed "
                "(planning docs, prompts, non-code)"]})
        self.assertEqual(len(plan), 1)


class StepEconomyClasses(unittest.TestCase):
    def test_plan_notes_have_own_allowance(self):
        # 9 plan_notes against a 1-step budget: plan
        # recording must not eat the productive step.
        replies = [
            {"content": None, "tool_calls": [{
                "id": str(i), "name": "plan_note",
                "args": {"facts": f"fact {i}"}}]}
            for i in range(9)]
        replies.append(
            {"content": None, "tool_calls": [{
                "id": "f", "name": "finish",
                "args": {"summary": "The answer is 42.",
                         "outputs": []}}]})
        it = iter(replies)
        lp = TaskLoop(
            model_call=lambda m, t: next(it),
            workspace_root="/tmp", max_steps=1)
        # Plan items open would block the finish gate;
        # mark them done in the last plan note instead.
        result = lp.run("What is the answer?",
                        task_id="economy-plan-test")
        # Either done or stopped on the plan gate — but
        # never stopped for step budget before reaching
        # the finish attempt.
        self.assertNotIn("step budget", result.summary
                         if result.status != "done"
                         else "")


class ContradictionRecovery(unittest.TestCase):
    def _state(self, task, messages, steps):
        return {
            "task_text": task,
            "messages": messages,
            "steps": steps,
            "task_dir": "/tmp",
            "baseline": {},
        }

    def test_label_value_item_owes_no_figure(self):
        page = ("BROWSER_OK opened "
                "https://en.wikipedia.org/wiki/Nigeria\n"
                "URL: https://en.wikipedia.org/wiki/Nigeria\n"
                "Title: Nigeria - Wikipedia\n"
                "Capital\tAbuja\n"
                "Population estimate 242,747,130 (2026)")
        st = self._state(
            "Open the Wikipedia article for Nigeria and "
            "tell me: its capital, and the population "
            "estimate the article gives with its year.",
            [{"role": "tool",
              "content": "Tool result (browser_open): "
                         + page}],
            [Step(1, "tool", "browser_open",
                  "url='https://en.wikipedia.org/wiki/"
                  "Nigeria'", "opened",
                  result_full=page)])
        summary = ("1. **Capital** — Abuja\n"
                   "2. **Population estimate** — "
                   "242,747,130 (2026 estimate)")
        self.assertEqual(
            _items_missing_fields(summary, st), [])

    def test_derived_rounded_table_value_grounds(self):
        st = self._state(
            "Split $100 across 14 shares.",
            [{"role": "tool",
              "content": "Tool result (run_python): "
                         "7.142857142857143 "
                         "3.5714285714285716 "
                         "28.571428571428573 house 4"}],
            [Step(1, "tool", "run_python", "{}",
                  "computed",
                  result_full="7.142857142857143 "
                              "3.5714285714285716 "
                              "28.571428571428573 house 4")])
        summary = ("Each share $7.1429, guaranteed "
                   "$3.5714. House x4 total $28.5714, "
                   "guaranteed half $14.2857.")
        self.assertEqual(
            _ungrounded_numbers(summary, st, []), [])

    def test_invented_value_still_ungrounded(self):
        st = self._state(
            "Split $100 across 14 shares.",
            [{"role": "tool",
              "content": "Tool result (run_python): "
                         "7.142857142857143"}],
            [Step(1, "tool", "run_python", "{}",
                  "computed",
                  result_full="7.142857142857143")])
        summary = "Each share $7.1429. Fee $999.99."
        self.assertIn(
            "999.99", _ungrounded_numbers(summary, st, []))

    def test_strip_ungrounded_side_note_keeps_table(self):
        summary = ("| User | Share |\n"
                   "|---|---|\n"
                   "| Meeday | $7.1429 |\n"
                   "Rounding leaves a ~$0.02 residue. "
                   "The ledger balances exactly.")
        clean = _strip_ungrounded_sentences(
            summary, ["0.02"])
        self.assertIsNotNone(clean)
        self.assertIn("| Meeday | $7.1429 |", clean)
        self.assertNotIn("0.02", clean)
        self.assertIn("ledger balances", clean)

    def test_strip_never_touches_table_rows(self):
        summary = "| Fee | $999.99 |\nDone."
        self.assertIsNone(
            _strip_ungrounded_sentences(
                summary, ["999.99"]))


class R8StructuralGuards(unittest.TestCase):
    def _read(self, rel):
        with open(os.path.join(ROOT, rel)) as f:
            return f.read()

    def test_proguard_keeps(self):
        rules = self._read("android/app/proguard-rules.pro")
        for needle in (
                "com.walletconnect.**",
                "androidx.security.crypto.**",
                "com.google.crypto.tink.**",
                "net.openid.appauth.**",
                "com.google.android.gms.**",
                "androidx.work.ListenableWorker",
                "enum org.freeagent.app.**",
                "JavascriptInterface",
                "BroadcastReceiver"):
            self.assertIn(needle, rules)

    def test_name_referenced_drawables_kept(self):
        keep = self._read(
            "android/app/src/main/res/raw/keep.xml")
        for name in ("ic_send", "ic_stop", "mascot_idle",
                     "mascot_thinking", "mascot_working",
                     "mascot_waiting", "mascot_done",
                     "mascot_stuck"):
            self.assertIn(f"@drawable/{name}", keep)
            self.assertTrue(os.path.exists(os.path.join(
                ROOT, "android/app/src/main/res/drawable",
                name + ".xml")), name)

    def test_version_and_size_guards(self):
        gradle = self._read("android/app/build.gradle")
        self.assertIn('versionName "1.0.79"', gradle)
        self.assertIn("versionCode 102", gradle)
        self.assertIn("minifyEnabled true", gradle)
        self.assertIn("shrinkResources true", gradle)
        self.assertIn("verifyNoBundledModels", gradle)
        self.assertIn(
            "androidx.recyclerview:recyclerview:1.1.0",
            gradle)

    def test_thread_voices_and_recyclerview_wired(self):
        main = self._read(
            "android/app/src/main/java/org/freeagent/app/"
            "MainActivity.kt")
        self.assertIn("ThreadVoices.classify", main)
        self.assertIn("playEmbersIfAllowed", main)
        self.assertIn("draftKey", main)
        chats = self._read(
            "android/app/src/main/java/org/freeagent/app/"
            "ChatListActivity.kt")
        self.assertIn("RecyclerView", chats)


if __name__ == "__main__":
    unittest.main()
