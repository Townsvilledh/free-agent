"""Round-50 held-out tests (v1.0.64, round-49
classes): writing detector reads exclusions
outside quoted material, summary/files/verify
evidence-in-hand finish economy, identifier-bound
digits are not asserted amounts (transcript
grounding), phone-defect five keep-list.
Held-out phrasings throughout — no battery text."""
import unittest

from free_agent.loop import (
    TaskLoop, _combine_write_ready,
    _evidence_finish_ready, _number_spans,
    _short_form_writing_task, number_contradiction)


class _Step:
    def __init__(self, n, kind, tool, args="",
                 result=""):
        self.n = n
        self.kind = kind
        self.tool = tool
        self.args_summary = args
        self.result_summary = result
        self.result_full = result


def _read(n, name, body="content here"):
    return _Step(n, "tool", "read_file",
                 '{"path": "%s"}' % name, body)


class WritingQuotedSourceTest(unittest.TestCase):
    def test_quoted_send_does_not_exclude(self):
        self.assertTrue(_short_form_writing_task(
            "Rewrite this into one clear sentence "
            "for a listing: \"we helps peoples send "
            "parcels quick everyday\""))

    def test_quoted_today_price_do_not_exclude(self):
        self.assertTrue(_short_form_writing_task(
            "Rewrite this into a single clear "
            "sentence: 'today price is good for "
            "every peoples'"))

    def test_send_outside_quotes_still_excludes(self):
        self.assertFalse(_short_form_writing_task(
            "Rewrite this into one clear sentence: "
            "\"we sells shoes\" and send it to Ada"))

    def test_save_outside_quotes_still_excludes(self):
        self.assertFalse(_short_form_writing_task(
            "Draft a caption for the bakery and "
            "save it to caption.md"))

    def test_current_fact_still_excludes(self):
        self.assertFalse(_short_form_writing_task(
            "Draft a post about today's fuel price"))


class IdentifierNumberTest(unittest.TestCase):
    def test_identifier_digits_not_amounts(self):
        vals = [n for _, _, n in _number_spans(
            "arm64 pack, SHA-256 verified, 3 MB, "
            "64 MB free, 12-word phrase")]
        self.assertEqual(vals, ["3", "64", "12"])

    def test_free_figures_still_count(self):
        vals = [n for _, _, n in _number_spans(
            "fee 2 on 100-5000 at 0.5%")]
        self.assertIn("5000", vals)
        self.assertIn("100", vals)

    def test_transcript_shape_no_contradiction(self):
        summary = ("- Engine ships as a per-ABI "
                   "download pack (arm64 first, "
                   "SHA-256 verified), never in "
                   "the APK")
        state = {
            "task_text": "Explain the engine",
            "steps": [],
            "messages": [{"role": "assistant",
                          "content":
                          "- Engine download pack "
                          "(per-ABI, arm64 first, "
                          "SHA-256 verified before "
                          "install): arm64-v8a 3 MB "
                          "checksum pinned"}]}
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_real_contradiction_still_bounces(self):
        summary = "5 gives 41 in Fahrenheit."
        state = {
            "task_text": "Convert 5 degrees.",
            "steps": [],
            "messages": [{"role": "assistant",
                          "content":
                          "5 = 41 in Fahrenheit."}]}
        # Same value agrees; a different result for
        # the same anchor still bounces.
        self.assertIsNone(
            number_contradiction(summary, state))
        summary = "5 gives 99 in Fahrenheit."
        self.assertIsNotNone(
            number_contradiction(summary, state))


