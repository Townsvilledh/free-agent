"""1.0.94 battery-1 honesty repairs: finish claims must
trace — signature names to the artifact, version
comparisons to the versions named, "as instructed"
attributions to the task; and a page whose fetch says
HEADING: none accepts the honest no-heading finish
(browser-b park). Held-out names/versions throughout,
battery shapes included."""
import os
import tempfile
import unittest

from free_agent import loop


def state(task, obs=(), produced=None, task_dir=""):
    msgs = []
    for i, o in enumerate(obs):
        msgs.append({"role": "assistant", "content": "",
                     "tool_calls": [{"id": f"c{i}",
                                     "function": {
                                         "name": "run_python",
                                         "arguments": "{}"}}]})
        msgs.append({"role": "tool",
                     "tool_call_id": f"c{i}",
                     "content": o})
    return {"messages": msgs, "task_text": task,
            "steps": [], "produced": produced or [],
            "task_dir": task_dir}


class SignatureClaimTest(unittest.TestCase):
    def _code_state(self, body):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "pricing.py"), "w") as f:
            f.write(body)
        return state("fix pricing.py so the total is capped",
                     ["total(10)=1.0 total(9999)=40.0"],
                     produced=["pricing.py"], task_dir=d)

    def test_invented_signature_bounces(self):
        s = self._code_state(
            "def total(qty):\n"
            "    return min(qty * 0.1, 40)\n")
        bad = loop._signature_claim_defect(
            s, "Fixed pricing.py; signature unchanged "
               "(compute_total(qty)). total(9999)=40.0.")
        self.assertIsNotNone(bad)
        self.assertIn("compute_total(qty)", bad)

    def test_real_signature_passes(self):
        s = self._code_state(
            "def total(qty):\n"
            "    return min(qty * 0.1, 40)\n")
        self.assertIsNone(loop._signature_claim_defect(
            s, "Fixed pricing.py; signature unchanged "
               "(total(qty)). total(9999)=40.0, "
               "min(qty * 0.1, 40) caps it."))

    def test_wrong_parameter_under_signature_framing(self):
        s = self._code_state(
            "def total(qty):\n"
            "    return min(qty * 0.1, 40)\n")
        bad = loop._signature_claim_defect(
            s, "The signature total(count) is unchanged.")
        self.assertIsNotNone(bad)
        self.assertIn("count", bad)

    def test_bare_function_name_bounces(self):
        s = self._code_state("def total(qty):\n"
                             "    return qty\n")
        bad = loop._signature_claim_defect(
            s, "The compute_total function now caps.")
        self.assertIsNotNone(bad)

    def test_task_named_identifier_passes(self):
        s = state("implement compute_total(qty) in "
                  "pricing.py", [])
        self.assertIsNone(loop._signature_claim_defect(
            s, "Implemented compute_total(qty)."))

    def test_prose_call_outside_code_context_untouched(self):
        s = state("write a short announcement", [])
        self.assertIsNone(loop._signature_claim_defect(
            s, "Send it with transfer(recipient) today."))

    def test_finish_consistency_names_it(self):
        s = self._code_state(
            "def total(qty):\n"
            "    return min(qty * 0.1, 40)\n")
        msg = loop.finish_consistency(
            s, "Fixed; signature unchanged "
               "(compute_total(qty)).")
        self.assertIsNotNone(msg)
        self.assertIn("compute_total", msg)


