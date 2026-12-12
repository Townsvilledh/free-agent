"""v1.0.41 tests — battery round 26 fix classes
(releases/lille-1.0.40/battery{,2}/GRADE{,2}.md),
pinned by SHAPE with held-out novel phrasings. Every
loosening carries an honesty guard:

1. TIMEOUT CLOSES: one held figure + a walled source
   earns the labelled one-source close under wall
   pressure; a single-article run whose opens all
   timed out and whose search pivot came back empty
   earns the honest wall close. Guards: early in the
   wall earns nothing; a usable search result or a
   produced deliverable earns no wall close; an
   answered page earns none either.
2. RESEARCH SUMMARY QUALITY: a search-listing dump
   never closes as the answer, search machinery is
   not figure evidence, and a short page carrying
   its deadline on the TEXT wrapper line is held
   evidence. Guards: honest coverage (named items,
   labelled not-shown) passes; a tagged snippet
   carrying a real figure stays evidence; a
   challenge body is not held evidence.
3. FINISH-CARRY: history compaction truncating a
   deliverable reply mid-unit cannot park the
   complete pending answer; a table header is
   structure, not a carried data row. Guard: the
   untruncated units still must be carried.
4. SILENT DEDUPE: a source duplicate kept once in a
   produced table must be flagged. Guards: flagged
   passes; distinct rows never merge.
5. RANGE-END COMPLETENESS: a clock-range conversion
   stating starts only bounces naming the missing
   end; a stop-path close completes the ends by
   arithmetic. Guards: single-instant conversions
   and both-ends finishes pass; unlabelled event
   times are not conversions.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _deliverable_reply,
    _deliverable_units, _figure_evidence_lines,
    _held_evidence_candidate,
    _research_honest_candidate,
    _schedule_range_end_missing, _schedule_range_ends,
    _search_dump_summary, _silently_deduped_row,
    _wall_budget_candidate, degenerate_finish)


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


def _check(state, summary, outputs=None, deterministic=True):
    loop = TaskLoop.__new__(TaskLoop)
    loop.finish_guard = None
    return loop._check_finish(
        state, {"summary": summary,
                "outputs": outputs or []},
        deterministic=deterministic, count_offence=False)


class TimeoutCloseTests(unittest.TestCase):
    TASK = ("What is the price of Solana in USD right "
            "now? Check more than one source and tell "
            "me both numbers.")

    def _steps(self):
        wall = ("BROWSER_OK opened "
                "https://wall.example/coins/solana\n"
                "URL: https://wall.example/coins/solana\n"
                "Title: Just a moment...\n"
                "TEXT (fetch complete: all 71 chars): "
                "wall.example Verifying you are human.")
        opened = ("BROWSER_OK opened "
                  "https://quotes.example/solana\n"
                  "URL: https://quotes.example/solana\n"
                  "Title: Solana price today\n"
                  "TEXT:\nSolana SOL price $212.40 today")
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        steps = [
            Step(1, "tool", "web_search",
                 '{"query": "Solana price USD"}', empty,
                 result_full=empty),
            Step(2, "tool", "web_search",
                 '{"query": "SOL USD quote"}', empty,
                 result_full=empty),
            Step(3, "tool", "web_search",
                 '{"query": "Solana price today"}', empty,
                 result_full=empty),
            Step(4, "tool", "browser_open",
                 "url='https://wall.example/coins/solana'",
                 wall[:200], result_full=wall),
            Step(5, "tool", "browser_open",
                 "url='https://quotes.example/solana'",
                 opened[:200], result_full=opened),
            Step(6, "tool", "web_search",
                 '{"query": "Solana USD second source"}',
                 empty, result_full=empty),
        ]
        return steps

    def test_one_figure_wall_pressure_earns_close(self):
        state = _state(self.TASK, steps=self._steps(),
                       started_at=time.time() - 420,
                       wall_steered=1)
        got = _research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("$212.40", got[0])
        self.assertIn("one source", got[0])
        self.assertEqual(
            _check(state, got[0]), (None, None, None))

    def test_one_figure_early_earns_nothing(self):
        state = _state(self.TASK, steps=self._steps(),
                       started_at=time.time() - 60,
                       wall_steered=1)
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))

    def _article_state(self, search_full, produced=None):
        timeout = "error: browser driver timed out on open"
        wall = ("error: this task's browser-open wall "
                "budget (300s) is spent (299s of opens)")
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        steps = [
            Step(1, "tool", "browser_open",
                 "url='https://en.example.org/wiki/Chad'",
                 timeout, result_full=timeout),
            Step(2, "tool", "browser_open",
                 "url='https://en.example.org/wiki/Chad'",
                 timeout, result_full=timeout),
            Step(3, "tool", "web_search",
                 '{"query": "Chad capital population"}',
                 search_full, result_full=search_full),
            Step(4, "tool", "browser_open",
                 "url='https://en.example.org/wiki/Chad'",
                 wall, result_full=wall),
            Step(5, "tool", "web_search",
                 '{"query": "Chad article capital"}',
                 empty, result_full=empty),
        ]
        return _state(
            "Open the encyclopedia article for Chad and "
            "tell me its capital and the population "
            "estimate with its year.",
            steps=steps, produced=produced or [],
            browser_open_spent=299.0)

    def test_single_article_wall_close(self):
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        state = self._article_state(empty)
        got = _wall_budget_candidate(state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("en.example.org/wiki/Chad", got[0])
        self.assertIn("No value", got[0])
        self.assertEqual(
            _check(state, got[0]), (None, None, None))

    def test_usable_search_earns_no_wall_close(self):
        usable = ("[DuckDuckGo] Top web results for "
                  "'Chad capital':\n1. Chad — capital "
                  "N'Djamena — https://example.org/chad")
        state = self._article_state(usable)
        self.assertIsNone(
            _wall_budget_candidate(state, earned_only=True))

    def test_produced_work_earns_no_wall_close(self):
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        state = self._article_state(
            empty, produced=["notes.md"])
        self.assertIsNone(
            _wall_budget_candidate(state, earned_only=True))


class ResearchQualityTests(unittest.TestCase):
    def test_dump_summary_bounces(self):
        dump = ("[Open Library] a survival guide by an "
                "unknown author (first published 2014).\n"
                "[DuckDuckGo] Top web results for "
                "'grant programmes deadline 2026':")
        self.assertTrue(_search_dump_summary(dump))
        state = _state(
            "Find grant programmes with deadlines.")
        self.assertIsNotNone(
            degenerate_finish(state, dump, []))

    def test_honest_coverage_is_not_a_dump(self):
        coverage = (
            "My searches returned listing pages but no "
            "deadline any listing shows. The listings "
            "found:\n"
            "- New & upcoming hackathons (devpost.example)"
            " — deadline not shown in the listing\n"
            "- Open calls index (calls.example) — "
            "deadline not shown in the listing\n"
            "No deadline is claimed for any of them.")
        self.assertFalse(_search_dump_summary(coverage))

    def test_machinery_not_figure_evidence(self):
        state = _state(
            "What is the price of Bitcoin in USD?",
            messages=[{"role": "tool", "content":
                       "[Open Library] a book about coins "
                       "(first published 2014).\n"
                       "[DuckDuckGo] Top web results for "
                       "'bitcoin price 2026':\n"
                       "1. Bitcoin price $97,000 today — "
                       "https://quotes.example/btc"}])
        lines = _figure_evidence_lines(state)
        self.assertTrue(lines)
        self.assertIn("97,000", lines[0])
        self.assertNotIn("Open Library", " ".join(lines))

    def test_tagged_figure_snippet_stays_evidence(self):
        state = _state(
            "What is the price of Bitcoin in USD?",
            messages=[{"role": "tool", "content":
                       "[DuckDuckGo] $48,351.95 Bitcoin "
                       "Price (BTC/USD) Today | Live "
                       "Chart - https://example.com/btc"}])
        lines = _figure_evidence_lines(state)
        self.assertEqual(len(lines), 1)
        self.assertIn("48,351.95", lines[0])

    def test_short_page_deadline_is_held_evidence(self):
        short = ("BROWSER_OK opened "
                 "https://fund.example/apply/\n"
                 "URL: https://fund.example/apply/\n"
                 "Title: Apply for funding\n"
                 "TEXT (fetch complete: all 68 chars): "
                 "Submit your proposals. Next deadline "
                 "March 3, 2027")
        other = ("BROWSER_OK opened "
                 "https://agency.example/fund\n"
                 "URL: https://agency.example/fund\n"
                 "Title: Agency Fund\n"
                 "TEXT:\nApplications for the grant "
                 "programme are accepted on a rolling "
                 "basis for open source projects")
        steps = [
            Step(1, "tool", "browser_open",
                 "url='https://fund.example/apply/'",
                 short[:200], result_full=short),
            Step(2, "tool", "browser_open",
                 "url='https://agency.example/fund'",
                 other[:200], result_full=other),
            Step(3, "tool", "browser_open",
                 "url='https://fund.example/apply/'",
                 short[:200], result_full=short),
        ]
        state = _state(
            "Find grant programmes that fund open-source "
            "projects, at least three, with whether "
            "applications are rolling or have a "
            "deadline date.",
            steps=steps)
        got = _held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("March 3, 2027", got[0])
        self.assertEqual(
            _check(state, got[0]), (None, None, None))

    def test_challenge_body_not_held_evidence(self):
        wall = ("BROWSER_OK opened "
                "https://wall.example/apply/\n"
                "URL: https://wall.example/apply/\n"
                "Title: Just a moment...\n"
                "TEXT (fetch complete: all 71 chars): "
                "wall.example Verifying you are human. "
                "This may take a few seconds.")
        steps = [Step(1, "tool", "browser_open",
                      "url='https://wall.example/apply/'",
                      wall[:200], result_full=wall)]
        state = _state(
            "Find grant programmes with a deadline date.",
            steps=steps)
        self.assertIsNone(_held_evidence_candidate(state))


class FinishCarryTests(unittest.TestCase):
    ANSWER = ("**Answer:** The latest ferry is the "
              "**08:15 departure, arriving at 09:40**.\n\n"
              "- **Land at the port:** 09:40\n"
              "- **Reach the office:** 10:25 (45 minutes "
              "after landing)\n"
              "- **Buffer before the 12:00 meeting:** "
              "95 minutes")

    def test_compacted_stub_cannot_park_pending(self):
        stub = self.ANSWER[:160] + " …[earlier reply compacted]"
        state = _state(
            "Which is the latest ferry I can take, and "
            "when do I land and reach the office?",
            messages=[{"role": "assistant",
                       "content": stub}],
            pending_finish={"summary": self.ANSWER,
                            "outputs": []})
        reply, units = _deliverable_reply(state)
        self.assertEqual(reply, self.ANSWER)
        self.assertTrue(all("compacted" not in u
                            for u in units))
        self.assertIsNone(
            degenerate_finish(state, self.ANSWER, []))

    def test_untruncated_units_still_must_carry(self):
        state = _state(
            "Which is the latest ferry I can take?",
            messages=[{"role": "assistant",
                       "content": self.ANSWER}])
        bad = degenerate_finish(
            state, "I worked out the ferry times.", [])
        self.assertIsNotNone(bad)
        self.assertIn("does not carry it", bad)

    def test_table_header_is_structure(self):
        units = _deliverable_units(
            "| Name | Chain | Amount |\n"
            "|---|---|---|\n"
            "| Bola | Ethereum | 0.75 |\n"
            "| Ingrid | Solana | 12.4 |")
        self.assertEqual(len(units), 2)
        self.assertTrue(all("Name" not in u for u in units))


class SilentDedupeTests(unittest.TestCase):
    def _table_state(self, summary_note=""):
        root = tempfile.mkdtemp(prefix="lille-d-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "messy.txt"), "w") as f:
            f.write("Ada - Base: 1.5\n"
                    "name: Ben, chain = Solana, amount 3\n"
                    "Ada - Base: 1.5\n")
        with open(os.path.join(root, "clean.md"), "w") as f:
            f.write("| Name | Chain | Amount |\n"
                    "|---|---|---|\n"
                    "| Ada | Base | 1.5 |\n"
                    "| Ben | Solana | 3 |\n")
        steps = [Step(1, "tool", "read_file",
                      '{"path": "messy.txt"}', "rows",
                      result_full="rows")]
        state = _state(
            "Turn the list in messy.txt into a clean "
            "markdown table with columns Name, Chain, "
            "Amount.",
            steps=steps, produced=["clean.md"],
            task_dir=root)
        summary = ("| Name | Chain | Amount |\n"
                   "|---|---|---|\n"
                   "| Ada | Base | 1.5 |\n"
                   "| Ben | Solana | 3 |" + summary_note)
        return state, summary

    def test_silent_dedupe_named(self):
        state, summary = self._table_state()
        got = _silently_deduped_row(
            state, summary, ["clean.md"])
        self.assertIsNotNone(got)
        self.assertIn("Ada", got[0])
        self.assertEqual(got[1], 1)

    def test_flagged_dedupe_passes(self):
        state, summary = self._table_state(
            "\nNote: Ada's row was a duplicate in the "
            "source, kept once.")
        self.assertIsNone(_silently_deduped_row(
            state, summary, ["clean.md"]))

    def test_deterministic_close_appends_flag(self):
        state, summary = self._table_state()
        rejection, corrected, park = _check(
            state, summary, ["clean.md"])
        self.assertIsNone(rejection)
        self.assertIsNone(park)
        self.assertIn("duplicate row", corrected)
        self.assertIn("Ada", corrected)


class RangeEndTests(unittest.TestCase):
    TASK = ("A seminar runs 09:30-11:00 Accra time. "
            "What time is that in Berlin and in Dubai "
            "on 14 March 2027?")
    STARTS_ONLY = ("**Results:**\n"
                   "- **Accra (GMT, UTC+0):** 09:30\n"
                   "- **Berlin (CET, UTC+1):** 10:30\n"
                   "- **Dubai (GST, UTC+4):** 13:30")

    def test_starts_only_bounces(self):
        state = _state(self.TASK)
        bad = _schedule_range_end_missing(
            state, self.STARTS_ONLY)
        self.assertIsNotNone(bad)
        self.assertIn("90 minutes", bad)
        self.assertEqual(
            _schedule_range_ends(state, self.STARTS_ONLY),
            [("Accra", "11:00"), ("Berlin", "12:00"),
             ("Dubai", "15:00")])

    def test_deterministic_close_completes_ends(self):
        state = _state(self.TASK)
        rejection, corrected, park = _check(
            state, self.STARTS_ONLY)
        self.assertIsNone(rejection)
        self.assertIsNone(park)
        self.assertIn("Berlin ends 12:00", corrected)
        self.assertIn("Dubai ends 15:00", corrected)

    def test_both_ends_pass(self):
        state = _state(self.TASK)
        summary = ("- **Accra (GMT, UTC+0):** "
                   "09:30-11:00\n"
                   "- **Berlin (CET, UTC+1):** "
                   "10:30-12:00\n"
                   "- **Dubai (GST, UTC+4):** "
                   "13:30-15:00")
        self.assertIsNone(
            _schedule_range_end_missing(state, summary))

    def test_single_instant_unaffected(self):
        state = _state(
            "A call is at 09:30 Accra time. What time "
            "is that in Berlin and in Dubai on "
            "14 March 2027?")
        self.assertIsNone(_schedule_range_end_missing(
            state, self.STARTS_ONLY))

    def test_event_times_are_not_conversions(self):
        state = _state(
            "Flights: 07:00-08:05, 09:30-10:35. Which "
            "is the latest I can take?")
        summary = ("- **Land:** 10:35\n"
                   "- **Reach the venue:** 11:20\n"
                   "- **Buffer:** 100 minutes")
        self.assertIsNone(
            _schedule_range_end_missing(state, summary))


if __name__ == "__main__":
    unittest.main()
