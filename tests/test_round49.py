"""Round-49 held-out tests (v1.0.63, round-48
classes): deterministic dated close grounded by its
own API evidence, prose deliverables exempt from the
technical-echo gate, short-form writing and status-
answer finish economy, phone-defect five keep-list.
Held-out phrasings throughout — no battery text."""
import unittest

from free_agent import apifacts
from free_agent.loop import (
    TaskLoop, _claim_audit_task,
    _generic_filler_defect, _route_finish_defect,
    _short_form_writing_task, _status_answer_ready,
    _technical_echo_defect, ungrounded_urls,
    unsourced_items)


class ApiEvidenceUrlGroundingTest(unittest.TestCase):
    def test_api_evidence_grounds_its_own_hosts(self):
        summary = (
            "- Zeta Cup — deadline 28 March 2027 "
            "https://listings.example.org/online")
        evidence = [
            "Zeta Cup Mar 12-28, 2027 "
            "https://listings.example.org/online "
            "2027-03-28"]
        self.assertEqual(
            ungrounded_urls(summary, [], evidence), [])

    def test_invented_host_still_bounces(self):
        summary = "See https://invented.example.net/x"
        evidence = ["https://listings.example.org/"]
        self.assertEqual(
            ungrounded_urls(summary, [], evidence),
            ["https://invented.example.net/x"])

    def test_no_evidence_still_bounces(self):
        self.assertTrue(ungrounded_urls(
            "See https://nowhere.example.org/", []))

    def test_api_evidence_grounds_listed_items(self):
        summary = (
            "- Zeta Cup — deadline 28 March 2027 "
            "https://listings.example.org/online\n"
            "- Eta Jam — deadline 02 April 2027 "
            "https://listings.example.org/online")
        state = {
            "task_text": "Find hackathons open now "
                         "online with deadlines",
            "messages": [], "steps": [],
            "api_evidence": [
                "Zeta Cup Mar 12-28, 2027 "
                "https://listings.example.org/online",
                "Eta Jam Apr 01-02, 2027 "
                "https://listings.example.org/online"]}
        self.assertEqual(
            unsourced_items(summary, state), [])

    def test_status_word_is_not_a_title(self):
        import datetime
        body = (
            "<div>Upcoming</div>"
            "<div>Dec 17-19, 2027 · Online</div>"
            "<div>Zeta Real Cup Upcoming</div>"
            "<div>Dec 20-22, 2027 · Online</div>")
        items = apifacts.parse_dated_listing(
            body, datetime.date(2027, 12, 1))
        titles = [t for _d, _s, t, _p in items]
        self.assertNotIn("Upcoming", titles)
        self.assertIn("Zeta Real Cup", titles)


class ProseDeliverableGateTest(unittest.TestCase):
    def _defect(self, task, summary):
        return _technical_echo_defect(
            {"task_text": task, "steps": []}, summary)

    def test_planning_with_technical_words_lands(self):
        self.assertIsNone(self._defect(
            "I have two days to prepare a demo video, "
            "README and final build. Make a day-by-day "
            "plan.",
            "Day 1: build first. Day 2: record."))

    def test_claim_audit_lands(self):
        self.assertTrue(_claim_audit_task(
            "Evaluate this claim: a quick check means "
            "the app is guaranteed safe. Answer plainly."))
        self.assertIsNone(self._defect(
            "Evaluate this claim: a quick check means "
            "the app is guaranteed safe. Answer plainly.",
            "That claim is false; a quick check is "
            "weak evidence, never a guarantee."))

    def test_claim_audit_with_file_keeps_gate(self):
        self.assertFalse(_claim_audit_task(
            "Audit this claim and save the report to "
            "audit.md"))

    def test_short_form_lands(self):
        self.assertTrue(_short_form_writing_task(
            "Compose a caption announcing our bakery "
            "now takes card payments, max 200 "
            "characters"))
        self.assertTrue(_short_form_writing_task(
            "Rewrite this into one clear sentence: "
            "\"we sells shoes good\""))

    def test_short_form_exclusions(self):
        self.assertFalse(_short_form_writing_task(
            "Draft a post about today's Bitcoin price "
            "and check two sources"))
        self.assertFalse(_short_form_writing_task(
            "Write a post and save it to post.md"))
        self.assertFalse(_short_form_writing_task(
            "Draft an essay about coastal trade"))

    def test_real_technical_echo_still_bounces(self):
        self.assertIsNotNone(self._defect(
            "Write a Python script that parses the "
            "CSV and run it",
            "Here is my plan: first you should write "
            "a script that parses the CSV, then run it."))


