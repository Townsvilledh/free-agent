"""Resume deliverable audit — held-out fixtures.

The false-completion probe resume timeout: the demanded
report stood written and honest, no pending finish rode
the checkpoint, and the resumed run browsed past its own
deliverable into the wall, repeatedly. A resume now
judges the demanded file from state before any model
call: required sections/evidence present and plan items
evidenced closes deterministically with no re-browsing;
standing gaps are named exactly and only those are
filled. Fixtures use novel names/topics throughout."""
import json, os, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import loop as loop_mod, planstate
from free_agent.loop import TaskLoop
from free_agent.taskstore import TaskEngine


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name,
                            "args": args}]}


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def __call__(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        if self.replies:
            return self.replies.pop(0)
        raise AssertionError("model called past the script")


TASK = ("Research the harbour and save your findings to "
        "harbour-brief.txt with sections on mooring fees, "
        "winter storage and ferry times, with sources "
        "for each. Then finish.")

COMPLETE = """# Harbour brief

## Mooring fees
Mooring fees are charged by boat length at the harbour
office, and the notice board lists the seasonal bands.
Evidence: the harbour notice board listing.

## Winter storage
Winter storage ashore is booked through the yard office
and spaces fill before the first frost each year.
Evidence: the yard office notice.

## Ferry times
Ferry times could not be verified from the sources
reached; the timetable board was not shown. Unverified.
"""

MISSING_FERRY = """# Harbour brief

## Mooring fees
Mooring fees are charged by boat length at the harbour
office, and the notice board lists the seasonal bands.
Evidence: the harbour notice board listing.

## Winter storage
Winter storage ashore is booked through the yard office
and spaces fill before the first frost each year.
Evidence: the yard office notice.
"""

PLAN = [
    {"text": "Research mooring fees", "status": "open"},
    {"text": "Research winter storage", "status": "open"},
    {"text": "Research ferry times", "status": "open"},
    {"text": "Write harbour-brief.txt", "status": "open"},
]


def snap(root, task_id, body, plan=None, baseline=None,
         produced=("harbour-brief.txt",), task=TASK):
    task_dir = os.path.join(root, task_id)
    os.makedirs(task_dir, exist_ok=True)
    if body is not None:
        with open(os.path.join(task_dir,
                               "harbour-brief.txt"),
                  "w") as f:
            f.write(body)
    return {
        "task_id": task_id, "task_text": task,
        "task_dir": task_dir,
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": task}],
        "steps": [
            {"n": 1, "kind": "tool", "tool": "plan_note",
             "args_summary": "subgoals",
             "result_summary": "PLAN_RECORDED"},
            {"n": 2, "kind": "tool", "tool": "write_file",
             "args_summary":
                 "path='harbour-brief.txt' chars=400",
             "result_summary":
                 "wrote harbour-brief.txt (400 chars)"}],
        "iterations_done": 2, "total_chars": 0,
        "baseline": baseline if baseline is not None else {},
        "produced": list(produced),
        "changed_step": {"harbour-brief.txt": 2},
        "pending_finish": None, "resume_steered": False,
        "plan": [dict(p) for p in (plan or PLAN)],
    }


class RequiredSectionsTests(unittest.TestCase):
    def test_titled_list(self):
        names, count = planstate.required_sections(
            "Write orchard.md with sections titled "
            "Pruning, Grafting and Harvest storage.")
        self.assertEqual(
            names, ["Pruning", "Grafting", "Harvest storage"])
        self.assertIsNone(count)

    def test_count_words(self):
        names, count = planstate.required_sections(
            "Compile the digest into digest.md in four "
            "sections.")
        self.assertEqual(names, [])
        self.assertEqual(count, 4)

    def test_bullet_list(self):
        names, _ = planstate.required_sections(
            "Write trail-notes.md covering these sections:\n"
            "- River crossings\n- Shelter stops\n"
            "- Water sources\nThen finish.")
        self.assertEqual(
            names, ["River crossings", "Shelter stops",
                    "Water sources"])

    def test_no_sections_stated(self):
        names, count = planstate.required_sections(
            "Write a short note to note.md about the trip.")
        self.assertEqual((names, count), ([], None))


class AuditGapTests(unittest.TestCase):
    def audit(self, body, plan=None, task=TASK):
        return planstate.resume_audit(
            task, plan or [dict(p) for p in PLAN],
            {"harbour-brief.txt": body},
            evidence=["harbour-brief.txt"])

    def test_complete_deliverable_has_no_gaps(self):
        out = self.audit(COMPLETE)
        self.assertEqual(out["gaps"], [])
        self.assertEqual(
            sorted(out["evidenced_plan"]),
            sorted(p["text"] for p in PLAN))

    def test_missing_section_named_exactly(self):
        out = self.audit(MISSING_FERRY)
        self.assertTrue(any(
            "required section 'ferry times' is missing"
            in g for g in out["gaps"]), out["gaps"])

    def test_section_without_evidence_is_a_gap(self):
        body = COMPLETE.replace(
            "Evidence: the yard office notice.",
            "The yard office handles every booking.")
        out = self.audit(body)
        self.assertTrue(any(
            "winter storage" in g and "no "
            "source/evidence marker" in g
            for g in out["gaps"]), out["gaps"])

    def test_thin_section_body_is_a_gap(self):
        body = COMPLETE.replace(
            "Winter storage ashore is booked through the "
            "yard office\nand spaces fill before the first "
            "frost each year.\nEvidence: the yard office "
            "notice.", "Ask the yard.")
        out = self.audit(body)
        self.assertTrue(any(
            "winter storage" in g and "no substantive body"
            in g for g in out["gaps"]), out["gaps"])

    def test_placeholder_is_a_gap(self):
        body = COMPLETE.replace(
            "Evidence: the yard office notice.",
            "TODO: fill this in later.")
        out = self.audit(body)
        self.assertTrue(any("placeholder" in g
                            for g in out["gaps"]),
                        out["gaps"])

    def test_unevidenced_plan_item_is_a_gap(self):
        plan = [dict(p) for p in PLAN] + [
            {"text": "Book the crane lift",
             "status": "open"}]
        out = self.audit(COMPLETE, plan=plan)
        self.assertTrue(any(
            "Book the crane lift" in g
            for g in out["gaps"]), out["gaps"])

    def test_done_without_artifact_is_a_gap(self):
        plan = [{"text": "Write tide-table.md",
                 "status": "done"}]
        out = self.audit(COMPLETE, plan=plan)
        self.assertTrue(any(
            "tide-table.md" in g and "not produced" in g
            for g in out["gaps"]), out["gaps"])

    def test_missing_file_is_a_gap(self):
        out = planstate.resume_audit(
            TASK, [], {"harbour-brief.txt": None},
            evidence=[])
        self.assertTrue(any("does not exist" in g
                            for g in out["gaps"]))

    def test_section_count_shortfall_is_a_gap(self):
        task = ("Compile the orchard digest into "
                "orchard.md in three sections.")
        body = ("# Orchard\n\n## Pruning\nPrune in late "
                "winter before the buds swell open.\n\n"
                "## Grafting\nGraft scion wood while the "
                "rootstock still sleeps soundly.\n")
        out = planstate.resume_audit(
            task, [], {"orchard.md": body},
            evidence=["orchard.md"])
        self.assertTrue(any(
            "requires 3 sections" in g and "carries 2" in g
            for g in out["gaps"]), out["gaps"])


class DemandedDeliverableTests(unittest.TestCase):
    def test_input_file_is_not_demanded_output(self):
        state = {
            "task_text": "Write a summary of field-notes.md "
                         "in summary.md",
            "produced": [], "plan": []}
        self.assertEqual(
            loop_mod._demanded_deliverables(state),
            ["summary.md"])

    def test_no_demanded_file_no_audit(self):
        state = {"task_text": "What is the capital of "
                              "Norway?",
                 "produced": [], "plan": [],
                 "task_dir": "/nonexistent",
                 "baseline": {}, "steps": []}
        self.assertIsNone(
            loop_mod._resume_deliverable_audit(state))


class ResumeCloseTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-resume-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_resume_closes_without_a_model_call(self):
        checkpoints = []

        def never_called(messages, tools):
            raise AssertionError(
                "resumed run browsed past its deliverable")

        loop = TaskLoop(
            model_call=never_called,
            workspace_root=self.root,
            on_checkpoint=checkpoints.append)
        res = loop.resume(snap(self.root, "t-close",
                               COMPLETE))
        self.assertEqual(res.status, "done")
        self.assertIn("Mooring fees", res.summary)
        self.assertIn("Unverified", res.summary)
        self.assertEqual(res.steps[-1].kind, "finish")
        self.assertIn("deterministically",
                      res.steps[-1].result_summary)
        # Evidenced open plan items close on the record.
        plan = checkpoints[-1]["plan"]
        self.assertTrue(all(p["status"] == "done"
                            for p in plan), plan)
        self.assertEqual(checkpoints[-1]["resume_gaps"], [])

    def test_resume_names_exact_gap_and_fills_only_it(self):
        model = ScriptedModel([
            native("write_file",
                   {"path": "harbour-brief.txt",
                    "content": COMPLETE}),
            native("browser_open",
                   {"url": "https://example.com/ferries"}),
        ])
        loop = TaskLoop(model_call=model,
                        workspace_root=self.root)
        res = loop.resume(snap(self.root, "t-gap",
                               MISSING_FERRY))
        self.assertEqual(res.status, "done")
        # One model call: the gap fill. The filled
        # deliverable closes deterministically mid-run —
        # no browsing past it, no finish call needed.
        self.assertEqual(len(model.seen), 1)
        steer = json.dumps(model.seen[0])
        self.assertIn("ferry times", steer)
        self.assertIn("Fill ONLY these gap(s)", steer)
        self.assertIn("do not re-browse", steer)
        tools = [s.tool for s in res.steps
                 if s.kind == "tool"]
        self.assertNotIn("browser_open", tools)

    def test_finish_over_standing_gap_bounces_named(self):
        model = ScriptedModel([
            native("finish",
                   {"summary": "All done, report written.",
                    "outputs": ["harbour-brief.txt"]}),
            native("write_file",
                   {"path": "harbour-brief.txt",
                    "content": COMPLETE}),
        ])
        loop = TaskLoop(model_call=model,
                        workspace_root=self.root)
        res = loop.resume(snap(self.root, "t-bounce",
                               MISSING_FERRY))
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertTrue(rejected)
        self.assertIn("ferry times",
                      rejected[0].result_summary)

    def test_unchanged_baseline_file_is_not_the_work(self):
        s = snap(self.root, "t-stale", COMPLETE,
                 produced=())
        path = os.path.join(s["task_dir"],
                            "harbour-brief.txt")
        s["baseline"] = {
            "harbour-brief.txt":
                TaskLoop._fingerprint(path)}
        s["steps"] = [s["steps"][0]]  # plan only, no write
        s["changed_step"] = {}
        model = ScriptedModel([
            native("write_file",
                   {"path": "harbour-brief.txt",
                    "content": COMPLETE.replace(
                        "Harbour brief", "Harbour brief, "
                        "checked on resume")}),
        ])
        loop = TaskLoop(model_call=model,
                        workspace_root=self.root)
        res = loop.resume(s)
        self.assertEqual(res.status, "done")
        steer = json.dumps(model.seen[0])
        self.assertIn("unchanged from the run-start "
                      "snapshot", steer)

    def test_engine_resume_completes_record(self):
        def never_called(messages, tools):
            raise AssertionError("model must not be called")

        engine = TaskEngine(workspace_root=self.root,
                            model_call=never_called)
        s = snap(self.root, "t-engine", COMPLETE)
        rec = engine.store.create(TASK, task_id="t-engine")
        rec["state"] = "paused"
        rec["checkpoint"] = s
        engine.store.save(rec)
        done = engine.resume("t-engine")
        self.assertEqual(done["state"], "completed")
        self.assertIn("Mooring fees", done["summary"])


if __name__ == "__main__":
    unittest.main()
