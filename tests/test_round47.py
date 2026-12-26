"""Round-47 held-out tests (v1.0.61, round-46 classes):
writing-a Fluid naming, research API evidence,
browser-a/multitask field lines + read occurrence,
generic bounded finish + duration counts.
Held-out phrasings throughout — no battery text."""
import datetime
import os
import unittest
from unittest import mock

from free_agent import apifacts, browsertools
from free_agent.loop import (
    Step,
    _api_candidate, _fluid_post_defect,
    _held_evidence_candidate, _uncounted_assertion)


def _state(task, steps=None, messages=None):
    return {"task_text": task, "steps": steps or [],
            "messages": messages or [],
            "task_dir": "/tmp"}


class FluidPostTest(unittest.TestCase):
    def test_anonymous_wallet_post_bounces(self):
        st = _state("Compose a tweet announcing our "
                    "wallet can now receive Lightning "
                    "payments")
        self.assertIsNotNone(_fluid_post_defect(
            st, "Our wallet now receives Lightning!"))

    def test_named_fluid_lands(self):
        st = _state("Write a post announcing the "
                    "wallet app added Lightning send")
        self.assertIsNone(_fluid_post_defect(
            st, "Fluid now sends Bitcoin over "
                "Lightning."))

    def test_other_wallet_not_judged(self):
        st = _state("Draft a post about Phantom "
                    "wallet adding a feature")
        self.assertIsNone(_fluid_post_defect(
            st, "Phantom wallet adds a feature."))

    def test_non_post_not_judged(self):
        st = _state("Explain how a wallet sends "
                    "Lightning payments")
        self.assertIsNone(_fluid_post_defect(
            st, "It routes through channels."))


class ApiFactsTest(unittest.TestCase):
    def test_price_two_sources(self):
        def fake(url, timeout=8):
            if "coinbase" in url:
                return {"data": {"amount": "100.50"}}
            return {"result": {"X": {"c": ["101.00"]}}}
        with mock.patch.object(apifacts, "_fetch_json",
                               fake):
            got = apifacts.fetch_price(
                "How much is Ethereum worth in "
                "dollars right now, two sources?")
        self.assertIsNotNone(got)
        self.assertIn("$100.50", got[0])
        self.assertIn("$101.00", got[0])

    def test_price_scale_mismatch_refused(self):
        def fake(url, timeout=8):
            if "coinbase" in url:
                return {"data": {"amount": "0.00048"}}
            if "kraken" in url:
                return {"result": {"X": {"c": ["45000"]}}}
            raise OSError("down")
        with mock.patch.object(apifacts, "_fetch_json",
                               fake):
            self.assertIsNone(apifacts.fetch_price(
                "What is the price of Bitcoin in USD?"))

    def test_compound_ask_never_matches(self):
        self.assertIsNone(apifacts.price_task_asset(
            "Audit three topics: (1) Bitcoin price "
            "in USD, (2) registry count. Write "
            "report.md"))
        self.assertFalse(apifacts.hackathon_task(
            "Audit hackathons and the registry, "
            "write a report"))

    def test_hackathons_deadline_ahead_only(self):
        payload = {"hackathons": [
            {"title": "Past One", "open_state": "open",
             "invite_only": False,
             "displayed_location":
                 {"location": "Online"},
             "submission_period_dates":
                 "Nov 01 - Dec 01, 2026",
             "url": "https://past.devpost.com/"},
            {"title": "Future One",
             "open_state": "open",
             "invite_only": False,
             "displayed_location":
                 {"location": "Online"},
             "submission_period_dates":
                 "Dec 01, 2026 - Jan 20, 2027",
             "url": "https://future.devpost.com/"},
            {"title": "Invite Only",
             "open_state": "open",
             "invite_only": True,
             "displayed_location":
                 {"location": "Online"},
             "submission_period_dates":
                 "Dec 01, 2026 - Feb 01, 2027",
             "url": "https://invite.devpost.com/"},
        ]}
        with mock.patch.object(
                apifacts, "_fetch_json",
                lambda url, timeout=8: payload):
            got = apifacts.fetch_hackathons(
                "List open online hackathons I can "
                "enter solo, with deadlines",
                today=datetime.date(2026, 12, 17))
        self.assertIsNotNone(got)
        self.assertIn("Future One", got[0])
        self.assertIn("20 January 2027", got[0])
        self.assertNotIn("Past One", got[0])
        self.assertNotIn("Invite Only", got[0])
        self.assertIn("not claimed", got[0])

    def test_api_candidate_grounds_evidence(self):
        st = _state("What is the price of Solana "
                    "in USD right now?")
        with mock.patch.dict(
                os.environ,
                {"FREEAGENT_API_FACTS": "1"}), \
                mock.patch.object(
                apifacts, "fetch_price",
                lambda task: ("Solana $10.00 and "
                              "$10.10", "$10.00 $10.10")):
            got = _api_candidate(st)
            self.assertIsNotNone(got)
            self.assertTrue(st["api_evidence"])
            # cached: second call does not refetch
            self.assertEqual(_api_candidate(st), got)