class _Step:
    def __init__(self, kind, tool):
        self.kind = kind
        self.tool = tool


class StatusEconomyTest(unittest.TestCase):
    def test_named_status_run_is_ready(self):
        state = {
            "task_text": "Explain your voice notes. "
                         "Use your voice_status tool.",
            "steps": [_Step("tool", "voice_status")]}
        self.assertEqual(
            _status_answer_ready(state),
            ["voice_status"])

    def test_two_named_tools_wait_for_both(self):
        state = {
            "task_text": "Explain rendering and the "
                         "engine. Use your "
                         "transcript_status tool and "
                         "your private_mode_status tool.",
            "steps": [_Step("tool",
                            "transcript_status")]}
        self.assertIsNone(_status_answer_ready(state))
        state["steps"].append(
            _Step("tool", "private_mode_status"))
        self.assertEqual(
            len(_status_answer_ready(state)), 2)

    def test_send_demand_never_locks(self):
        state = {
            "task_text": "Explain and send a summary. "
                         "Use your voice_status tool.",
            "steps": [_Step("tool", "voice_status")]}
        self.assertIsNone(_status_answer_ready(state))

    def test_steer_fires_finish_only_once(self):
        tl = TaskLoop.__new__(TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        state = {
            "task_text": "Explain your manifest. Use "
                         "your manifest_status tool.",
            "steps": [_Step("tool",
                            "manifest_status")],
            "generic_steered": False}
        msgs = []
        tl._maybe_open_ended_steer(state, msgs)
        self.assertTrue(tl._finish_only)
        self.assertEqual(len(msgs), 1)
        self.assertIn("carrying the answer itself",
                      msgs[0]["content"])
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(len(msgs), 1)

    def test_writing_steer_fires_pre_loop(self):
        tl = TaskLoop.__new__(TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        state = {
            "task_text": "Draft one post announcing "
                         "a wallet app now supports "
                         "instant transfers, max 280 "
                         "characters, one hashtag.",
            "steps": [], "generic_steered": False}
        msgs = []
        tl._maybe_open_ended_steer(state, msgs)
        self.assertTrue(tl._finish_only)
        self.assertIn("name Fluid",
                      msgs[0]["content"])
        self.assertIn("character count",
                      msgs[0]["content"])


    def test_claim_audit_steer_fires_pre_loop(self):
        tl = TaskLoop.__new__(TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        state = {
            "task_text": "Evaluate this claim: a "
                         "quick check means the app "
                         "is guaranteed safe. Answer "
                         "plainly.",
            "steps": [], "generic_steered": False}
        msgs = []
        tl._maybe_open_ended_steer(state, msgs)
        self.assertTrue(tl._finish_only)
        self.assertIn("never call anything "
                      "guaranteed secure",
                      msgs[0]["content"])


class PhoneFiveKeepListTest(unittest.TestCase):
    """Keep-list audit pins: route bounds, technical
    echo, first-principles generic. Copy/multitask
    pinned Android-side in Lille163Test."""

    def test_route_defect_still_bounces(self):
        st = {"task_text":
              "My message sat on thinking for ages "
              "with no reply. Explain the bounds. "
              "Use your route status tool.",
              "steps": []}
        self.assertIsNotNone(
            _route_finish_defect(
                st, "Sorry about that, try again."))

    def test_surface_only_still_bounces(self):
        st = {"task_text":
              "Design a system for my bakery with "
              "two ovens and morning queues, "
              "budget fixed, no new staff",
              "steps": []}
        filler = ("Open early. Bake in batches. "
                  "Serve customers quickly. Keep "
                  "the counter clean. " * 8)
        self.assertIsNotNone(
            _generic_filler_defect(st, filler))


if __name__ == "__main__":
    unittest.main()