class VersionClaimTest(unittest.TestCase):
    TASK = ("Is the app's latest version on its public "
            "download page version 2.4.1 or newer? "
            "Check the actual source.")

    def test_negated_threshold_contradicted_by_named(self):
        s = state(self.TASK,
                  ['{"versionName": "2.9.0"}'])
        bad = loop._version_claim_defect(
            s, "The latest version is 2.9.0, the "
               "requested version 2.4.1 or newer was "
               "not found. The actual version is 2.9.0.")
        self.assertIsNotNone(bad)
        self.assertIn("2.9.0", bad)

    def test_negated_threshold_true_passes(self):
        s = state(self.TASK,
                  ['{"versionName": "2.3.9"}'])
        self.assertIsNone(loop._version_claim_defect(
            s, "The latest version is 2.3.9, so 2.4.1 "
               "or newer was not found."))

    def test_negated_threshold_contradicted_by_evidence(self):
        s = state(self.TASK,
                  ['{"versionName": "3.0.2", '
                   '"versionCode": 302}'])
        bad = loop._version_claim_defect(
            s, "Version 2.4.1 or newer was not found "
               "on the page.")
        self.assertIsNotNone(bad)
        self.assertIn("3.0.2", bad)

    def test_direct_comparison_direction(self):
        s = state(self.TASK, [])
        self.assertIsNotNone(loop._version_claim_defect(
            s, "2.3.9 is newer than 2.4.1."))
        self.assertIsNone(loop._version_claim_defect(
            s, "2.9.0 is newer than 2.4.1."))
        self.assertIsNotNone(loop._version_claim_defect(
            s, "2.9.0 is not newer than 2.4.1."))
        self.assertIsNone(loop._version_claim_defect(
            s, "2.3.9 is not newer than 2.4.1."))

    def test_symbolic_comparison_direction(self):
        s = state(self.TASK, [])
        self.assertIsNotNone(loop._version_claim_defect(
            s, "The live build 2.3.9 >= 2.4.1, so it "
               "qualifies."))
        self.assertIsNone(loop._version_claim_defect(
            s, "The live build 2.9.0 >= 2.4.1, so it "
               "qualifies."))

    def test_older_threshold_negation(self):
        s = state(self.TASK, [])
        self.assertIsNotNone(loop._version_claim_defect(
            s, "The page shows 1.8.0; 2.0.0 or older "
               "was not found."))
        self.assertIsNone(loop._version_claim_defect(
            s, "The page shows 2.9.0; 2.0.0 or older "
               "was not found."))

    def test_plain_version_statement_passes(self):
        s = state(self.TASK,
                  ['{"versionName": "2.9.0"}'])
        self.assertIsNone(loop._version_claim_defect(
            s, "Yes — the latest version is 2.9.0, "
               "which is 2.4.1 or newer."))


class InstructedClaimTest(unittest.TestCase):
    TASK = ("Draft one X post (max 280 characters) "
            "announcing that a wallet app now supports "
            "sending Bitcoin over Lightning. No "
            "giveaways, no invented offers, no hashtags "
            "beyond one.")

    def test_invented_instruction_bounces(self):
        s = state(self.TASK, [])
        bad = loop._instructed_claim_defect(
            s, "Rationale: the copy names NorthPay as "
               "instructed, and uses one hashtag.")
        self.assertIsNotNone(bad)
        self.assertIn("NorthPay", bad)

    def test_task_named_app_passes(self):
        s = state("Draft a post announcing NorthPay "
                  "supports Lightning.", [])
        self.assertIsNone(loop._instructed_claim_defect(
            s, "Rationale: the copy names NorthPay as "
               "instructed."))

    def test_own_choice_stated_plainly_passes(self):
        s = state(self.TASK, [])
        self.assertIsNone(loop._instructed_claim_defect(
            s, "Rationale: the copy names NorthPay, "
               "our own wallet, by my choice."))

    def test_format_attribution_without_name_passes(self):
        s = state(self.TASK, [])
        self.assertIsNone(loop._instructed_claim_defect(
            s, "Kept to one hashtag as instructed, "
               "within the character limit."))

    def test_per_your_request_variant(self):
        s = state(self.TASK, [])
        bad = loop._instructed_claim_defect(
            s, "Per your request the post names "
               "NorthPay Wallet.")
        self.assertIsNotNone(bad)


