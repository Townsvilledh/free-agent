"""Round-45 classes + v1.0.61: multitask 5-task
wrong-topic closes (shared-browser page leak,
field-mismatched deterministic closes), generic
timeout (unbounded tool churn past the steer),
research/planning economy. Held-out novel
phrasings/pages. Dummy secrets only.
"""
import os
import time
import unittest

from free_agent import browsertools, loop

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


def page_state(task, url, lines, age=30):
    obs = (f"FETCH_OK fetched {url}\nURL: {url}\n"
           + "\n".join(lines) + "\n")
    steps = [{"n": 1, "kind": "tool",
              "tool": "browser_open",
              "args_summary": f"url='{url}'",
              "result_full": obs}]
    msgs = [{"role": "assistant", "content": None,
             "tool_calls": [{"id": "b", "function": {
                 "name": "browser_open"}}]},
            {"role": "tool", "tool_call_id": "b",
             "content": obs}]
    return {"task_text": task, "steps": steps,
            "messages": msgs,
            "started_at": time.time() - age}


class PageFactFieldTest(unittest.TestCase):
    def test_heading_closes_on_heading_only(self):
        state = page_state(
            "Go to example.net and tell me exactly "
            "what the page's main heading says.",
            "https://example.net/",
            ["HEADING: Example Domain",
             "This domain is for use in documentation "
             "examples without needing permission."])
        cand = loop._held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("HEADING: Example Domain",
                      cand[0])
        self.assertNotIn("documentation examples",
                         cand[0])

    def test_creator_refuses_licence_lines(self):
        state = page_state(
            "Open the Wikipedia article for "
            "Photosynthesis and tell me who created "
            "it, quoting the page.",
            "https://en.wikipedia.org/wiki/Bitcoin",
            ["Source model Free and open-source",
             "License MIT License"])
        # Wrong page AND wrong field: refusal.
        self.assertIsNone(
            loop._held_evidence_candidate(
                state, earned_only=True))
        state2 = page_state(
            "Open the article about the steam engine "
            "and tell me who invented it, quoting "
            "the page.",
            "https://en.wikipedia.org/wiki/Steam_engine",
            ["License MIT License",
             "Invented by James Watt in 1776, the "
             "engine changed industry."])
        cand = loop._held_evidence_candidate(
            state2, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("James Watt", cand[0])
        self.assertNotIn("MIT", cand[0])

    def test_capital_refuses_other_tasks_page(self):
        state = page_state(
            "Open the Wikipedia article for Nairobi "
            "and tell me what it says the capital "
            "of Kenya is, quoting the page.",
            "https://example.org/",
            ["This domain is for use in documentation "
             "examples without needing permission."])
        self.assertIsNone(
            loop._held_evidence_candidate(
                state, earned_only=True))
        state2 = page_state(
            "Open the Wikipedia article for Nairobi "
            "and tell me what it says the capital "
            "of Kenya is, quoting the page.",
            "https://en.wikipedia.org/wiki/Nairobi",
            ["Nairobi is the capital and largest "
             "city of Kenya."])
        cand = loop._held_evidence_candidate(
            state2, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("capital", cand[0])

    def test_population_refuses_currency_figure(self):
        state = page_state(
            "Open the Wikipedia article for Kano and "
            "tell me one population figure it gives, "
            "quoting the page.",
            "https://en.wikipedia.org/wiki/Kano",
            ["The ticket costs \u20ac1 for residents."])
        self.assertIsNone(
            loop._held_evidence_candidate(
                state, earned_only=True))
        # And the two-source research close must not
        # hijack a single-page field ask.
        self.assertIsNone(
            loop._research_honest_candidate(state))

    def test_field_earns_at_one_step(self):
        state = page_state(
            "Open the article for Accra and tell me "
            "what it says the capital of Ghana is, "
            "quoting the page.",
            "https://en.wikipedia.org/wiki/Accra",
            ["Accra is the capital of Ghana."],
            age=5)
        cand = loop._held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)


class IsolationTest(unittest.TestCase):
    def test_fetch_first_predicates(self):
        self.assertTrue(browsertools._fetch_first_ok(
            "https://en.wikipedia.org/wiki/Kano"))
        self.assertFalse(browsertools._fetch_first_ok(
            "https://x.com/home"))
        self.assertFalse(browsertools._fetch_first_ok(
            "https://example.com/login"))
        self.assertFalse(browsertools._fetch_first_ok(
            "https://shop.example/checkout"))

    def test_heading_extraction(self):
        self.assertEqual(
            browsertools._html_heading(
                "<h1 class='x'>Hello <b>World</b></h1>"),
            "Hello World")

    def test_cached_page_serves_read_isolated(self):
        url = "https://example.net/held"
        browsertools._FETCH_CACHE[url] = {
            "text": "Alpha line\nBeta population "
                    "2,345,678 residents\n",
            "heading": "Held", "title": "Held",
            "final": url}
        browsertools._SESSION.own_url = url
        browsertools._SESSION.fetched_url = url
        try:
            out = browsertools.h_browser_read(
                "/tmp", {"text": "population"})
            self.assertIn("2,345,678", out)
            self.assertIn("HEADING: Held", out)
            out2 = browsertools.h_browser_open(
                "/tmp", {"url": url}) \
                if "example.net" in \
                browsertools.effective_domains() \
                else None
            if out2 is not None:
                self.assertIn("held page", out2)
        finally:
            browsertools._FETCH_CACHE.pop(url, None)
            browsertools._SESSION.own_url = ""
            browsertools._SESSION.fetched_url = ""

    def test_android_mirror_wired(self):
        fc = read("android/app/src/main/java/org/"
                  "freeagent/app/FinishChecks.kt")
        tr = read("android/app/src/main/java/org/"
                  "freeagent/app/TaskRunner.kt")
        bp = read("android/app/src/main/java/org/"
                  "freeagent/app/BrowserPerception.kt")
        self.assertIn("pageFactDefect", fc)
        self.assertIn("pageFactDefect", tr)
        self.assertIn("HEADING:", bp)


class GenericBoundedTest(unittest.TestCase):
    def test_steer_sets_finish_only(self):
        msgs = []
        state = {
            "task_text": "Design a rota for my bakery "
                         "with three bakers and one "
                         "oven, small budget.",
            "steps": [{"kind": "tool",
                       "tool": "web_search"}],
            "started_at": time.time()}
        tl = loop.TaskLoop.__new__(loop.TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(len(msgs), 1)
        self.assertIn("whole-picture",
                      msgs[0]["content"])
        self.assertTrue(tl._finish_only)

    def test_fact_demand_not_finish_only(self):
        msgs = []
        state = {
            "task_text": "Design a plan: find current "
                         "hackathon deadlines.",
            "steps": [{"kind": "tool",
                       "tool": "web_search"}],
            "started_at": time.time()}
        tl = loop.TaskLoop.__new__(loop.TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(msgs, [])
        self.assertFalse(tl._finish_only)


class VersionTest(unittest.TestCase):
    def test_v160(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 107", gradle)
        self.assertIn('versionName "1.0.84"', gradle)
        self.assertIn("| 102 |", read("PARITY.md"))


if __name__ == "__main__":
    unittest.main()


class RepairTest(unittest.TestCase):
    def test_heading_no_heading_claim_defect(self):
        state = {"task_text":
                 "Go to example.org and tell me "
                 "exactly what the page's main "
                 "heading says."}
        self.assertIsNotNone(
            loop._page_fact_finish_defect(
                state,
                "The page does not contain a main "
                "heading element."))
        self.assertIsNone(
            loop._page_fact_finish_defect(
                state, 'The heading says '
                       '"Example Domain".'))

    def test_field_lines_surface_capital(self):
        text = ("Navigation menu\n" * 30
                + "Kampala is the capital of Uganda.\n"
                + "Other text\n")
        lines = browsertools._field_lines(text)
        self.assertTrue(any("capital" in ln
                            for ln in lines))

    def test_planning_not_generic_steered(self):
        # v1.0.62 supersedes: a planning deliverable
        # gets its OWN finish-only steer (round-47
        # planning-a paused over its future sections
        # recorded as open sub-goals) — never the
        # generic design steer text.
        msgs = []
        state = {
            "task_text": "I have 3 days. Make a "
                         "day-by-day plan.",
            "steps": [{"kind": "tool",
                       "tool": "web_search"}],
            "started_at": time.time()}
        tl = loop.TaskLoop.__new__(loop.TaskLoop)
        tl._checkpoint = lambda s: None
        tl._finish_only = False
        tl._maybe_open_ended_steer(state, msgs)
        self.assertEqual(len(msgs), 1)
        self.assertIn("plan itself is the deliverable",
                      msgs[0]["content"])
        self.assertTrue(tl._finish_only)
