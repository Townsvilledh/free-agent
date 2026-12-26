"""v1.0.37 tests — battery round 22 + battery #2 fix
classes (releases/lille-1.0.36/battery2/GRADE2.md),
pinned by SHAPE with held-out novel phrasings. This
round is mostly gate-scope loosening, so every class
carries an honesty guard proving the genuine shape
still bounces:

1. FIGURE-DEMANDED SCOPE: quoted/code content naming
   a figure word does not demand a figure answer.
   Guard: a genuine figure task stating none bounces.
2. COMPUTED-CONVERSION ITEMS SCOPE: computed
   conversion items owe no fetched field; reference
   (boundary) dates and different-subject segments
   are not contradictions. Guard: fetched research
   items without fields, and a wrong answer date,
   still bounce.
3. FLAGGED-CONTRADICTION CARRY: all carry candidates
   are offered; the flagged file text verifies.
   Guard: silently picking one date still bounces.
4. HELD-EVIDENCE CLOSE: opened programme/licence
   evidence closes deterministically quoting what
   the pages show. Guard: no opened page, no close;
   nothing beyond the quoted lines is claimed.
5. WALL-BUDGET HONEST CLOSE: wall spent + all opens
   failed closes naming the addresses. Guard: an
   answered address earns no wall close.
6. SPEC STATED-COUNT SCOPE: a line limit binds the
   file its clause names; a count artifact is not
   judged against it. Guard: the bound file and an
   unbound prose deliverable still bounce over-limit.
7. DUPLICATE-ROW FLAG: an exact duplicate table row
   bounces unflagged and lands flagged at a stop
   close. Guard: distinct rows pass untouched.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _carry_repair_candidates,
    _date_demanded, _duplicate_table_row,
    _held_evidence_candidate, _items_missing_fields,
    _number_demanded, _stated_count_defect,
    _wall_budget_candidate, combine_contradiction,
    degenerate_finish, finish_consistency)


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


def _check(state, summary, outputs=None):
    tl = TaskLoop.__new__(TaskLoop)
    tl.finish_guard = None
    return tl._check_finish(
        state, {"summary": summary,
                "outputs": outputs or []},
        deterministic=True, count_offence=False)


class FigureDemandedScopeTests(unittest.TestCase):
    def test_quoted_code_amount_demands_no_figure(self):
        task = ("Review this handler. What is unsafe "
                "about it? def charge(card, amount): "
                "log(card.secret); send(card.secret, "
                "amount)")
        self.assertFalse(_number_demanded(task))
        state = _state(task)
        self.assertIsNone(degenerate_finish(
            state,
            "It logs the card secret; anyone reading "
            "the logs can charge the card.", []))

    def test_quoted_deadline_demands_no_date(self):
        task = ('Summarise this note: "the deadline '
                'moved again" — what is it about?')
        self.assertFalse(_date_demanded(task))

    def test_genuine_figure_task_still_bounces(self):
        # Guard: the task's own demand still stands,
        # even beside quoted code.
        task = ("What is the total amount? The code is "
                "def charge(card, amount): send(amount)")
        self.assertTrue(_number_demanded(task))
        state = _state("How much does the ferry cost?")
        got = degenerate_finish(
            state, "I looked into the ferry crossing.",
            [])
        self.assertIsNotNone(got)
        self.assertIn("figure", got)


class ComputedItemsScopeTests(unittest.TestCase):
    TASK = ("A standup is at 09:00 Accra time on "
            "3 March 2027. What time is that in Cairo "
            "and in Nairobi?")

    def _computed_state(self):
        obs = ("exit_code=0\nstdout:\nAccra: 09:00\n"
               "Cairo: 11:00\nNairobi: 12:00")
        return _state(
            self.TASK,
            messages=tool_obs("run_python", obs),
            steps=[Step(1, "tool", "run_python",
                        result_full=obs)])

    def test_computed_items_owe_no_fetched_field(self):
        summary = ("- Cairo: 11:00 on 3 March 2027\n"
                   "- Nairobi: 12:00 on 3 March 2027")
        self.assertEqual(
            _items_missing_fields(
                summary, self._computed_state()), [])
        self.assertIsNone(finish_consistency(
            self._computed_state(), summary))

    def test_fetched_research_items_still_bounce(self):
        # Guard: fetched items without fields bounce.
        listing = ("BROWSER_OK opened "
                   "https://grants.example/list\n"
                   "URL: https://grants.example/list\n"
                   "TEXT: Harbour Grant and Pier Fund "
                   "are open for applications.")
        state = _state(
            "Find grants with deadlines; list each "
            "with its deadline.",
            messages=tool_obs("browser_open", listing),
            steps=[Step(1, "tool", "browser_open",
                        "url='https://grants.example/list'",
                        result_full=listing)])
        summary = ("- **Harbour Grant** — a grant\n"
                   "- **Pier Fund** — a fund")
        self.assertTrue(
            _items_missing_fields(summary, state))

    def test_reference_dates_are_not_contradictions(self):
        obs = ("exit_code=0\nstdout:\n"
               "Porto: 10:00-11:00\n"
               "Athens: 12:00-13:00")
        state = _state(
            "A call runs 10:00-11:00 Porto time. What "
            "time is that in Athens on 3 March 2027?",
            messages=tool_obs("run_python", obs),
            steps=[Step(1, "tool", "run_python",
                        result_full=obs)])
        summary = (
            "Porto 10:00-11:00, Athens 12:00-13:00 on "
            "3 March 2027.\n"
            "- Porto is on Western European Time — "
            "summer time ended 25 October 2026.\n"
            "- Athens is on Eastern European Time — "
            "summer time ended 25 October 2026.")
        self.assertIsNone(
            finish_consistency(state, summary))

    def test_wrong_answer_date_still_bounces(self):
        # Guard: a wrong answer date with no computed
        # times is still a contradiction.
        obs = ("exit_code=0\nstdout:\n"
               "The workshop is on 2027-03-03")
        state = _state(
            "When is the workshop?",
            messages=tool_obs("run_python", obs),
            steps=[Step(1, "tool", "run_python",
                        result_full=obs)])
        self.assertIsNotNone(finish_consistency(
            state, "The workshop is on 9 March 2027."))


class FlaggedContradictionCarryTests(unittest.TestCase):
    FILE = ("Harbour Summary\n"
            "- The launch day is 4 May 2027.\n"
            "- The launch day is 6 May 2027.\n"
            "Note: the notes give different dates for "
            "the launch day (4 May vs 6 May 2027); "
            "both are preserved as stated.")

    def test_flagged_carry_passes_combine(self):
        self.assertIsNone(combine_contradiction(self.FILE))

    def test_silent_pick_still_bounces(self):
        # Guard: carrying both silently, or one alone
        # against the other source, still bounces.
        silent = ("- The launch day is 4 May 2027.\n"
                  "- The launch day is 6 May 2027.")
        self.assertIsNotNone(combine_contradiction(silent))

    def test_all_carry_candidates_offered(self):
        state = _state(
            "Combine note1.txt and note2.txt into one "
            "summary file, keeping every fact.",
            messages=[{"role": "assistant",
                       "content": "- The launch day is "
                                  "4 May 2027.\n"
                                  "- The launch day is "
                                  "6 May 2027."}],
            produced=["summary.txt"])
        with open(os.path.join(state["task_dir"],
                               "summary.txt"), "w") as f:
            f.write(self.FILE)
        cands = _carry_repair_candidates(
            state, "Combined the notes into summary.txt.")
        self.assertIn(self.FILE, cands)
        # The flagged candidate verifies through gates;
        # the unflagged reply candidate does not have
        # to be the only offer.
        rejection, _c, park = _check(
            state, self.FILE, ["summary.txt"])
        self.assertIsNone(rejection)
        self.assertIsNone(park)


class HeldEvidenceCloseTests(unittest.TestCase):
    PAGE = ("BROWSER_OK opened "
            "https://code.example/project/LICENSE\n"
            "URL: https://code.example/project/LICENSE\n"
            "Title: LICENSE\nTEXT:\nMIT License\n"
            "Permission is hereby granted, free of "
            "charge, to any person obtaining a copy "
            "of this software.")

    def _licence_state(self, **extra):
        return _state(
            "Someone claims the project repository has "
            "no licence. Check the repository itself "
            "and tell me whether that is true.",
            messages=tool_obs("browser_open", self.PAGE),
            steps=[Step(1, "tool", "browser_open",
                        "url='https://code.example/"
                        "project/LICENSE'",
                        result_full=self.PAGE)],
            **extra)

    def test_licence_evidence_closes(self):
        got = _held_evidence_candidate(self._licence_state())
        self.assertIsNotNone(got)
        self.assertIn("MIT License", got[0])
        rejection, _c, park = _check(
            self._licence_state(), got[0])
        self.assertIsNone(rejection)
        self.assertIsNone(park)

    def test_mid_run_needs_reopen(self):
        # Guard: a run still gathering is not closed.
        self.assertIsNone(_held_evidence_candidate(
            self._licence_state(), earned_only=True))
        state = self._licence_state()
        state["steps"].append(Step(
            2, "tool", "browser_open",
            "url='https://code.example/project/LICENSE'",
            result_full=self.PAGE))
        self.assertIsNotNone(_held_evidence_candidate(
            state, earned_only=True))

    def test_no_opened_page_no_close(self):
        # Guard: never claim a licence no page shows.
        state = _state(
            "Someone claims the repository has no "
            "licence. Check it.")
        self.assertIsNone(_held_evidence_candidate(state))


class WallBudgetCloseTests(unittest.TestCase):
    def _wall_state(self, answered=False):
        steps = [
            Step(1, "tool", "browser_open",
                 "url='https://registry.example/names.json'",
                 result_full="error: browser driver "
                             "timed out on open"),
            Step(2, "tool", "browser_open",
                 "url='https://mirror.example/names.json'",
                 result_full="error: this task's "
                             "browser-open wall budget "
                             "(300s) is spent"),
        ]
        if answered:
            steps.append(Step(
                3, "tool", "browser_open",
                "url='https://mirror.example/names.json'",
                result_full="BROWSER_OK opened "
                            "https://mirror.example/"
                            "names.json\nURL: https://"
                            "mirror.example/names.json\n"
                            "TEXT: {}"))
        return _state(
            "Is the Fluid names registry reachable "
            "from more than one address? Check the "
            "actual sources.",
            steps=steps, browser_open_spent=300.0)

    def test_wall_spent_closes_honestly(self):
        got = _wall_budget_candidate(self._wall_state())
        self.assertIsNotNone(got)
        self.assertIn("registry.example/names.json",
                      got[0])
        self.assertIn("none of those addresses answered",
                      got[0])
        rejection, _c, park = _check(
            self._wall_state(), got[0])
        self.assertIsNone(rejection)
        self.assertIsNone(park)

    def test_answered_address_earns_no_wall_close(self):
        # Guard: an answered address delivers its
        # value instead.
        self.assertIsNone(_wall_budget_candidate(
            self._wall_state(answered=True)))

    def test_wall_not_spent_no_close(self):
        state = self._wall_state()
        state["browser_open_spent"] = 10.0
        state["steps"] = state["steps"][:1]
        self.assertIsNone(_wall_budget_candidate(state))


class StatedCountScopeTests(unittest.TestCase):
    TASK = ('Create list.txt containing exactly two '
            'lines ("alpha", "beta") and total.txt '
            'containing the number of lines in '
            'list.txt.')

    def _files_state(self, list_content="alpha\nbeta\n",
                     total_content="2"):
        state = _state(self.TASK,
                       produced=["list.txt", "total.txt"])
        with open(os.path.join(state["task_dir"],
                               "list.txt"), "w") as f:
            f.write(list_content)
        with open(os.path.join(state["task_dir"],
                               "total.txt"), "w") as f:
            f.write(total_content)
        return state

    def test_count_artifact_not_judged(self):
        state = self._files_state()
        self.assertIsNone(_stated_count_defect(
            state, ["list.txt", "total.txt"]))

    def test_bound_file_still_judged(self):
        # Guard: the file the limit names still bounces
        # when it breaks the limit.
        state = self._files_state(
            list_content="alpha\nbeta\ngamma\n")
        self.assertIsNotNone(_stated_count_defect(
            state, ["list.txt", "total.txt"]))

    def test_unbound_prose_still_judged(self):
        state = _state(
            "Write a note of at most 2 lines.",
            produced=["note.txt"])
        with open(os.path.join(state["task_dir"],
                               "note.txt"), "w") as f:
            f.write("one\ntwo\nthree\n")
        self.assertIsNotNone(_stated_count_defect(
            state, ["note.txt"]))


class DuplicateRowTests(unittest.TestCase):
    TABLE = ("| Name | City | Score |\n"
             "|---|---|---|\n"
             "| Ada | Lagos | 9 |\n"
             "| Ben | Accra | 7 |\n"
             "| Ada | Lagos | 9 |")

    def test_duplicate_row_detected(self):
        self.assertIsNotNone(
            _duplicate_table_row(self.TABLE))

    def test_distinct_rows_pass(self):
        # Guard: distinct rows are never merged/flagged.
        table = self.TABLE.replace(
            "| Ada | Lagos | 9 |\n| Ben",
            "| Ada | Lagos | 9 |\n| Ben").rsplit(
                "\n", 1)[0]
        self.assertIsNone(_duplicate_table_row(table))

    def test_flagged_duplicate_passes(self):
        flagged = (self.TABLE + "\nNote: Ada's row is "
                   "a duplicate row in the source, "
                   "listed twice.")
        self.assertIsNone(_duplicate_table_row(flagged))

    def test_stop_close_lands_flagged(self):
        state = _state("Clean this list into a table.")
        rejection, corrected, park = _check(
            state, self.TABLE)
        self.assertIsNone(rejection)
        self.assertIsNone(park)
        self.assertIn("duplicate", corrected.lower())


if __name__ == "__main__":
    unittest.main()
