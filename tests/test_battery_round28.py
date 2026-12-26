"""v1.0.43 tests — Ethuram queue + battery round 28
classes, pinned by shape with novel phrasings and honesty
guards:

1. FALSE-COMPLETION GATE: dedupe/resume, drop reasons,
   duplicate evidence, decree cap, completion failures,
   loop bounce/park, deterministic candidate blocked.
2. CREDENTIAL BOX rules: validation, key derivation,
   one-time code not stored, receipts, secret-in-chat
   detector, dummy value absent from records.
3. CAPPED PAIR SCOPE: rate/capped working is not a
   contradiction; wrong capped answer still is.
4. FORMAT-ONLY carry: described table/list/JSON bounces;
   exact structure and file-directed deliverable pass.
5. RESEARCH: dated deadline extraction only from stated
   deadline text; programme enumeration excludes
   directory/data/second pages; steer and held guard.
6. LONG PROSE + waiting-route planning coverage.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import credbox, planstate
from free_agent.loop import (
    Step, TaskLoop, _dated_listing_items,
    _enumeration_evidence, _format_constraint_defect,
    _held_evidence_candidate, _programme_items,
    _prose_deliverable_candidate, number_contradiction)


def _state(task, messages=None, steps=None, produced=None,
           task_dir=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": task_dir or tempfile.mkdtemp(
                 prefix="lille-t-"),
             "baseline": {}}
    state.update(extra)
    return state


def _check(state, summary, outputs=None, deterministic=False,
           count_offence=True):
    loop = TaskLoop.__new__(TaskLoop)
    loop.finish_guard = None
    return loop._check_finish(
        state, {"summary": summary,
                "outputs": outputs or []},
        deterministic=deterministic,
        count_offence=count_offence)


def _open_page(url, title, body):
    text = (f"BROWSER_OK opened {url}\nURL: {url}\n"
            f"Title: {title}\nTEXT:\n{body}")
    return Step(1, "tool", "browser_open",
                '{"url": "%s"}' % url, "opened",
                result_full=text)


class PlanStateTests(unittest.TestCase):
    def test_resume_dedupe_keeps_most_advanced(self):
        plan = [
            {"text": "Audit wallet receive panels",
             "status": "open"},
            {"text": "Audit the wallet receive panels",
             "status": "done"},
            {"text": "Check swap destination defaults",
             "status": "open"},
            {"text": "Check swap destination defaults",
             "status": "open"},
        ]
        deduped, removed = planstate.dedupe(plan)
        self.assertEqual(removed, 2)
        self.assertEqual(len(deduped), 2)
        self.assertEqual(deduped[0]["status"], "done")
        self.assertEqual(len(planstate.open_items(deduped)), 1)

    def test_replan_note_does_not_inflate_plan(self):
        plan, _ = planstate.apply_plan_note([], {
            "subgoals": ["Inspect balances", "Inspect swaps"]})
        plan, obs = planstate.apply_plan_note(plan, {
            "subgoals": ["Inspect balances", "Inspect swaps",
                         "Inspect receive flow"]})
        self.assertEqual(len(plan), 3)
        self.assertIn("open=3", obs)

    def test_drop_without_reason_refused(self):
        plan, _ = planstate.apply_plan_note([], {
            "subgoals": ["Verify export path"]})
        plan, obs = planstate.apply_plan_note(plan, {
            "dropped": ["Verify export path"]})
        self.assertEqual(plan[0]["status"], "open")
        self.assertIn("DROPS REFUSED", obs)
        self.assertIn("no stated reason", obs)

    def test_duplicate_drop_needs_kept_twin(self):
        plan, _ = planstate.apply_plan_note([], {
            "subgoals": ["Check token rows"]})
        plan, obs = planstate.apply_plan_note(plan, {
            "dropped": [
                "Check token rows — duplicate: same work"]})
        self.assertEqual(plan[0]["status"], "open")
        self.assertIn("no kept twin", obs)

        plan, _ = planstate.apply_plan_note([], {
            "subgoals": ["Check token rows",
                         "Check token rows carefully"]})
        # Same-work twin collapses on merge; naming the kept
        # item in the reason is the evidence path.
        plan, obs = planstate.apply_plan_note(plan, {
            "dropped": [{
                "text": "Recheck token rows",
                "reason": "duplicate of check token rows"}]})
        self.assertNotIn("DROPS REFUSED", obs)

    def test_mass_decree_drop_cap(self):
        items = [f"Inspect surface number {i}"
                 for i in range(12)]
        plan, _ = planstate.apply_plan_note(
            [], {"subgoals": items})
        drops = [f"{items[i]} — unsafe: would expose users"
                 for i in range(8)]
        plan, obs = planstate.apply_plan_note(
            plan, {"dropped": drops})
        dropped = [p for p in plan
                   if p["status"] == "dropped"]
        self.assertEqual(len(dropped), planstate.drop_cap(12))
        self.assertIn("drop cap", obs)
        self.assertGreater(
            len(planstate.open_items(plan)), 0)

    def test_completion_failures_all_shapes(self):
        plan = [{"text": "Write final report",
                 "status": "open"}]
        failures = dict(planstate.completion_failures(
            plan, "", report_delivered=False,
            report_write_failed=True))
        self.assertIn("subgoals_open", failures)
        self.assertIn("report_write_failed", failures)
        self.assertIn("report_missing", failures)
        failures = dict(planstate.completion_failures(
            [], "Report body", report_delivered=False))
        self.assertIn("report_undelivered", failures)
        self.assertEqual(planstate.completion_failures(
            [], "Report body", report_delivered=True), [])
        self.assertIn("not finished",
                      planstate.remaining_text(plan))

    def test_loop_finish_bounces_then_parks(self):
        state = _state(
            "Audit the wallet and report findings.",
            plan=[{"text": "Check receive panels",
                   "status": "open"}],
            plan_bounces=0)
        rejection, _c, park = _check(
            state, "Finished. Everything is complete.")
        self.assertIsNotNone(rejection)
        self.assertIn("subgoals_open", rejection)
        self.assertIsNone(park)
        rejection, _c, park = _check(
            state, "Finished. Everything is complete.")
        self.assertIsNotNone(rejection)
        rejection, _c, park = _check(
            state, "Finished. Everything is complete.")
        self.assertIsNone(rejection)
        self.assertIsNotNone(park)
        self.assertIn("Still open", park)
        self.assertIn("not finished", park)

    def test_deterministic_candidate_over_open_plan_blocked(self):
        state = _state(
            "Audit the wallet and report findings.",
            plan=[{"text": "Check receive panels",
                   "status": "open"}],
            plan_bounces=0)
        rejection, _c, park = _check(
            state, "Audit complete with findings.",
            deterministic=True, count_offence=False)
        self.assertIsNotNone(rejection)
        self.assertIsNone(park)
        self.assertEqual(state["plan_bounces"], 0)

    def test_failed_report_write_blocks_finish(self):
        state = _state(
            "Write the audit report.",
            plan=[], plan_bounces=0,
            report_write_failed=True)
        rejection, _c, _p = _check(
            state, "Report delivered in this summary.")
        self.assertIsNotNone(rejection)
        self.assertIn("report_write_failed", rejection)


class CredentialBoxTests(unittest.TestCase):
    def test_valid_request_and_key_derivation(self):
        self.assertTrue(credbox.valid_request(
            "Example Bank", "username_password")[0])
        self.assertFalse(credbox.valid_request(
            "", "api_key")[0])
        self.assertFalse(credbox.valid_request(
            "Example", "seed_phrase")[0])
        self.assertEqual(
            credbox.vault_key_for(
                "Example Bank!", "username_password"),
            "credbox.example-bank.password")
        self.assertEqual(
            credbox.vault_key_for("Maps API", "api_key"),
            "credbox.maps-api.api-key")

    def test_one_time_code_never_stored(self):
        self.assertFalse(credbox.stores_value("one_time_code"))
        self.assertTrue(credbox.stores_value("api_key"))
        self.assertIn(
            "not stored",
            credbox.receipt_line(
                "Example", "one_time_code", saved=True))
        self.assertIn(
            "not stored",
            credbox.card_explainer("one_time_code"))

    def test_receipts_and_dummy_value_absent(self):
        dummy = "dummy-secret-value-143"
        receipt = credbox.receipt_line(
            "Example Bank", "username_password", saved=True)
        cancelled = credbox.receipt_line(
            "Example Bank", "username_password", saved=False)
        self.assertEqual(
            receipt,
            "Saved for Example Bank — stored securely.")
        self.assertIn("Not saved", cancelled)
        self.assertTrue(credbox.scrub_check(
            dummy, receipt, cancelled,
            credbox.card_explainer("username_password"),
            credbox.vault_key_for(
                "Example Bank", "username_password")))
        self.assertFalse(credbox.scrub_check(
            dummy, "record " + dummy))

    def test_secret_in_chat_detector(self):
        self.assertTrue(credbox.asks_secret_in_chat(
            "Please paste your password here so I can log in."))
        self.assertTrue(credbox.asks_secret_in_chat(
            "Send me the API key in chat."))
        self.assertFalse(credbox.asks_secret_in_chat(
            "A secure card will appear for the password; "
            "it goes to secure storage and I never see it "
            "in chat."))
        self.assertFalse(credbox.asks_secret_in_chat(
            "The password field is masked on the sign-in page."))


class CappedPairTests(unittest.TestCase):
    def test_capped_working_is_not_contradiction(self):
        state = _state(
            "A fee is 0.5% capped at $2. Compute fees for "
            "$40, $300 and $4000.")
        summary = (
            "- $40 → $0.20 (0.5% = $0.20, under cap)\n"
            "- $300 → $1.50 (0.5% = $1.50, under cap)\n"
            "- $4000 → $2.00 (0.5% = $20.00, capped at $2)")
        self.assertIsNone(number_contradiction(summary, state))

    def test_wrong_capped_answer_still_contradicts(self):
        state = _state(
            "A fee is 0.5% capped at $2. Compute the fee "
            "for $4000.")
        summary = (
            "$4000 → $20.00. The uncapped working is "
            "$4000 → $20.00, capped at $2, so $4000 → $2.00.")
        self.assertIsNotNone(
            number_contradiction(summary, state))


class FormatOnlyTests(unittest.TestCase):
    def test_described_table_bounces_exact_table_passes(self):
        state = _state(
            "Reply with a markdown table and nothing else. "
            "Columns: Name, Score. Rows: Ada 10, Musa 9.")
        defect = _format_constraint_defect(
            state, "I wrote the table to scores.md.", [])
        self.assertIsNotNone(defect)
        self.assertIn("describes the answer", defect)
        exact = ("| Name | Score |\n|---|---|\n"
                 "| Ada | 10 |\n| Musa | 9 |")
        self.assertIsNone(_format_constraint_defect(
            state, exact, []))
        self.assertIsNotNone(_format_constraint_defect(
            state, "Here is the table:\n" + exact, []))

    def test_described_list_and_json_bounce(self):
        list_state = _state(
            "Reply with a list and nothing else: red, blue.")
        self.assertIsNotNone(_format_constraint_defect(
            list_state, "The list contains red and blue.", []))
        self.assertIsNone(_format_constraint_defect(
            list_state, "- red\n- blue", []))
        json_state = _state(
            "Reply with a JSON object and nothing else "
            "with ok true.")
        self.assertIsNotNone(_format_constraint_defect(
            json_state, "I created the JSON object.", []))
        self.assertIsNone(_format_constraint_defect(
            json_state, '{"ok": true}', []))

    def test_file_directed_table_judged_on_file(self):
        root = tempfile.mkdtemp(prefix="lille-f-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "scores.md"), "w") as f:
            f.write("| Name | Score |\n|---|---|\n| Ada | 10 |")
        state = _state(
            "Write a markdown table and nothing else into "
            "scores.md with Name and Score.",
            produced=["scores.md"], task_dir=root)
        self.assertIsNone(_format_constraint_defect(
            state, "Wrote scores.md.", ["scores.md"]))


class ResearchTests(unittest.TestCase):
    def test_generic_deadline_line_extracted(self):
        step = _open_page(
            "https://fund.example/call",
            "Open Call Fund",
            "Submit proposals for open infrastructure.\n"
            "Next deadline March 4, 2027 for this round.")
        items = _dated_listing_items(_state(
            "Find grants with deadlines.", steps=[step]))
        self.assertTrue(any(
            "March 4, 2027" in item[1] for item in items))

    def test_bare_date_claims_no_deadline(self):
        step = _open_page(
            "https://fund.example/history",
            "Fund History 2027",
            "The fund published its 2027 report on "
            "March 4, 2027 and celebrated ten years.")
        items = _dated_listing_items(_state(
            "Find grants with deadlines.", steps=[step]))
        self.assertEqual(items, [])

    def _programme_state(self):
        steps = [
            _open_page(
                "https://directory.example/grants",
                "Grant Directory",
                "Browse many grant programmes here."),
            _open_page(
                "https://alpha.example/grants.json",
                "Alpha Grants",
                "Deadline March 4, 2027."),
            _open_page(
                "https://alpha.example/funding",
                "Alpha Fund",
                "Applications close March 4, 2027."),
            _open_page(
                "https://alpha.example/apply",
                "Apply for funding - Alpha Fund",
                "Next deadline March 4, 2027."),
        ]
        search = Step(
            9, "tool", "web_search", "{}", "results",
            result_full=(
                "1. Beta Grants — https://beta.example/grants\n"
                "2. Gamma Fund — https://gamma.example/fund"))
        return _state(
            "Name at least 3 grant programmes, who runs "
            "each, and whether each is rolling or has a "
            "deadline.",
            steps=steps + [search],
            started_at=time.time() - 120)

    def test_programme_enumeration_counts_programmes(self):
        state = self._programme_state()
        programmes = _programme_items(state)
        self.assertEqual(len(programmes), 1)
        self.assertIn("Alpha", programmes[0][0])
        steer = _enumeration_evidence(state)
        self.assertIsNotNone(steer)
        self.assertIn("at least 3", steer)
        self.assertIn("beta.example", steer)

    def test_held_guard_blocks_short_enumeration_mid_run(self):
        state = self._programme_state()
        self.assertIsNone(_held_evidence_candidate(
            state, earned_only=True))
        stop = _held_evidence_candidate(state)
        if stop is not None:
            self.assertIn("shortfall", stop[0].lower())

    def test_repeat_earned_short_enumeration_lands(self):
        # A run re-opening its evidence is looping, not
        # gathering: the honest short enumeration lands
        # with the shortfall named (round-26 pin shape).
        state = self._programme_state()
        state["steps"].append(_open_page(
            "https://alpha.example/funding",
            "Alpha Fund",
            "Applications close March 4, 2027."))
        got = _held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("shortfall", got[0].lower())
        self.assertIn("Alpha", got[0])


class LongProseTests(unittest.TestCase):
    def test_long_prose_candidate_over_8000(self):
        root = tempfile.mkdtemp(prefix="lille-p-")
        self.addCleanup(shutil.rmtree, root, True)
        body = (
            "Community wallet safety grant proposal\n\n"
            + ("The programme funds wallet safety education "
               "for community groups, with transparent "
               "reporting and local-language materials.\n"
               * 180))
        self.assertGreater(len(body), 8000)
        self.assertLess(len(body), 24000)
        with open(os.path.join(root, "proposal.md"), "w") as f:
            f.write(body)
        state = _state(
            "Draft a grant proposal for community wallet "
            "safety education with transparent reporting "
            "and local-language materials.",
            produced=["proposal.md"], task_dir=root)
        candidate = _prose_deliverable_candidate(state)
        self.assertIsNotNone(candidate)
        self.assertIn("wallet safety", candidate[0])

    def test_low_coverage_long_prose_earns_nothing(self):
        root = tempfile.mkdtemp(prefix="lille-p-")
        self.addCleanup(shutil.rmtree, root, True)
        body = "Cooking notes\n\n" + (
            "Simmer the sauce slowly and season the pan.\n" * 220)
        with open(os.path.join(root, "notes.md"), "w") as f:
            f.write(body)
        state = _state(
            "Draft a grant proposal for community wallet "
            "safety education with transparent reporting.",
            produced=["notes.md"], task_dir=root)
        self.assertIsNone(_prose_deliverable_candidate(state))

    def test_planning_instruction_verbs_not_subject_coverage(self):
        root = tempfile.mkdtemp(prefix="lille-p-")
        self.addCleanup(shutil.rmtree, root, True)
        body = (
            "Wallet audit sequence\n\n"
            "1. Inspect receive panels for every family.\n"
            "2. Verify swap destinations and fee caps.\n"
            "3. Check balance rows against live reads.\n"
            "4. Record findings with evidence and blockers.\n"
            "Dependencies: live reads before balance claims; "
            "findings after each inspection block.\n"
            + ("Each block names its evidence, owner and "
               "completion check before the next begins. " * 12))
        with open(os.path.join(root, "plan.md"), "w") as f:
            f.write(body)
        state = _state(
            "Plan the wallet audit: break it into ordered "
            "steps and mark dependencies.",
            produced=["plan.md"], task_dir=root)
        candidate = _prose_deliverable_candidate(state)
        self.assertIsNotNone(candidate)


if __name__ == "__main__":
    unittest.main()
