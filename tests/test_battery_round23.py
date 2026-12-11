"""v1.0.38 tests — battery round 23 + battery #2/#3 fix
classes (releases/lille-1.0.37/battery2/GRADE2.md,
battery3/GRADE3.md), pinned by SHAPE with held-out novel
phrasings. Every loosening carries an honesty guard:

1. CANONICAL-ANSWERS FINISH SCOPE: answered address
   items owe no deadline/figure field; a status 200
   beside a loaded address is grounded; the answered
   addresses close deterministically. Guard: a named
   research item without a field, and an invented
   price of 200, still bounce; a claim-verdict task
   earns no address close.
2. HELD-EVIDENCE CLOSE TIMING: stalled opens after
   loaded evidence earn the mid-run close. Guard: a
   run still gathering successfully earns nothing.
3. LONG-PROSE DELIVERABLE CARRY: a reply describing a
   produced file does not deadlock the file's own
   content; paragraph prose earns the candidate;
   list/heading numbering, ratios, ranges, thresholds
   and parentheticals are structure, not figures or
   calculations; a fixture-stated figure paraphrased
   as a count, and a total computed from grounded
   stated figures, land. Guard: a reply list naming no
   produced file still must be carried; a genuine
   calculation contradiction and an invented total
   still bounce; scratch prose earns no candidate.
4. FIXTURE-SOURCED ITEMS + FIGURE SCOPE: task-named
   form fields are not unsourced research items;
   demand words match as words ("accounts" is not
   "count"). Guard: an invented item named nowhere in
   the task, and a genuine figure demand, still bounce.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _canonical_answers_candidate,
    _held_evidence_candidate, _items_missing_fields,
    _number_demanded, _prose_deliverable_candidate,
    _ungrounded_numbers, degenerate_finish,
    number_contradiction, unsourced_items)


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


class CanonicalAnswersScopeTests(unittest.TestCase):
    def test_address_items_owe_no_field(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://example.org/data.json "
            "URL: https://example.org/data.json TEXT {}")
        state = _state(
            "Which addresses answer for the registry?",
            messages=msgs)
        summary = ("Addresses that answered:\n"
                   "- https://example.org/data.json\n"
                   "- https://mirror.example.net/data.json")
        self.assertEqual(
            _items_missing_fields(summary, state), [])

    def test_named_research_item_still_owes_field(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://grants.example.org "
            "URL: https://grants.example.org TEXT "
            "Aurora Fund supports open tools.")
        state = _state(
            "Find grant programmes with deadlines.",
            messages=msgs)
        missing = _items_missing_fields(
            "- **Aurora Fund** — supports open tools.",
            state)
        self.assertTrue(missing)

    def test_status_200_grounded_beside_loaded_address(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://example.org/x "
            "URL: https://example.org/x TEXT hello")
        state = _state("Which addresses answer?",
                       messages=msgs)
        self.assertEqual(_ungrounded_numbers(
            "The address https://example.org/x answered "
            "with status 200.", state, []), [])

    def test_invented_price_200_still_ungrounded(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://shop.example.org "
            "URL: https://shop.example.org TEXT shoes")
        state = _state("How much are the shoes?",
                       messages=msgs)
        self.assertIn("200", _ungrounded_numbers(
            "The shoes cost 200.", state, []))

    def test_canonical_candidate_closes(self):
        steps = [
            Step(1, "tool", "browser_open",
                 "url='https://fluidwallet.dpdns.org/names.json'",
                 "BROWSER_OK opened",
                 result_full="BROWSER_OK opened "
                 "https://fluidwallet.dpdns.org/names.json"),
            Step(2, "tool", "browser_open",
                 "url='https://fluid-wallet.pages.dev/names.json'",
                 "BROWSER_OK opened",
                 result_full="BROWSER_OK opened "
                 "https://fluid-wallet.pages.dev/names.json"),
        ]
        state = _state(
            "Is the registry reachable from more than one "
            "address? Tell me which addresses answer.",
            steps=steps)
        cand = _canonical_answers_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("fluidwallet.dpdns.org", cand[0])
        self.assertIn("fluid-wallet.pages.dev", cand[0])
        self.assertNotIn("200", cand[0])

    def test_claim_verdict_task_earns_no_address_close(self):
        steps = [Step(
            1, "tool", "browser_open",
            "url='https://fluidwallet.dpdns.org/names.json'",
            "BROWSER_OK opened",
            result_full="BROWSER_OK opened "
            "https://fluidwallet.dpdns.org/names.json")]
        state = _state(
            "Is the claim that the registry holds 42 names "
            "true?", steps=steps)
        self.assertIsNone(
            _canonical_answers_candidate(state))


class HeldEvidenceTimingTests(unittest.TestCase):
    def _steps(self, tail):
        steps = [Step(
            1, "tool", "browser_open",
            "url='https://grants.example.org/list'",
            "BROWSER_OK opened",
            result_full="BROWSER_OK opened "
            "https://grants.example.org/list URL: "
            "https://grants.example.org/list TEXT\n"
            "Aurora Grant programme funds open source "
            "software, applications rolling.\n"
            "Beacon Grant programme funds open source "
            "maintainers, deadline stated on its page.")]
        steps += tail
        return steps

    def test_stalled_opens_earn_close(self):
        tail = [
            Step(2, "tool", "browser_open",
                 "url='https://denied.example.org/'",
                 "SENTINEL DENIED",
                 result_full="SENTINEL DENIED: domain"),
            Step(3, "tool", "browser_open",
                 "url='https://dead.example.org/'",
                 "error: page failed to load",
                 result_full="error: the page failed to "
                 "load — chrome-error://chromewebdata/"),
        ]
        state = _state(
            "Find grant programmes that fund open-source "
            "software, at least two, with deadlines.",
            steps=self._steps(tail))
        self.assertIsNotNone(_held_evidence_candidate(
            state, earned_only=True))

    def test_still_gathering_earns_nothing(self):
        state = _state(
            "Find grant programmes that fund open-source "
            "software, at least two, with deadlines.",
            steps=self._steps([]))
        self.assertIsNone(_held_evidence_candidate(
            state, earned_only=True))


class LongProseCarryTests(unittest.TestCase):
    PITCH = ("# Launch Talk\n\n"
             "I built this tool for market women who sell "
             "from their phones every single day here.\n\n"
             "It keeps their records safe when the network "
             "drops and the power goes out at night.\n\n"
             "That is the whole promise, plain and simple, "
             "and it already works on cheap phones today.\n\n"
             "Give it one market day and the records will "
             "speak for themselves, every sale accounted "
             "for, nothing lost when the light goes.\n")

    def test_paragraph_prose_earns_candidate(self):
        state = _state(
            "Read facts.md in your workspace. Write my "
            "spoken pitch for the launch talk.")
        with open(os.path.join(state["task_dir"],
                               "pitch.md"), "w") as f:
            f.write(self.PITCH)
        state["produced"] = ["pitch.md"]
        cand = _prose_deliverable_candidate(state)
        self.assertIsNotNone(cand)
        self.assertEqual(cand[1], ["pitch.md"])

    def test_scratch_prose_earns_nothing(self):
        state = _state(
            "Read facts.md in your workspace. Write my "
            "spoken pitch for the launch talk.")
        with open(os.path.join(state["task_dir"],
                               "notes.md"), "w") as f:
            f.write("Lorem ipsum dolor sit amet " * 40)
        state["produced"] = ["notes.md"]
        self.assertIsNone(_prose_deliverable_candidate(state))

    def test_describing_reply_does_not_deadlock_file(self):
        state = _state(
            "Read facts.md in your workspace. Write the "
            "submission summary for this entry.")
        content = ("# Entry Summary\n\n"
                   "- **Track**: Tools for traders\n"
                   "- **What it does**: records sales "
                   "offline and syncs later\n"
                   "- **Result**: every record kept\n")
        with open(os.path.join(state["task_dir"],
                               "summary.md"), "w") as f:
            f.write(content)
        state["produced"] = ["summary.md"]
        state["messages"] = [{
            "role": "assistant",
            "content": "The summary has been written to "
                       "**summary.md**. It presents the "
                       "entry with:\n\n"
                       "- A clear overview section\n"
                       "- A results section\n"
                       "- A technical section"}]
        rejection, _c, park = _check(
            state, content, ["summary.md"])
        self.assertIsNone(rejection)
        self.assertIsNone(park)

    def test_reply_list_without_file_still_must_carry(self):
        state = _state("List the three colours.")
        state["messages"] = [{
            "role": "assistant",
            "content": "- crimson red\n- forest green\n"
                       "- ocean blue"}]
        got = degenerate_finish(
            state, "I listed the colours for you.", [])
        self.assertIsNotNone(got)

    def test_structure_numbers_are_not_figures(self):
        state = _state("Write the summary.")
        summary = ("1. **First** step\n2. **Second** step\n"
                   "Prizes: $50 (1st) / $30 (2nd)\n"
                   "### 3. Closing\n")
        bad = _ungrounded_numbers(summary, state, [])
        self.assertNotIn("2", bad)
        self.assertNotIn("3", bad)

    def test_compound_notations_are_not_calculations(self):
        state = _state("Write the build plan.")
        summary = ("- 2-of-3 multisig for escrow\n"
                   "- Fee split 60/40, settled at $2 marks\n"
                   "- Floor $0.30–$0.50 global, $0.10 "
                   "stretch\n")
        state["messages"] = [{
            "role": "assistant",
            "content": "- Escrow core (2-of-3 bounded)\n"
                       "- Fee ledger reconciles 60/40\n"
                       "- Floor holds at $0.30–$0.50"}]
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_genuine_contradiction_still_bounces(self):
        state = _state("What is the fee on $3,000?")
        state["messages"] = [{
            "role": "assistant",
            "content": "0.5% of $3,000 = $15, capped "
                       "at $2, so the fee is $2."}]
        got = number_contradiction(
            "On $3,000 the fee is $15.", state)
        self.assertIsNotNone(got)

    def test_computed_total_from_grounded_figures(self):
        msgs = tool_obs(
            "read_file",
            "Three packs, $5 each: prompts, hooks, "
            "calendar.")
        state = _state("Write the sales copy.",
                       messages=msgs)
        self.assertEqual(_ungrounded_numbers(
            "3 packs at $5 each — $15 for all three.",
            state, []), [])
        self.assertIn("99", _ungrounded_numbers(
            "3 packs at $5 each — $99 for all three.",
            state, []))


class FixtureItemsAndFigureScopeTests(unittest.TestCase):
    def test_task_named_fields_not_unsourced(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://fund.example.org "
            "URL: https://fund.example.org TEXT awards")
        state = _state(
            "Fill the form: project name, short "
            "description, what are you building, amount "
            "requested.",
            messages=msgs)
        summary = ("- **Project name:** Lubrica\n"
                   "- **Short description:** routing\n"
                   "- **What are you building:** escrow\n")
        self.assertEqual(unsourced_items(summary, state), [])

    def test_invented_item_still_unsourced(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://fund.example.org "
            "URL: https://fund.example.org TEXT Aurora "
            "Fund awards")
        state = _state(
            "Find grant programmes with deadlines.",
            messages=msgs)
        summary = ("- **Aurora Fund** — awards\n"
                   "- **Zephyr Quantum Trust** — awards\n")
        self.assertIn("Zephyr Quantum Trust",
                      unsourced_items(summary, state))

    def test_accounts_is_not_a_count_demand(self):
        self.assertFalse(_number_demanded(
            "Are people creating accounts and failing to "
            "land? What is actually wrong?"))
        self.assertTrue(_number_demanded(
            "How many accounts were created?"))


if __name__ == "__main__":
    unittest.main()