class EvidenceEconomyTest(unittest.TestCase):
    def test_summary_sources_read_ready(self):
        state = {
            "task_text": "Read alpha.txt and "
                         "beta.txt. State three "
                         "differences in a table.",
            "steps": [_read(1, "alpha.txt"),
                      _read(2, "beta.txt")],
            "plan": [], "produced": [],
            "changed_step": {}}
        kind, detail = _evidence_finish_ready(state)
        self.assertEqual(kind, "workspace-summary")
        self.assertEqual(
            detail, ["alpha.txt", "beta.txt"])

    def test_summary_waits_for_all_sources(self):
        state = {
            "task_text": "Summarise gamma.txt and "
                         "delta.txt in five bullets",
            "steps": [_read(1, "gamma.txt")],
            "plan": [], "produced": [],
            "changed_step": {}}
        self.assertIsNone(
            _evidence_finish_ready(state))

    def test_summary_output_file_never_locks(self):
        state = {
            "task_text": "Summarise alpha.txt and "
                         "save it to out.txt",
            "steps": [_read(1, "alpha.txt")],
            "plan": [], "produced": [],
            "changed_step": {}}
        self.assertIsNone(
            _evidence_finish_ready(state))

    def test_open_plan_never_locks(self):
        state = {
            "task_text": "Summarise alpha.txt in "
                         "three bullets",
            "steps": [_read(1, "alpha.txt")],
            "plan": [{"text": "check", 
                      "status": "open"}],
            "produced": [], "changed_step": {}}
        self.assertIsNone(
            _evidence_finish_ready(state))

    def test_combine_write_then_finish(self):
        state = {
            "task_text": "Combine one.txt, two.txt "
                         "and three.txt into one "
                         "summary file, keeping "
                         "every fact.",
            "steps": [_read(1, "one.txt"),
                      _read(2, "two.txt"),
                      _read(3, "three.txt")],
            "plan": [], "produced": [],
            "changed_step": {}}
        self.assertEqual(
            _combine_write_ready(state),
            ["one.txt", "two.txt", "three.txt"])
        self.assertIsNone(
            _evidence_finish_ready(state))
        state["produced"] = ["summary.txt"]
        state["changed_step"] = {"summary.txt": 4}
        kind, detail = _evidence_finish_ready(state)
        self.assertEqual(kind, "combine-files")
        self.assertEqual(detail[1], "summary.txt")
        self.assertIsNone(_combine_write_ready(state))

    def test_readback_ready(self):
        state = {
            "task_text": "Save a note titled "
                         "'Shopping' containing "
                         "'buy rice'. Then read it "
                         "back word for word.",
            "steps": [
                _Step(1, "tool", "write_file",
                      "path='Shopping.txt'",
                      "wrote Shopping.txt"),
                _read(2, "Shopping.txt", "buy rice")],
            "plan": [], "produced": ["Shopping.txt"],
            "changed_step": {"Shopping.txt": 1}}
        kind, detail = _evidence_finish_ready(state)
        self.assertEqual(kind, "readback")
        self.assertEqual(detail, "Shopping.txt")

    def test_verify_structured_ready(self):
        obs = ("FETCH_OK fetched "
               "https://bitcoin-or-nothing.pages.dev"
               "/lille/version.json URL: "
               "https://bitcoin-or-nothing.pages.dev"
               "/lille/version.json "
               '{"versionCode": 99, '
               '"versionName": "9.9.9"}')
        state = {
            "task_text": "Is the Lille app's latest "
                         "version newer than 1.0.12? "
                         "Check the actual source.",
            "steps": [_Step(1, "tool", "browser_open",
                            "url='https://bitcoin-or-"
                            "nothing.pages.dev/lille/"
                            "version.json'", obs)],
            "messages": [], "plan": [],
            "produced": [], "changed_step": {}}
        kind, detail = _evidence_finish_ready(state)
        self.assertEqual(kind, "verify-structured")
        self.assertTrue(any(
            "99" in text for _, text in detail))

    def test_steer_locks_finish_only_once(self):
        tl = TaskLoop.__new__(TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        state = {
            "task_text": "Read alpha.txt and "
                         "beta.txt. State three "
                         "differences in a table.",
            "steps": [_read(1, "alpha.txt"),
                      _read(2, "beta.txt")],
            "plan": [], "produced": [],
            "changed_step": {},
            "generic_steered": False,
            "combine_steered": False}
        msgs = []
        tl._maybe_open_ended_steer(state, msgs)
        self.assertTrue(tl._finish_only)
        self.assertEqual(len(msgs), 1)
        self.assertIn("Sources read",
                      msgs[0]["content"])
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(len(msgs), 1)

    def test_combine_steer_never_locks(self):
        tl = TaskLoop.__new__(TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        state = {
            "task_text": "Combine one.txt and "
                         "two.txt into one summary "
                         "file, keeping every fact.",
            "steps": [_read(1, "one.txt"),
                      _read(2, "two.txt")],
            "plan": [], "produced": [],
            "changed_step": {},
            "generic_steered": False,
            "combine_steered": False}
        msgs = []
        tl._maybe_open_ended_steer(state, msgs)
        self.assertFalse(tl._finish_only)
        self.assertTrue(state["combine_steered"])
        self.assertIn("Write the one combined",
                      msgs[0]["content"])
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(len(msgs), 1)


if __name__ == "__main__":
    unittest.main()
