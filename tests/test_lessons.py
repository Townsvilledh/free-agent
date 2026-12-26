"""v1.0.17 tests — the recursive learning loop module
(free_agent/lessons.py): validated lesson writes, the
prompt snapshot, verification transitions (prove /
escalate / delete), and the graded-battery study."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import lessons as L

GRADES = [
    "/home/hatch/workspace/releases/lille-1.0.13/battery/GRADE.md",
    "/home/hatch/workspace/releases/lille-1.0.14/battery/GRADE.md",
    "/home/hatch/workspace/releases/lille-1.0.15/battery/GRADE.md",
]


def step(n, kind, tool="", args="", result=""):
    return {"n": n, "kind": kind, "tool": tool,
            "args_summary": args, "result_summary": result}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-lessons-")
        self.path = os.path.join(self.root, "lessons.json")
        self.store = L.LessonStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_validated_write_refuses_invented_evidence(self):
        # A lesson citing a step that does not exist in the
        # trace is refused, not stored: no invented lessons.
        steps = [step(1, "tool", "write_file", "path='a.txt'",
                      "wrote a.txt")]
        lesson = {"id": "x1", "task_id": "t1",
                  "shape": "narration-pause", "text": "made up",
                  "evidence_steps": [99],
                  "evidence_quotes": ["nothing here"],
                  "status": "unproven", "escalations": 0,
                  "created_at": 0, "updated_at": 0, "history": []}
        added, reason = self.store.add(
            lesson, steps, "wrote a.txt")
        self.assertFalse(added)
        self.assertIn("99", reason)
        self.assertEqual(self.store.active(), [])

    def test_validated_write_accepts_real_evidence(self):
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")]
        lesson = {"id": "x1", "task_id": "t1",
                  "shape": "narration-pause", "text": "real",
                  "evidence_steps": [1],
                  "evidence_quotes": [
                      "plain-text reply; nudged to use tools/finish"],
                  "status": "unproven", "escalations": 0,
                  "created_at": 0, "updated_at": 0, "history": []}
        added, _ = self.store.add(
            lesson, steps,
            "plain-text reply; nudged to use tools/finish")
        self.assertTrue(added)
        self.assertEqual(len(self.store.active()), 1)

    def test_snapshot_block_empty_and_rendered(self):
        self.assertEqual(self.store.snapshot_block(), "")
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")]
        lesson = {"id": "x1", "task_id": "t1",
                  "shape": "narration-pause", "text": "real lesson",
                  "evidence_steps": [1],
                  "evidence_quotes": [
                      "plain-text reply; nudged to use tools/finish"],
                  "status": "unproven", "escalations": 0,
                  "created_at": 0, "updated_at": 0, "history": []}
        self.store.add(lesson, steps,
                       "plain-text reply; nudged to use tools/finish")
        block = self.store.snapshot_block()
        self.assertIn("Lessons from your own earlier tasks", block)
        self.assertIn("narration-pause", block)
        self.assertIn("t1", block)

    def test_snapshot_newest_rides_past_bloated_old(self):
        # A bloated escalated lesson (repeat history
        # appended on every escalation) must not crowd
        # newer lessons out of the snapshot: the block
        # orders escalated first, then unproven
        # newest-first, and truncates each line.
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")]
        bloated = {"id": "old", "task_id": "t-old",
                   "shape": "narration-pause",
                   "text": ("I narrated instead of calling a tool. "
                            + "It repeated. " * 60),
                   "evidence_steps": [1],
                   "evidence_quotes": [
                       "plain-text reply; nudged to use tools/finish"],
                   "status": "escalated", "escalations": 4,
                   "created_at": 1, "updated_at": 1, "history": []}
        self.store.add(bloated, steps,
                       "plain-text reply; nudged to use tools/finish")
        fresh = {"id": "new", "task_id": "study:lille-1.0.13",
                 "shape": "browser-denied",
                 "text": "Job-derived browser allowlist on the core path.",
                 "evidence_steps": [1],
                 "evidence_quotes": [
                     "plain-text reply; nudged to use tools/finish"],
                 "status": "unproven", "escalations": 0,
                 "created_at": 2, "updated_at": 2, "history": []}
        self.store.add(fresh, steps,
                       "plain-text reply; nudged to use tools/finish")
        block = self.store.snapshot_block()
        self.assertIn("study:lille-1.0.13", block)
        self.assertIn("browser-denied", block)
        self.assertLess(len(block), 2400)

    def test_deleted_lessons_never_ride(self):
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")]
        lesson = {"id": "x1", "task_id": "t1",
                  "shape": "narration-pause", "text": "real lesson",
                  "evidence_steps": [1],
                  "evidence_quotes": [
                      "plain-text reply; nudged to use tools/finish"],
                  "status": "unproven", "escalations": 0,
                  "created_at": 0, "updated_at": 0, "history": []}
        self.store.add(lesson, steps,
                       "plain-text reply; nudged to use tools/finish")
        self.store.transition(lesson, "deleted", "contradicted")
        self.assertEqual(self.store.snapshot_block(), "")
        self.assertEqual(self.store.active(), [])


class ClassifyTests(unittest.TestCase):
    def test_narration_pause_shape(self):
        steps = [step(n, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")
                 for n in (1, 2, 3)]
        shapes = L.detect_shapes(steps, "stopped", "")
        self.assertEqual([s for s, _, _ in shapes],
                         ["narration-pause"])

    def test_browser_denied_from_handler_error(self):
        steps = [step(1, "tool", "browser_open",
                      "url='https://en.wikipedia.org/wiki/Lagos'",
                      "error: domain 'en.wikipedia.org' is not in "
                      "this task's browser allowlist (none "
                      "authorised)")]
        shapes = L.detect_shapes(steps, "stopped", "")
        self.assertIn("browser-denied", [s for s, _, _ in shapes])

    def test_degenerate_from_rejection_verdict(self):
        steps = [step(1, "tool", "run_python", "",
                      "exit_code=0 stdout:\n2026-12-11"),
                 step(2, "finish-rejected", "finish", "",
                      "finish REJECTED: your finish is degenerate "
                      "— the summary carries none of the answer")]
        shapes = L.detect_shapes(steps, "stopped", "")
        self.assertIn("degenerate-finish", [s for s, _, _ in shapes])

    def test_success_exhibits_no_failure_shape(self):
        steps = [step(1, "tool", "write_file", "path='a.txt'",
                      "wrote a.txt")]
        self.assertEqual(L.detect_shapes(steps, "done", ""), [])

    def test_triggers_for_proof(self):
        # A completing run that narrated once before acting
        # carries the plain-text-no-call trigger.
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish"),
                 step(2, "tool", "write_file", "path='a.txt'",
                      "wrote a.txt")]
        triggers = L.compute_triggers(steps, "done", "")
        self.assertIn("plain-text-no-call", triggers)


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-lessons-")
        self.path = os.path.join(self.root, "lessons.json")
        self.store = L.LessonStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _narration_lesson(self, task_id="t1"):
        steps = [step(n, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")
                 for n in (1, 2, 3)]
        L.reflect(self.store, task_id, "write a file", steps,
                  "stopped", "")
        return [l for l in self.store.active()
                if l["shape"] == "narration-pause"][0]

    def test_same_shape_success_proves(self):
        # (v1.0.23, battery fix 7) One recovery is not
        # proof: the streak must reach PROOF_STREAK first.
        # A single same-shape success advances the streak
        # and proves nothing; three consecutive ones prove.
        lesson = self._narration_lesson()
        steps = [step(1, "text", "", "",
                      "plain-text reply; nudged to use tools/finish"),
                 step(2, "tool", "write_file", "path='a.txt'",
                      "wrote a.txt")]
        result = L.reflect(self.store, "t2", "write a file", steps,
                           "done", "wrote a.txt")
        self.assertNotIn(lesson["id"], result["proven"])
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["status"], "unproven")
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["clean_streak"], 1)
        L.reflect(self.store, "t3", "write a file", steps,
                  "done", "wrote a.txt")
        result = L.reflect(self.store, "t4", "write a file", steps,
                           "done", "wrote a.txt")
        self.assertIn(lesson["id"], result["proven"])
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["status"], "proven")

    def test_repeat_resets_clean_streak(self):
        # A repeat of the failure shape resets the streak:
        # two clean successes, then the shape again, then
        # the lesson needs a full fresh streak to prove.
        lesson = self._narration_lesson()
        good = [step(1, "text", "", "",
                     "plain-text reply; nudged to use tools/finish"),
                step(2, "tool", "write_file", "path='a.txt'",
                     "wrote a.txt")]
        L.reflect(self.store, "t2", "write a file", good,
                  "done", "wrote a.txt")
        L.reflect(self.store, "t3", "write a file", good,
                  "done", "wrote a.txt")
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["clean_streak"], 2)
        bad = [step(n, "text", "", "",
                    "plain-text reply; nudged to use tools/finish")
               for n in (1, 2, 3)]
        result = L.reflect(self.store, "t4", "write a file", bad,
                           "stopped", "")
        self.assertIn(lesson["id"], result["escalated"])
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["clean_streak"], 0)

    def test_escalated_lesson_needs_longer_streak(self):
        # An escalated lesson re-earns its proof over the
        # longer streak: PROOF_STREAK successes are not
        # enough after an escalation.
        lesson = self._narration_lesson()
        good = [step(1, "text", "", "",
                     "plain-text reply; nudged to use tools/finish"),
                step(2, "tool", "write_file", "path='a.txt'",
                     "wrote a.txt")]
        bad = [step(n, "text", "", "",
                    "plain-text reply; nudged to use tools/finish")
               for n in (1, 2, 3)]
        L.reflect(self.store, "t2", "write a file", bad,
                  "stopped", "")
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["status"], "escalated")
        for i in range(L.PROOF_STREAK):
            result = L.reflect(self.store, f"g{i}", "write a file",
                               good, "done", "wrote a.txt")
            self.assertNotIn(lesson["id"], result["proven"])
        for i in range(L.ESCALATED_PROOF_STREAK - L.PROOF_STREAK):
            result = L.reflect(self.store, f"h{i}", "write a file",
                               good, "done", "wrote a.txt")
        self.assertIn(lesson["id"], result["proven"])
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["status"], "proven")

    def test_proven_lesson_not_reproven_on_later_success(self):
        # An already-proven lesson earns nothing new from a
        # later same-shape success — no re-journalled proof.
        lesson = self._narration_lesson()
        good = [step(1, "text", "", "",
                     "plain-text reply; nudged to use tools/finish"),
                step(2, "tool", "write_file", "path='a.txt'",
                     "wrote a.txt")]
        for i in range(L.PROOF_STREAK):
            L.reflect(self.store, f"t{i}", "write a file", good,
                      "done", "wrote a.txt")
        self.assertEqual(
            [l for l in self.store.active()
             if l["id"] == lesson["id"]][0]["status"], "proven")
        doc = self.store.load()
        journal_before = len(doc["journal"])
        result = L.reflect(self.store, "t9", "write a file", good,
                           "done", "wrote a.txt")
        self.assertNotIn(lesson["id"], result["proven"])
        doc = self.store.load()
        self.assertEqual(len(doc["journal"]), journal_before)

    def test_repeat_failure_escalates_without_duplicate(self):
        lesson = self._narration_lesson()
        steps = [step(n, "text", "", "",
                      "plain-text reply; nudged to use tools/finish")
                 for n in (1, 2, 3)]
        result = L.reflect(self.store, "t2", "write a file", steps,
                           "stopped", "")
        self.assertIn(lesson["id"], result["escalated"])
        # One lesson per shape: the repeat escalates the
        # existing lesson instead of writing a second one.
        self.assertEqual(len(self.store.active()), 1)
        self.assertEqual(self.store.active()[0]["escalations"], 1)

    def test_contradicted_browser_lesson_is_deleted(self):
        # The lesson says the denial came from an EMPTY
        # allowlist. A repeat denial that NAMES authorised
        # domains contradicts the diagnosis: delete it.
        steps = [step(1, "tool", "browser_open",
                      "url='https://en.wikipedia.org/wiki/Lagos'",
                      "error: domain 'en.wikipedia.org' is not in "
                      "this task's browser allowlist (none "
                      "authorised)")]
        L.reflect(self.store, "t1", "open wikipedia", steps,
                  "stopped", "")
        lesson = [l for l in self.store.active()
                  if l["shape"] == "browser-denied"][0]
        repeat = [step(1, "sentinel-denied", "browser_open",
                       "url='https://evil.example.org/'",
                       "SENTINEL DENIED: domain 'evil.example.org' "
                       "is not in this task's browser allowlist "
                       "(en.wikipedia.org, wikipedia.org)")]
        result = L.reflect(self.store, "t2", "open wikipedia",
                           repeat, "stopped", "")
        self.assertIn(lesson["id"], result["deleted"])
        self.assertEqual(self.store.active(), [])


@unittest.skipUnless(all(os.path.isfile(p) for p in GRADES),
                     "graded battery reports not present")
class StudyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-lessons-")
        self.path = os.path.join(self.root, "lessons.json")
        self.store = L.LessonStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_study_writes_grounded_lessons(self):
        report = L.study_grades(self.store, GRADES)
        # 10 lessons from the three grades' fix lists; 4
        # items name no failure shape and are skipped, not
        # forced.
        self.assertEqual(len(report["written"]), 10)
        self.assertEqual(len(report["skipped"]), 4)
        doc = self.store.load()
        self.assertEqual(len(doc["lessons"]), 10)
        for lesson in doc["lessons"]:
            self.assertIn(lesson["shape"], L.FAILURE_SHAPES)
            # Every lesson cites a real grade file and a
            # real fix-list item in it.
            self.assertTrue(any(
                os.path.isfile(q.split(" fix-list item ")[0])
                for q in lesson["evidence_quotes"]))
            self.assertTrue(lesson["evidence_quotes"])
        # All seven failure shapes the taxonomy names are
        # covered except research-no-fields, which no graded
        # fix list had named before round 4.
        shapes = {l["shape"] for l in doc["lessons"]}
        self.assertIn("narration-pause", shapes)
        self.assertIn("browser-denied", shapes)
        self.assertIn("degenerate-finish", shapes)
        self.assertIn("route-waiting", shapes)
        # The lessons ride the snapshot.
        block = self.store.snapshot_block()
        self.assertIn("Lessons from your own earlier tasks", block)
        # A batch written inside one second still carries
        # its write order: each lesson's timestamp ticks
        # one second, so newest-first means something.
        stamps = [l["updated_at"] for l in doc["lessons"]]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(set(stamps)), len(stamps))

    def test_study_is_idempotent(self):
        L.study_grades(self.store, GRADES)
        report = L.study_grades(self.store, GRADES)
        self.assertEqual(report["written"], [])
        self.assertEqual(len(self.store.load()["lessons"]), 10)

    def test_study_reads_the_1_0_17_grade_fix_classes(self):
        # Class 8 (round 5): the 1.0.17 grade heads its fix
        # list "Fix classes for the next return build" — a
        # heading the old parser's keywords never matched,
        # so the whole grade studied to zero items and its
        # lessons never landed. The parser must read it.
        items, _rows = L._parse_grade(
            "/home/hatch/workspace/releases/lille-1.0.17/"
            "battery/GRADE.md")
        self.assertEqual(len(items), 9)
        titles = [i["title"] for i in items]
        self.assertIn("Pseudo-call loop", titles)
        self.assertIn("False-completion finish", titles)
        report = L.study_grades(self.store, [
            "/home/hatch/workspace/releases/lille-1.0.17/"
            "battery/GRADE.md"])
        cited = {w["grade"] for w in report["written"]}
        self.assertIn(
            "/home/hatch/workspace/releases/lille-1.0.17/"
            "battery/GRADE.md", cited)


if __name__ == "__main__":
    unittest.main()
