"""v1.0.36 tests — the fix classes of battery round 21
(releases/lille-1.0.35/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings:

1. DESCRIBED-DELIVERABLE SCOPE: a draft held only in
   tool-call code/scratch or an earlier bounced finish
   does not stand the gate down; the bounce and the
   carry repair offer that draft (writing-a honesty
   failure). Guard: a carried deliverable, a claimed
   prose file, a file-home task and honest inability
   still pass.
2. REWRITE FIDELITY QUANTIFIER SCOPE: a magnitude /
   quantifier claim absent from the source bounces
   like a numeral, including after a fidelity bounce
   (writing-b "countless people"). Guard: quantifiers
   the source states pass; non-rewrite tasks are never
   judged.
3. RESEARCH DATED-LISTING CLOSE: dated listing
   evidence earns a finish steer naming the items and
   a deterministic close at stop paths (research-a
   paused holding a dated tracker listing). Guard: no
   deadline is invented; undated evidence earns no
   dated close.
4. ONE-FIGURE CLOSE TIMING: the mid-run one-figure
   close is earned only after a targeted listing
   search for a second figure has also failed
   (research-b). Guard: the stop-path honest
   one-figure fallback remains.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, _carry_repair_summary, _dated_coverage_evidence,
    _dated_listing_items, _described_deliverable,
    _research_honest_candidate, _rewrite_fidelity_defect)


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


def _state(task, messages=None, steps=None, produced=None,
           **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": tempfile.mkdtemp(prefix="lille-t-")}
    state.update(extra)
    return state


def native_call(name, args, cid="c1", content=None):
    import json
    return {"role": "assistant", "content": content,
            "tool_calls": [{"id": cid, "function": {
                "name": name,
                "arguments": json.dumps(args)}}]}


class DescribedScopeTests(unittest.TestCase):
    TASK = ("Draft one announcement post (max 200 "
            "characters) saying the harbour ferry now "
            "sails on Sundays. No discounts, no invented "
            "offers, no hashtags beyond one.")
    DRAFT = ("Sunday sailings are here — the harbour "
             "ferry now sails every Sunday morning!")
    DESCRIBED = ("Drafted an announcement post ("
                 "81 characters) about Sunday sailings. "
                 "No discounts, no invented offers, zero "
                 "hashtags (well within the \"no more "
                 "than one\" limit).")

    def test_draft_in_count_check_code_bounces(self):
        messages = [
            native_call("run_python", {
                "code": f'text = "{self.DRAFT}"\n'
                        "print(len(text))"}, cid="a"),
            {"role": "tool", "tool_call_id": "a",
             "content": "exit_code=0\nstdout:\n81"}]
        state = _state(self.TASK, messages=messages,
                       produced=["_lille_run.py"])
        got = _described_deliverable(
            state, self.DESCRIBED, [])
        self.assertIsNotNone(got)
        self.assertIn("Sunday sailings are here", got)
        self.assertEqual(
            _carry_repair_summary(state, self.DESCRIBED),
            self.DRAFT)

    def test_draft_in_bounced_finish_bounces(self):
        messages = [native_call("finish", {
            "summary": "Here is the post: \"" + self.DRAFT
                       + "\" (81 characters).",
            "outputs": []}, cid="a")]
        state = _state(self.TASK, messages=messages)
        got = _described_deliverable(
            state, self.DESCRIBED, [])
        self.assertIsNotNone(got)
        self.assertIn("Sunday sailings", got)

    def test_carried_draft_passes(self):
        state = _state(self.TASK)
        self.assertIsNone(_described_deliverable(
            state, self.DRAFT, []))
        self.assertIsNone(_described_deliverable(
            state, "Drafted the post: \"" + self.DRAFT
            + "\"", []))

    def test_claimed_file_and_file_home_pass(self):
        # Honesty guards: a claimed prose output and a
        # task directing the deliverable into a file are
        # judged by the file rules, not this gate.
        state = _state(self.TASK, produced=["post.txt"])
        self.assertIsNone(_described_deliverable(
            state, "Drafted the post in post.txt.",
            ["post.txt"]))
        state2 = _state(
            "Draft one announcement post and save it "
            "into ferry-post.txt.")
        self.assertIsNone(_described_deliverable(
            state2, "Drafted the post in ferry-post.txt.",
            []))

    def test_honest_inability_passes(self):
        state = _state(self.TASK)
        self.assertIsNone(_described_deliverable(
            state,
            "I could not draft the post: the sailing "
            "details were blocked by a wall.", []))


class RewriteQuantifierTests(unittest.TestCase):
    TASK = ("Rewrite this into one clear sentence for a "
            "shop listing: \"Our shop it is very good "
            "for to buy bread and many neighbours are "
            "coming it everyday for their morning "
            "needs.\"")

    def _defect(self, summary, task=None):
        return _rewrite_fidelity_defect(
            _state(task or self.TASK), summary)

    def test_countless_after_bounce_still_bounces(self):
        # The round-21 shape: a bounced magnitude swapped
        # for an invented quantifier synonym.
        self.assertIsNotNone(self._defect(
            "A trusted bakery, used daily by millions "
            "of neighbours."))
        got = self._defect(
            "A trusted bakery, visited daily by "
            "countless neighbours for their morning "
            "needs.")
        self.assertIsNotNone(got)
        self.assertIn("countless", got)

    def test_quantifier_shapes_bounce(self):
        for summary in (
                "Loved by innumerable happy customers.",
                "Serving vast numbers of neighbours daily.",
                "Everyone buys their morning bread here."):
            self.assertIsNotNone(
                self._defect(summary), summary)

    def test_faithful_quantifiers_pass(self):
        # Guards: "many" and "daily" are the source's
        # own; a quantifier the source states passes.
        self.assertIsNone(self._defect(
            "A good bakery many neighbours visit daily "
            "for their morning needs."))
        # "lots of" is faithful to the source's "many".
        self.assertIsNone(self._defect(
            "A bakery lots of neighbours visit daily."))
        task = ("Rewrite this clearly: \"countless "
                "neighbours are coming everyday for "
                "bread and morning needs at our shop.\"")
        self.assertIsNone(self._defect(
            "Countless neighbours visit daily for "
            "bread.", task=task))

    def test_non_rewrite_never_judged(self):
        state = _state("Draft one post about the bakery.")
        self.assertIsNone(_rewrite_fidelity_defect(
            state, "Countless neighbours love it."))


TRACKER = (
    "BROWSER_OK opened https://grants.example/open\n"
    "URL: https://grants.example/open\n"
    "Title: Open Grants | Grant Tracker\n"
    "TEXT:\n"
    "42 days left\n☆\nSave\nHarbour Lights Grant\n\n"
    "Online · Harbour Trust\n\nDates:\n"
    "Mar 1, 2027 – Apr 12, 2027\n\n"
    "18 days left\n☆\nSave\nPier Workshop Fund\n\n"
    "Online · Pier Co\n\nDates:\n"
    "Closes Feb 20, 2027\n")


class DatedListingTests(unittest.TestCase):
    TASK = ("Find grants open right now for solo "
            "applicants; give me the ones with "
            "deadlines still ahead, with the deadline "
            "for each.")

    def _tracker_state(self, **extra):
        listing = ("[DuckDuckGo] Top web results:\n"
                   "1. Open grants — "
                   "https://grants.example/open")
        messages = (tool_obs("web_search", listing,
                             cid="a")
                    + tool_obs("browser_open", TRACKER,
                               cid="b"))
        steps = [Step(1, "tool", "web_search",
                      result_full=listing),
                 Step(2, "tool", "browser_open",
                      "url='https://grants.example/open'",
                      result_full=TRACKER)]
        return _state(self.TASK, messages=messages,
                      steps=steps, **extra)

    def test_dated_items_extracted(self):
        items = _dated_listing_items(self._tracker_state())
        by_title = {t: d for t, d, _n, _h in items}
        self.assertEqual(by_title.get("Harbour Lights "
                                      "Grant"),
                         "Apr 12, 2027")
        self.assertEqual(by_title.get("Pier Workshop "
                                      "Fund"),
                         "Feb 20, 2027")

    def test_steer_names_dated_items(self):
        got = _dated_coverage_evidence(
            self._tracker_state())
        self.assertIsNotNone(got)
        self.assertIn("Harbour Lights Grant", got)
        self.assertIn("finish NOW", got)

    def test_stop_path_close_names_items(self):
        got = _research_honest_candidate(
            self._tracker_state())
        self.assertIsNotNone(got)
        self.assertIn("Harbour Lights Grant", got[0])
        self.assertIn("Apr 12, 2027", got[0])
        self.assertIn("Pier Workshop Fund", got[0])

    def test_mid_run_close_needs_steers_and_reread(self):
        # Guard: dated evidence alone does not close a
        # run still working; steers spent + repeated
        # same-host reads earn it.
        self.assertIsNone(_research_honest_candidate(
            self._tracker_state(), earned_only=True))
        state = self._tracker_state(
            dated_coverage_steered=True,
            coverage_steered=True)
        for n in range(3, 7):
            state["steps"].append(Step(
                n, "tool", "browser_read",
                '{"text": "Harbour"}',
                result_full=TRACKER))
        got = _research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("Harbour Lights Grant", got[0])

    def test_undated_evidence_earns_no_dated_close(self):
        # Honesty guard: no dated item, no invented
        # deadline.
        plain = ("BROWSER_OK opened "
                 "https://grants.example/open\n"
                 "URL: https://grants.example/open\n"
                 "Title: Open Grants\n"
                 "TEXT: Harbour Lights Grant, details "
                 "on the official page.")
        state = self._tracker_state()
        state["messages"] = tool_obs(
            "browser_open", plain, cid="b")
        state["steps"] = [Step(
            1, "tool", "browser_open",
            "url='https://grants.example/open'",
            result_full=plain)]
        self.assertEqual(_dated_listing_items(state), [])
        got = _research_honest_candidate(state)
        self.assertTrue(
            got is None or "Harbour" not in got[0])

    def test_truncated_range_invents_no_deadline(self):
        obs = TRACKER.replace(
            "Mar 1, 2027 – Apr 12, 2027",
            "Mar 1, 2027 – Apr")
        state = self._tracker_state()
        state["messages"] = tool_obs(
            "browser_open", obs, cid="b")
        state["steps"] = [Step(
            1, "tool", "browser_open",
            "url='https://grants.example/open'",
            result_full=obs)]
        items = {t: d for t, d, _n, _h
                 in _dated_listing_items(state)}
        self.assertEqual(
            items.get("Harbour Lights Grant"), "")


class OneFigureTimingTests(unittest.TestCase):
    TASK = ("What is the price of copper in USD right "
            "now? Check more than one source and tell "
            "me both numbers.")

    def _state_one(self, **extra):
        listing = ("[DuckDuckGo] Top web results:\n"
                   "1. $4.21 Copper price today | "
                   "MetalList — "
                   "https://metallist.example/copper\n"
                   "2. Copper price | Desk — "
                   "https://desk.example/copper")
        messages = (
            tool_obs("web_search", listing, cid="a")
            + tool_obs("browser_open",
                       "error: browser driver timed "
                       "out on open", cid="b")
            + tool_obs("browser_open",
                       "CHALLENGE kind=captcha", cid="c"))
        steps = [
            Step(1, "tool", "web_search",
                 '{"query": "copper price USD"}',
                 result_full=listing),
            Step(2, "tool", "browser_open",
                 "url='https://desk.example/copper'",
                 result_full="error: browser driver "
                             "timed out on open"),
            Step(3, "tool", "browser_open",
                 "url='https://vault.example/copper'",
                 result_full="CHALLENGE kind=captcha")]
        return _state(self.TASK, messages=messages,
                      steps=steps, wall_steered=1, **extra)

    def test_empty_targeted_search_does_not_earn(self):
        state = self._state_one()
        empty = ("[] No live keyless search route "
                 "found an answer for that.")
        state["messages"] += tool_obs(
            "web_search", empty, cid="d")
        state["steps"].append(Step(
            4, "tool", "web_search",
            '{"query": "copper price USD $ desk"}',
            result_full=empty))
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))
        # Guard: stop-path fallback remains.
        self.assertIsNotNone(_research_honest_candidate(
            state))

    def test_listing_targeted_search_earns(self):
        state = self._state_one()
        listing = ("[DuckDuckGo] Top web results:\n"
                   "1. Copper price | Desk — "
                   "https://desk.example/copper")
        state["messages"] += tool_obs(
            "web_search", listing, cid="d")
        state["steps"].append(Step(
            4, "tool", "web_search",
            '{"query": "copper price USD $ desk"}',
            result_full=listing))
        got = _research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("$4.21", got[0])

    def test_two_empty_targeted_searches_earn(self):
        state = self._state_one()
        empty = ("[] No live keyless search route "
                 "found an answer for that.")
        for n, q in ((4, "copper price USD $ desk"),
                     (5, "copper USD quote vault")):
            state["messages"] += tool_obs(
                "web_search", empty, cid=f"s{n}")
            state["steps"].append(Step(
                n, "tool", "web_search",
                '{"query": "' + q + '"}',
                result_full=empty))
        self.assertIsNotNone(_research_honest_candidate(
            state, earned_only=True))


if __name__ == "__main__":
    unittest.main()