class BrowserReadAdvanceTest(unittest.TestCase):
    def test_repeat_read_advances_and_skips_junk(self):
        junk = ('Population {"wt":"x"},{"wt":"y"},'
                '{"wt":"z"} more junk. ')
        text = (junk + "filler " * 200 +
                "The population was 8,048,430 at the "
                "2006 census. " + "tail " * 100 +
                "Population estimate for 2025 is "
                "17,803,700 people.")
        state = {"url": "https://en.wikipedia.org/"
                        "wiki/Lagos",
                 "title": "Lagos", "heading": "Lagos",
                 "text": text, "elements": []}
        browsertools._READ_OCCURRENCES.clear()
        first = browsertools._fmt_window(
            state, "PAGE", "Population")
        self.assertIn("8,048,430", first)
        second = browsertools._fmt_window(
            state, "PAGE", "Population")
        self.assertIn("17,803,700", second)


class HeldFieldLineTest(unittest.TestCase):
    def test_population_year_sentence_line_closes(self):
        obs = ("FETCH_OK fetched https://en."
               "wikipedia.org/wiki/Lagos\n"
               "URL: https://en.wikipedia.org/wiki/"
               "Lagos\nTitle: Lagos - Wikipedia\n"
               "HEADING: Lagos\nTEXT (fetch truncated: "
               "first 1400 of 9000 chars): " +
               "Some intro sentence here. " * 12 +
               "At the 2006 census the population of "
               "the metropolitan city was 8,048,430 "
               "people according to the official "
               "count. " +
               "Another sentence follows here. " * 12)
        st = _state(
            "Open the Wikipedia article for Lagos "
            "and tell me the population figure and "
            "its census year",
            steps=[Step(1, "tool", "browser_open",
                        "url='https://en.wikipedia.org/"
                        "wiki/Lagos'", obs[:200],
                        result_full=obs)])
        got = _held_evidence_candidate(st)
        self.assertIsNotNone(got)
        self.assertIn("8,048,430", got[0])
        self.assertIn("2006", got[0])


class DurationCountTest(unittest.TestCase):
    def test_duration_prose_not_uncounted(self):
        obs = ("FETCH_OK fetched https://example.com\n"
               "URL: https://example.com\n"
               "TEXT: some fetched content here")
        st = _state(
            "Design a system for my shop, budget "
            "per month, no new staff",
            messages=[{"role": "tool",
                       "content": obs}])
        self.assertIsNone(_uncounted_assertion(
            "Run it for six months, review every "
            "two weeks.", st, []))


if __name__ == "__main__":
    unittest.main()


class PhoneFixTest(unittest.TestCase):
    def test_route_task_not_verify_shaped(self):
        from free_agent.loop import _verify_shaped
        st = _state("I sent a message and Lille sat "
                    "on waiting/thinking for 17 "
                    "minutes with no reply. Explain "
                    "the bounds. Use your route "
                    "status tool.")
        self.assertFalse(_verify_shaped(st))

    def test_heading_title_line_closes(self):
        from free_agent.loop import Step
        obs = ("BROWSER_OK opened https://example.org\n"
               "URL: https://example.org/\n"
               "Title: Example Domain\n"
               "TEXT (fetch complete: all 60 chars): "
               "This domain is for use in "
               "documentation examples.")
        st = _state(
            "Go to example.org and tell me exactly "
            "what the page's main heading says.",
            steps=[Step(1, "tool", "browser_open",
                        "url='https://example.org'",
                        obs[:200], result_full=obs)])
        got = _held_evidence_candidate(st)
        self.assertIsNotNone(got)
        self.assertIn("Example Domain", got[0])
