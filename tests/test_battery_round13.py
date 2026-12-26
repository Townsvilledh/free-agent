"""v1.0.28 tests — the fix classes of battery round 13
(releases/lille-1.0.27/battery/GRADE.md), pinned by SHAPE:

1. PLAN-CLOSE JUDGES: the items-missing-fields judge
   fires only on runs that fetched externally (a plan's
   own listed items are not research items); the
   dependency strip covers abbreviated "Deps: 9, 10, 11"
   clauses and dependency-graph lines.
2. COUNT EXTRACTION: a number-word + verb ("one else
   has") is a pronoun subject, not a count.
3. FORMAT BOUNCE NAMES THE DEFECT: a plain-text JSON
   reply the validator rejects (amount as a string)
   earns a nudge naming that defect, not a generic one.
4. HEADING/TITLE EVIDENCE: repeated same-page reads with
   the title already in evidence earn a finish steer.
5. ROUTE PACING: a 429 rotates the route's spare model
   (its own quota pool) to lead the next re-probe; a
   repeated 429 rests at least the escalated cooldown,
   not just the minute window's Retry-After.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.config import Config, ProviderCfg
from free_agent.loop import (
    Step, TaskLoop, _count_assertions,
    _format_constrained_finish, _format_reply_defect,
    _items_missing_fields, finish_consistency,
    number_contradiction)
from free_agent.router import Router


def text(content):
    return {"content": content, "tool_calls": None}


def asst(content):
    return {"role": "assistant", "content": content}


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def __call__(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        if self.replies:
            item = self.replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return text("script exhausted")


PLAN = (
    "# Hackathon 3-Day Plan\n\n"
    "## Day 1\n"
    "- **Build the core** — work in focused blocks.\n"
    "- **Every 90min** — take a short break and review.\n"
    "- **Draft the README** — outline the sections.\n\n"
    "## Day 2\n"
    "- **Record the demo video** — walk through the build.\n"
    "- **Polish the build** — fix what the video exposed.\n\n"
    "## Day 3\n"
    "- **Final README pass** — usage examples.\n"
    "- **Submit** — README, demo video, final build.\n")


class PlanCloseJudgeTests(unittest.TestCase):
    def test_no_fetch_no_missing_fields_judgement(self):
        # planning-a's shape: the plan's listed items trace
        # to her own read-back of the plan file; no
        # external fetch happened, so they are not
        # research items missing a deadline/figure.
        state = {"task_text": "Make a day-by-day plan.",
                 "messages": tool_obs("read_file", PLAN)}
        self.assertEqual(
            _items_missing_fields(PLAN, state), [])
        self.assertIsNone(finish_consistency(state, PLAN))

    def test_fetched_run_still_judged(self):
        # Honesty guard: a run that DID fetch externally
        # still has its listed items field-checked.
        obs = ("Top results: Summit Alpha "
               "https://example.org/a\n"
               "Summit Beta https://example.org/b")
        state = {"task_text": "hackathons with deadlines",
                 "messages": tool_obs("web_search", obs)}
        missing = _items_missing_fields(
            "- **Summit Alpha** — a hackathon\n"
            "- **Summit Beta** — another hackathon", state)
        self.assertEqual(
            missing, ["Summit Alpha", "Summit Beta"])

    def test_abbreviated_deps_clause_not_a_calculation(self):
        state = {"task_text": "ordered steps with "
                              "dependencies",
                 "messages": [asst(
                     "Dependency graph: 1 → 2 → 3 → 9\n"
                     "9. Invite beta users\n"
                     "10. Open the programme\n"
                     "11. Announce publicly")]}
        summary = ("9. Invite beta users\n"
                   "10. Open the programme\n"
                   "11. Announce publicly — "
                   "*Deps: 9, 10, 11*")
        self.assertIsNone(
            number_contradiction(summary, state))
        self.assertIsNone(finish_consistency(state, summary))

    def test_graph_line_against_deps_clause(self):
        state = {"task_text": "ordered steps",
                 "messages": [asst(
                     "11. Announce — Deps: 9, 10")]}
        summary = ("Dependency graph: 9 → 10 → 11\n"
                   "11. Announce publicly")
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_real_contradiction_still_bounces(self):
        state = {"task_text": "fee?",
                 "messages": [asst(
                     "On $3,000: 0.5% × $3,000 = $15.00, "
                     "but capped at $2.00 (since $15 > $2)")]}
        bad = number_contradiction(
            "| $3,000 | $15.00 |", state)
        self.assertIsNotNone(bad)


class CountVerbShapeTests(unittest.TestCase):
    def test_number_word_plus_verb_is_not_a_count(self):
        self.assertEqual(_count_assertions(
            "a feature no one else has"), [])
        self.assertEqual(_count_assertions(
            "one has custody of the keys"), [])
        self.assertEqual(_count_assertions(
            "two does not apply here"), [])

    def test_true_counts_still_count(self):
        self.assertTrue(_count_assertions(
            "exactly three concrete differences"))
        self.assertTrue(_count_assertions(
            "one concrete difference stands out"))
        self.assertTrue(_count_assertions(
            "two more names were added"))


FORMAT_TASK = (
    "Give me a JSON object with exactly the keys name, "
    "chain, amount for: 2.5 SOL belonging to Adaeze on "
    "Solana. Nothing else in your reply but the JSON.")
BAD_JSON = ('{"name": "Adaeze", "chain": "Solana", '
            '"amount": "2.5 SOL"}')
GOOD_JSON = ('{"name": "Adaeze", "chain": "Solana", '
             '"amount": 2.5}')


class FormatDefectTests(unittest.TestCase):
    def test_plain_reply_defect_names_the_amount(self):
        state = {"task_text": FORMAT_TASK}
        defect = _format_reply_defect(state, BAD_JSON)
        self.assertIsNotNone(defect)
        self.assertIn("amount", defect)
        self.assertIn("2.5 SOL", defect)
        self.assertIsNone(
            _format_reply_defect(state, GOOD_JSON))
        self.assertIsNone(_format_reply_defect(
            state, "I will produce the JSON shortly."))

    def test_prose_wrapped_defect_named_before_shape(self):
        state = {"task_text": FORMAT_TASK}
        defect = _format_constrained_finish(
            state, "Here it is: " + BAD_JSON)
        self.assertIn("amount", defect)
        self.assertIn("alone", defect)

    def test_nudge_names_defect_and_repair_lands(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([text(BAD_JSON),
                                   text(GOOD_JSON),
                                   text(GOOD_JSON),
                                   text(GOOD_JSON)])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(FORMAT_TASK)
            # The second model call saw a nudge naming
            # the amount defect, not a generic nudge.
            seen = " ".join(
                str(m.get("content") or "")
                for m in model.seen[1])
            self.assertIn("amount", seen)
            self.assertIn("not yet right", seen)
            self.assertEqual(res.status, "done")
            self.assertIn('"amount": 2.5', res.summary)
        finally:
            shutil.rmtree(root, ignore_errors=True)


PAGE_OBS = ("BROWSER_OK opened https://example.com\n"
            "URL: https://example.com/\n"
            "Title: Example Domain\n"
            "TEXT (fetch complete: all 917 chars): "
            "This domain is for use in documentation.")


class HeadingSteerTests(unittest.TestCase):
    def _state(self, reads):
        msgs = []
        for i in range(reads):
            msgs += tool_obs("browser_read", PAGE_OBS,
                             cid=f"c{i}")
        return {"task_text": "Go to example.com and tell "
                             "me exactly what the page's "
                             "main heading says.",
                "messages": msgs, "steps": []}

    def test_repeated_reads_earn_finish_steer(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            loop = TaskLoop(
                model_call=ScriptedModel([text("x")]),
                workspace_root=root)
            state = self._state(3)
            messages = []
            loop._maybe_heading_steer(state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("Example Domain",
                          messages[0]["content"])
            self.assertIn("Finish NOW",
                          messages[0]["content"])
            # Not again until three further reads.
            messages2 = []
            loop._maybe_heading_steer(state, messages2)
            self.assertEqual(messages2, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_no_steer_before_repetition(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            loop = TaskLoop(
                model_call=ScriptedModel([text("x")]),
                workspace_root=root)
            messages = []
            loop._maybe_heading_steer(self._state(2),
                                      messages)
            self.assertEqual(messages, [])
            # A non-heading task never earns it.
            state = self._state(4)
            state["task_text"] = "What does the page say?"
            loop._maybe_heading_steer(state, messages)
            self.assertEqual(messages, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)


def prov(name, models=None, cooldown=60):
    return ProviderCfg(name, "https://example.invalid/v1",
                       "NOPE_KEY", models or ["m"],
                       cooldown_seconds=cooldown)


def cfg_with(providers):
    c = Config()
    c.providers = providers
    return c


class RoutePacingTests(unittest.TestCase):
    def test_429_rotates_spare_to_lead_for_reprobe(self):
        # A rate-limited route still falls through NOW
        # (pinned law — no retry chasing the 429), but
        # the spare model leads the next re-probe: its
        # quota pool is its own.
        clock = [1000.0]
        p = prov("multi", models=["lead-model",
                                  "spare-model"])
        seen_models = []

        def raw(provider, messages, tools=None):
            if provider.name == "multi":
                seen_models.append(provider.models[0])
                if provider.models[0] == "lead-model":
                    return (429, None, 30)
            return (200, {"role": "assistant",
                          "content": "ok"}, None)

        r = Router(cfg_with([p, prov("fallback")]),
                   transport=lambda p_, m: (200, ""),
                   clock=lambda: clock[0])
        r.raw_transport = raw
        out = r.complete([{"role": "user",
                           "content": "hi"}])
        self.assertEqual(out["provider"], "fallback")
        self.assertEqual(seen_models, ["lead-model"])
        self.assertEqual(p.models[0], "spare-model")
        self.assertIn("model-rotated",
                      [e.outcome for e in r.audit])
        # After the cooldown the re-probe leads with the
        # spare pool and serves.
        clock[0] += 3600
        out = r.complete([{"role": "user",
                           "content": "hi"}])
        self.assertEqual(out["provider"], "multi")
        self.assertEqual(seen_models,
                         ["lead-model", "spare-model"])

    def test_429_never_retries_same_route_in_walk(self):
        p = prov("multi", models=["a-model", "b-model",
                                  "c-model"])
        calls = []

        def raw(provider, messages, tools=None):
            calls.append(provider.models[0])
            return (429, None, 30)

        r = Router(cfg_with([p]),
                   transport=lambda p_, m: (200, ""),
                   clock=lambda: 1000.0)
        r.raw_transport = raw
        r.sleeper = lambda s: None
        out = r.complete([{"role": "user",
                           "content": "hi"}])
        self.assertTrue(out.get("queued"))
        self.assertEqual(calls, ["a-model"])
        self.assertEqual(p.models[0], "b-model")

    def test_repeated_429_rests_escalated_cooldown(self):
        clock = [1000.0]
        p = prov("only", cooldown=60)
        r = Router(cfg_with([p]),
                   transport=lambda p_, m: (429, "", 5),
                   clock=lambda: clock[0])
        r.sleeper = lambda s: None
        # First 429 honours the short Retry-After.
        r.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(r.cooldowns["only"], 1005.0)
        # Second consecutive 429: the escalated cooldown
        # (60 x2) floors the rest, not the 5s window.
        clock[0] = 1010.0
        r.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(r.cooldowns["only"], 1010.0 + 120)


if __name__ == "__main__":
    unittest.main()