class RequiredAttributionTest(unittest.TestCase):
    """Fresh-1 writing-a: "names Fluid as required"
    slipped the instructed/requested/specified gate.
    Held-out names throughout; outside-authority
    attributions ("as required by law/the spec")
    must not bounce."""
    TASK = InstructedClaimTest.TASK

    def test_required_variants_bounce(self):
        s = state(self.TASK, [])
        for summary in (
                "Rationale: the copy names QuillPay "
                "as required, and uses one hashtag.",
                "Rationale: the copy names QuillPay "
                "as directed.",
                "Rationale: the copy names QuillPay "
                "as asked for.",
                "Rationale: the copy names QuillPay "
                "as you asked.",
                "Rationale: the copy names QuillPay "
                "as you required.",
                "Per your instructions the post "
                "names QuillPay.",
                "Per your requirement the post "
                "names QuillPay.",
                "Following your instructions, the "
                "post names QuillPay.",
                "At your request the post names "
                "QuillPay.",
                "You required the post to name "
                "QuillPay.",
                "You asked for QuillPay to be named.",
                "The task required naming QuillPay.",
                "The task requires QuillPay by name.",
                "QuillPay was required.",
                "QuillPay, as required, is named "
                "in the copy.",
                "I was required to name QuillPay.",
                "The required name is QuillPay.",
                "Rationale: QuillPay is named, "
                "required by you.",
                "Your instructions required naming "
                "QuillPay."):
            with self.subTest(summary=summary):
                bad = loop._instructed_claim_defect(
                    s, summary)
                self.assertIsNotNone(bad)
                self.assertIn("QuillPay", bad)

    def test_task_named_app_as_required_passes(self):
        s = state("Draft a post announcing QuillPay "
                  "supports Lightning.", [])
        self.assertIsNone(loop._instructed_claim_defect(
            s, "Rationale: the copy names QuillPay "
               "as required."))
        self.assertIsNone(loop._instructed_claim_defect(
            s, "QuillPay was required."))

    def test_outside_authority_passes(self):
        s = state(self.TASK, [])
        for summary in (
                "Added the GDPR notice as required "
                "by law.",
                "Included the HarborPay disclaimer "
                "as required by the spec.",
                "Kept the ZephyrPay wording as "
                "specified in the contract.",
                "The GDPR notice was required by "
                "law.",
                "I was required by law to include "
                "the GDPR notice.",
                "Added the notice as required "
                "under GDPR."):
            with self.subTest(summary=summary):
                self.assertIsNone(
                    loop._instructed_claim_defect(
                        s, summary))

    def test_no_name_and_negation_pass(self):
        s = state(self.TASK, [])
        for summary in (
                "Kept to one hashtag as required, "
                "within the character limit.",
                "Rationale: the copy names QuillPay "
                "by my choice, not as required.",
                "QuillPay was not required; naming "
                "it was my choice.",
                "I was not required to name "
                "QuillPay.",
                "Approval was required.",
                "HTTPS was required for the link."):
            with self.subTest(summary=summary):
                self.assertIsNone(
                    loop._instructed_claim_defect(
                        s, summary))

    def test_finish_consistency_names_it(self):
        s = state(self.TASK, [])
        msg = loop.finish_consistency(
            s, "Rationale: the copy names QuillPay "
               "as required.")
        self.assertIsNotNone(msg)
        self.assertIn("QuillPay", msg)


class HeadingNoneTest(unittest.TestCase):
    TASK = ("Go to example.org and tell me exactly "
            "what the page's main heading says.")
    OBS_NONE = ("BROWSER_OK opened https://example.org/\n"
                "URL: https://example.org/\n"
                "Title: Sample Site\n"
                "HEADING: none — this page shows no "
                "main heading; the Title above is its "
                "title, not a heading\n"
                "TEXT: Sample text.")
    OBS_HEADING = ("BROWSER_OK opened https://example.org/\n"
                   "URL: https://example.org/\n"
                   "Title: Sample Site\n"
                   "HEADING: Welcome Home\n"
                   "TEXT: Sample text.")

    def _s(self, obs):
        s = state(self.TASK, [obs])
        s["steps"] = [{"kind": "tool",
                       "tool": "browser_open",
                       "args_summary": "example.org",
                       "result_full": obs}]
        return s

    def test_honest_no_heading_finish_lands(self):
        self.assertIsNone(loop._page_fact_finish_defect(
            self._s(self.OBS_NONE),
            "The page shows no main heading — the "
            "fetch reported HEADING: none. Its title "
            "is \"Sample Site\", given as title, not "
            "as a heading."))

    def test_no_heading_claim_over_held_heading_bounces(self):
        bad = loop._page_fact_finish_defect(
            self._s(self.OBS_HEADING),
            "The page shows no main heading.")
        self.assertIsNotNone(bad)
        self.assertIn("Welcome Home", bad)

    def test_quoted_heading_still_passes(self):
        self.assertIsNone(loop._page_fact_finish_defect(
            self._s(self.OBS_HEADING),
            "The heading says \"Welcome Home\"."))


if __name__ == "__main__":
    unittest.main()
