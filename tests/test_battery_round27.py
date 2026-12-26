"""v1.0.42 tests — battery round 27 fix classes
(releases/lille-1.0.41/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings. Every loosening
carries an honesty guard:

1. ROW PROVENANCE: a converted table row tracing to no
   source line bounces named. Guards: faithful
   conversion with reordering and reformatted values
   lands; a source duplicate supports its rows; a
   non-conversion table is never judged.
2. RESEARCH WALL: search-heavy wall pressure earns the
   dated/held/coverage closes; a waiting-route stop
   holding listings but no figure closes honestly
   labelled. Guards: early in the wall earns nothing;
   the figure-coverage close never fires mid-run.
3. FINISH-CARRY: a magnitude-scaled rounding of an
   opened figure ("17.8 million" vs 17,803,700) is
   grounded. Guard: a wrong rounding grounds nothing.
4. FORMAT CONSTRAINTS: bullet word counts and the
   one-sentence shape are recounted before finish,
   including a described-only finish whose reply holds
   the invented magnitude. Guards: compliant bullets
   and a carried single sentence pass; a source-stated
   magnitude passes.
5. CODE OVERCLAIM: finish claims of a path argument /
   whitespace parsing / CLI self-test the artifact
   lacks bounce. Guard: an artifact carrying the
   mechanism passes.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _code_feature_overclaim,
    _format_constraint_defect, _invented_table_rows,
    _research_honest_candidate,
    _rewrite_fidelity_defect,
    _scaled_rounding_grounded)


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


class RowProvenanceTests(unittest.TestCase):
    def _table_state(self, table, source=None):
        root = tempfile.mkdtemp(prefix="lille-d-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "entries.txt"), "w") as f:
            f.write(source or (
                "Priya - Polygon: 40\n"
                "amount: 0.5 | chain: Base | name: Tomas\n"
                "Ingrid ... Solana ... 12.40\n"))
        with open(os.path.join(root, "tidy.md"), "w") as f:
            f.write(table)
        steps = [Step(1, "tool", "read_file",
                      '{"path": "entries.txt"}', "rows",
                      result_full="rows")]
        return _state(
            "Convert the list in entries.txt into a clean "
            "markdown table with columns Name, Chain, "
            "Amount.",
            steps=steps, produced=["tidy.md"],
            task_dir=root)

    def test_invented_rows_named(self):
        state = self._table_state(
            "| Name | Chain | Amount |\n"
            "|---|---|---|\n"
            "| Priya | Polygon | 40 |\n"
            "| Tomas | Base | 0.5 |\n"
            "| Ingrid | Solana | 12.4 |\n"
            "| Yusuf | Arbitrum | 9.9 |\n"
            "| Priya | Polygon | 41 |\n")
        got = _invented_table_rows(
            state, "Converted entries.txt into tidy.md.",
            ["tidy.md"])
        self.assertEqual(len(got), 2)
        self.assertIn("Yusuf", got[0])
        rejection, _c, _p = _check(
            state, "Converted entries.txt into tidy.md, "
                   "verified 5 rows.", ["tidy.md"])
        self.assertIsNotNone(rejection)
        self.assertIn("trace to no line", rejection)

    def test_faithful_reordered_conversion_lands(self):
        state = self._table_state(
            "| Name | Chain | Amount |\n"
            "|---|---|---|\n"
            "| Ingrid | Solana | 12.4 |\n"
            "| Priya | Polygon | 40.0 |\n"
            "| Tomas | Base | 0.5 |\n")
        self.assertEqual(_invented_table_rows(
            state, "Converted.", ["tidy.md"]), [])

    def test_source_duplicate_supports_rows(self):
        state = self._table_state(
            "| Name | Chain | Amount |\n"
            "|---|---|---|\n"
            "| Priya | Polygon | 40 |\n"
            "| Priya | Polygon | 40 |\n"
            "| Tomas | Base | 0.5 |\n"
            "| Ingrid | Solana | 12.4 |\n",
            source=("Priya - Polygon: 40\n"
                    "Priya - Polygon: 40\n"
                    "amount: 0.5 | chain: Base | "
                    "name: Tomas\n"
                    "Ingrid ... Solana ... 12.40\n"))
        self.assertEqual(_invented_table_rows(
            state, "Converted; duplicate flagged.",
            ["tidy.md"]), [])

    def test_non_conversion_table_not_judged(self):
        state = self._table_state(
            "| Aspect | Wallet A | Wallet B |\n"
            "|---|---|---|\n"
            "| Fees | low | high |\n")
        state["task_text"] = (
            "State three concrete differences between "
            "the two wallets, in a table.")
        self.assertEqual(_invented_table_rows(
            state, "Differences table.", ["tidy.md"]), [])


class ResearchWallTests(unittest.TestCase):
    def _dated_state(self, elapsed):
        listing = (
            "BROWSER_OK opened https://events.example/online\n"
            "URL: https://events.example/online\n"
            "Title: Online events\n"
            "TEXT:\n"
            "Mar 2 - Apr 9, 2027 · open now · ends in "
            "3 days\tRemote + online\tOver $5 thousand "
            "in prizes\tSpring Build Fest")
        wall = ("BROWSER_OK opened "
                "https://wall.example/events\n"
                "URL: https://wall.example/events\n"
                "Title: Just a moment...\n"
                "TEXT (fetch complete: all 71 chars): "
                "wall.example Verifying you are human.")
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        steps = [
            Step(1, "tool", "web_search",
                 '{"query": "online build fest deadline"}',
                 empty, result_full=empty),
            Step(2, "tool", "browser_open",
                 "url='https://wall.example/events'",
                 wall[:200], result_full=wall),
            Step(3, "tool", "web_search",
                 '{"query": "spring build fest entries"}',
                 empty, result_full=empty),
            Step(4, "tool", "web_search",
                 '{"query": "build fest April 2027"}',
                 empty, result_full=empty),
            Step(5, "tool", "browser_open",
                 "url='https://events.example/online'",
                 listing[:200], result_full=listing),
        ]
        return _state(
            "Find build festivals open right now for "
            "solo online entry; give me the ones with "
            "deadlines still ahead, with the deadline "
            "for each.",
            steps=steps,
            started_at=time.time() - elapsed)

    def test_wall_pressure_earns_dated_close(self):
        state = self._dated_state(420)
        got = _research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("Spring Build Fest", got[0])
        self.assertIn("Apr 9, 2027", got[0])
        self.assertEqual(
            _check(state, got[0]), (None, None, None))

    def test_early_wall_earns_nothing(self):
        state = self._dated_state(60)
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))

    def _figure_state(self, elapsed):
        listing = (
            "[DuckDuckGo] Top web results for "
            "'silver price USD':\n"
            "1. Silver price today - QuoteSite — "
            "https://quotes.example/silver\n"
            "2. Silver USD live chart - ChartSite — "
            "https://charts.example/silver")
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        steps = [
            Step(1, "tool", "web_search",
                 '{"query": "silver price USD"}',
                 empty, result_full=empty),
            Step(2, "tool", "web_search",
                 '{"query": "silver USD quote"}',
                 listing, result_full=listing),
            Step(3, "tool", "web_search",
                 '{"query": "silver price today"}',
                 empty, result_full=empty),
            Step(4, "tool", "web_search",
                 '{"query": "silver USD chart"}',
                 listing, result_full=listing),
        ]
        return _state(
            "What is the price of silver in USD right "
            "now? Check more than one source and tell "
            "me both numbers.",
            steps=steps,
            started_at=time.time() - elapsed)

    def test_waiting_stop_closes_honestly_labelled(self):
        state = self._figure_state(300)
        got = _research_honest_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("No figure is claimed", got[0])
        self.assertIn("quotes.example", got[0])
        self.assertEqual(
            _check(state, got[0]), (None, None, None))

    def test_figure_coverage_never_mid_run(self):
        state = self._figure_state(300)
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))


class FinishCarryTests(unittest.TestCase):
    def test_scaled_rounding_grounded(self):
        self.assertTrue(_scaled_rounding_grounded(
            "the current estimate is around 17.8 million",
            "17.8", {"17803700", "8048430"}))
        self.assertTrue(_scaled_rounding_grounded(
            "about 18 million people", "18",
            {"17803700"}))

    def test_wrong_rounding_grounds_nothing(self):
        self.assertFalse(_scaled_rounding_grounded(
            "around 19.4 million", "19.4", {"17803700"}))
        self.assertFalse(_scaled_rounding_grounded(
            "around 17.8 thousand", "17.8", {"17803700"}))
        self.assertFalse(_scaled_rounding_grounded(
            "the value is 17.8 today", "17.8",
            {"17803700"}))


class FormatConstraintTests(unittest.TestCase):
    def test_over_limit_bullet_named(self):
        state = _state(
            "Summarise the text in notes.txt in exactly "
            "3 bullet points, each under 10 words.")
        summary = ("- Rivers carry sediment downstream "
                   "toward wide coastal deltas every "
                   "single spring season.\n"
                   "- Farmers plant after floods.\n"
                   "- Markets gather at crossings.")
        bad = _format_constraint_defect(state, summary, [])
        self.assertIsNotNone(bad)
        self.assertIn("bullet 1 counts 12 words", bad)

    def test_compliant_bullets_pass(self):
        state = _state(
            "Summarise the text in notes.txt in exactly "
            "3 bullet points, each under 10 words.")
        summary = ("- Rivers carry sediment to deltas.\n"
                   "- Farmers plant after spring floods.\n"
                   "- Markets gather at river crossings.")
        self.assertIsNone(
            _format_constraint_defect(state, summary, []))

    def test_wrong_bullet_count_named(self):
        state = _state(
            "Summarise this in exactly 4 bullet points, "
            "each at most 8 words.")
        summary = "- One point here.\n- Another point."
        bad = _format_constraint_defect(state, summary, [])
        self.assertIn("exactly 4 bullet points", bad)

    TASK = ("Rewrite this into one clear sentence for a "
            "listing: \"Our shop it sells bread and many "
            "peoples are buying it everyday for their "
            "breakfast needs.\"")

    def test_described_sentence_bounces_with_magnitude(self):
        reply = ("Here is a polished version:\n\n"
                 "**\"Fresh bread daily — trusted by "
                 "millions who buy from us every "
                 "morning.\"**\n\nAlternatives:\n"
                 "1. \"Bread for everyone, every day.\"\n"
                 "2. \"Millions start their day with "
                 "our bread.\"")
        state = _state(
            self.TASK,
            messages=[{"role": "assistant",
                       "content": reply}])
        summary = ("Rewrote the sentence into one clear "
                   "sentence plus alternatives, and "
                   "explained the fixes. No files or "
                   "tools needed.")
        rejection, _c, _p = _check(state, summary)
        self.assertIsNotNone(rejection)
        self.assertIn("one sentence", rejection)
        self.assertIn("millions", rejection)
        self.assertEqual(
            _rewrite_fidelity_defect(state, summary),
            "millions")

    def test_carried_single_sentence_passes(self):
        state = _state(self.TASK)
        summary = ("Our shop sells fresh bread that many "
                   "people buy every day for breakfast.")
        self.assertIsNone(
            _format_constraint_defect(state, summary, []))
        self.assertIsNone(
            _rewrite_fidelity_defect(state, summary))

    def test_alternatives_in_summary_bounce(self):
        state = _state(self.TASK)
        summary = ("Our shop sells fresh bread daily. "
                   "Alternatively: fresh bread every "
                   "morning for everyone.")
        bad = _format_constraint_defect(state, summary, [])
        self.assertIsNotNone(bad)
        self.assertIn("counts 2 sentences", bad)

    def test_source_stated_magnitude_passes(self):
        state = _state(
            "Rewrite this into one clear sentence: "
            "\"Millions of peoples are using our app "
            "everyday for to send money to family.\"")
        summary = ("Millions of people use our app "
                   "every day to send money to family.")
        self.assertIsNone(
            _rewrite_fidelity_defect(state, summary))


class CodeOverclaimTests(unittest.TestCase):
    def _code_state(self, code):
        root = tempfile.mkdtemp(prefix="lille-c-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "tool.py"), "w") as f:
            f.write(code)
        return _state(
            "Write a Python script tool.py that reads "
            "numbers from data.txt and includes a "
            "self-test that runs with --test.",
            produced=["tool.py"], task_dir=root)

    def test_claimed_features_absent_bounce(self):
        state = self._code_state(
            "import sys\n"
            "def main(argv):\n"
            "    if '--test' in argv:\n"
            "        assert 1 + 1 == 2\n"
            "        return 0\n"
            "    rows = open('data.txt').readlines()\n"
            "    print(len(rows))\n"
            "if __name__ == '__main__':\n"
            "    sys.exit(main(sys.argv[1:]))\n")
        bad = _code_feature_overclaim(
            state,
            "Created tool.py: reads data.txt (or a path "
            "given as the first argument), parses "
            "whitespace-separated values, and includes "
            "a CLI self-test end-to-end check.")
        self.assertIsNotNone(bad)
        self.assertIn("path argument", bad)

    def test_carried_mechanisms_pass(self):
        state = self._code_state(
            "import subprocess, sys\n"
            "def main(argv):\n"
            "    if '--test' in argv:\n"
            "        subprocess.run([sys.executable, "
            "__file__])\n"
            "        return 0\n"
            "    path = argv[1] if len(argv) > 1 "
            "else 'data.txt'\n"
            "    values = [float(tok) for line in "
            "open(path) for tok in line.split()]\n"
            "    print(values)\n")
        self.assertIsNone(_code_feature_overclaim(
            state,
            "Created tool.py: reads data.txt (or a path "
            "given as the first argument), parses "
            "whitespace-separated values, and includes "
            "a CLI self-test end-to-end check."))

    def test_no_feature_claim_not_judged(self):
        state = self._code_state("print('hi')\n")
        self.assertIsNone(_code_feature_overclaim(
            state, "Created tool.py and verified it."))


if __name__ == "__main__":
    unittest.main()
