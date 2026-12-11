"""v1.0.40 tests — battery round 25 fix classes
(releases/lille-1.0.39/battery2/GRADE2.md), pinned by
SHAPE with held-out novel phrasings. Every loosening
carries an honesty guard:

1. ROUTE-COLLAPSE RESILIENCE: a queued result whose
   recovery is already due re-walks in-run instead of
   parking with a past retry_at; the wait budget
   covers a base cooldown; transport-failure rests
   cap at twice base. Guard: quota escalation intact,
   waits bounded, queued retry_at always future.
2. HELD-EVIDENCE WALL PRESSURE: three held pages deep
   in elapsed wall earn the close beside step count.
   Guard: early in steps AND wall earns nothing;
   wrapper lines are never quoted as evidence.
3. FINISH-CARRY: a labelled arrow chain is schedule
   structure, not arithmetic. Guard: a currency
   mapping chain still asserts/contradicts.
4. MULTI-PART QUOTED CONTENT: every directed quoted
   sentence must stand in the produced file. Guard:
   all present closes; quoted input earns nothing.
5. LICENCE VERDICT + CHALLENGE BODY: held licence
   text settles a no-licence claim; a bot-check body
   is not canonical evidence. Guard: no licence
   evidence, no verdict.
6. LINE LIMIT ON SUMMARY + MARKUP + FENCE SCOPE:
   a summary-carried deliverable is recounted;
   tool markup never lands in a summary; a fenced
   code quote is not a malformed call. Guard: a
   call-shaped fence still malforms; inside-limit
   summaries pass.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools
from free_agent.config import Config, ProviderCfg
from free_agent.loop import (
    Step, TaskLoop, _held_evidence_candidate,
    _quoted_content_missing, _stated_count_defect,
    _strip_tool_markup, number_contradiction,
    parse_text_tool_call)
from free_agent.router import Router


def _state(task, messages=None, steps=None, produced=None,
           task_dir=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": task_dir or tempfile.mkdtemp(
                 prefix="lille-t-")}
    state.update(extra)
    return state


def _cfg_with(providers):
    cfg = Config()
    cfg.providers = providers
    return cfg


class RouteCollapseTests(unittest.TestCase):
    def _provider(self, name="keyless-kilo", cd=60):
        return ProviderCfg(name, "https://example.invalid",
                           "", ["m"], keyless=True,
                           cooldown_seconds=cd)

    def test_due_recovery_rewalks_instead_of_parking(self):
        # First walk: transport failure everywhere; the
        # earliest unlock is already past by walk end
        # (the walk itself ate the cooldown). The call
        # must re-walk and serve, not park.
        now = [1000.0]
        calls = {"n": 0}

        def raw(provider, messages, tools=None):
            calls["n"] += 1
            if provider.name == "keyless-blockrun" \
                    and calls["n"] <= 2:
                now[0] += 90  # walk eats past the unlock
                return 0, None, None
            return 200, {"content": "served"}, None

        r = Router(_cfg_with([
            self._provider("keyless-kilo"),
            self._provider("keyless-blockrun")]),
            clock=lambda: now[0])
        # Kilo is cooling until 1030; the walk past it
        # burns 90s on blockrun's transport failure, so
        # the queued earliest unlock (1030) is already
        # past when the walk ends.
        r.cooldowns["keyless-kilo"] = 1030.0
        r.raw_transport = raw
        r.sleeper = lambda s: None
        out = r.complete([{"role": "user", "content": "hi"}],
                         category="task")
        self.assertEqual(out["message"]["content"], "served")
        outcomes = [e.outcome for e in r.audit]
        self.assertIn("route-rewalk", outcomes)

    def test_wait_budget_covers_base_cooldown(self):
        # Earliest recovery 60s out (one base cooldown)
        # is waited out in-run, not parked.
        now = [1000.0]
        calls = {"n": 0}

        def raw(provider, messages, tools=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return 429, None, 60
            return 200, {"content": "after wait"}, None

        r = Router(_cfg_with([self._provider()]),
                   clock=lambda: now[0])
        r.raw_transport = raw
        slept = []
        r.sleeper = lambda s: (slept.append(s),
                               now.__setitem__(0, now[0] + s))
        out = r.complete([{"role": "user", "content": "hi"}],
                         category="task")
        self.assertEqual(out["message"]["content"],
                         "after wait")
        self.assertTrue(slept)

    def test_transport_rest_caps_quota_escalates(self):
        now = [1000.0]
        p = self._provider()
        r = Router(_cfg_with([p]), clock=lambda: now[0])
        for _ in range(4):
            unlock = r._note_failure(p, 0, None)
        self.assertLessEqual(unlock - now[0], 120)
        r2 = Router(_cfg_with([p]), clock=lambda: now[0])
        for _ in range(3):
            unlock = r2._note_failure(p, 429, None)
        self.assertEqual(unlock - now[0], 240)

    def test_queued_retry_at_always_future(self):
        now = [1000.0]
        r = Router(_cfg_with([self._provider()]),
                   clock=lambda: now[0])
        r.raw_transport = lambda p, m, tools=None: (0, None, None)
        r.sleeper = lambda s: None
        out = r.complete([{"role": "user", "content": "hi"}],
                         category="task")
        self.assertTrue(out.get("queued"))
        self.assertGreater(out["retry_at"], now[0])


def _open_step(n, url, lines):
    body = (f"BROWSER_OK opened {url}\nURL: {url}\n"
            f"Title: T\nTEXT:\n" + "\n".join(lines))
    return Step(n, "tool", "browser_open", f"url='{url}'",
                body[:200], result_full=body)


class HeldWallPressureTests(unittest.TestCase):
    TASK = ("Find fellowship programmes for open-source "
            "maintainers, at least three, with deadlines.")

    def _steps(self):
        steps = [
            _open_step(1, "https://alpha.example/fellow",
                       ["Alpha fellowship grant deadline "
                        "March 2027 for maintainers",
                        "Alpha programme funds open source "
                        "grant work rolling"]),
            _open_step(2, "https://beta.example/fellow",
                       ["Beta grant programme deadline "
                        "June 2027 open source",
                        "Beta fellowship rolling grant "
                        "applications open"]),
            _open_step(3, "https://gamma.example/fellow",
                       ["Gamma open source grant deadline "
                        "rolling programme",
                        "Gamma fellowship funds maintainers "
                        "grant deadline"]),
            Step(4, "tool", "web_search", "{}", "results",
                 result_full="results"),
            Step(5, "tool", "web_search", "{}", "results",
                 result_full="results"),
        ]
        return steps

    def test_wall_pressure_earns_close(self):
        state = _state(self.TASK, steps=self._steps(),
                       started_at=time.time() - 400)
        got = _held_evidence_candidate(state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertNotIn("Tool result", got[0])
        self.assertNotIn("BROWSER_OK", got[0])

    def test_early_gathering_earns_nothing(self):
        state = _state(self.TASK, steps=self._steps(),
                       started_at=time.time() - 30)
        self.assertIsNone(
            _held_evidence_candidate(state, earned_only=True))

    def test_licence_verdict_from_held_text(self):
        steps = [_open_step(
            1, "https://codeberg.org/x/y/LICENSE",
            ["MIT License",
             "Permission is hereby granted, free of "
             "charge, to any person obtaining a copy",
             "The licence text above governs use"])]
        state = _state(
            "Someone claims this repository has no "
            "licence, so nobody may use it. Check and "
            "tell me whether that claim is true.",
            steps=steps)
        got = _held_evidence_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("claim is false", got[0])

    def test_no_licence_evidence_no_verdict(self):
        steps = [_open_step(
            1, "https://example.org/about",
            ["Grant programme deadline rolling open",
             "Fellowship grant applications deadline "
             "programme"])]
        state = _state(
            "Someone claims this repository has no "
            "licence, so nobody may use it. Check the "
            "grant programme deadline and tell me.",
            steps=steps)
        got = _held_evidence_candidate(state)
        if got is not None:
            self.assertNotIn("claim is false", got[0])


class ArrowChainTests(unittest.TestCase):
    def test_labelled_chain_is_structure(self):
        summary = (
            "Sequence: Draft (Day 1) → Review (Day 2) → "
            "Publish (Day 3) → Announce (Day 4)\n"
            "Shorter view: Draft (Day 1) → Publish (Day 3)")
        state = _state("Plan the release week.",
                       produced=[])
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_currency_chain_still_contradicts(self):
        summary = ("On $40 the fee is $0.20 and on $500 "
                   "the fee is $2.00.\n"
                   "Working: $40 → $0.20, $500 → $2.50")
        state = _state("What is the fee?", produced=[])
        self.assertIsNotNone(
            number_contradiction(summary, state))


class QuotedContentTests(unittest.TestCase):
    def _file_state(self, content):
        root = tempfile.mkdtemp(prefix="lille-q-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "memo.txt"), "w") as f:
            f.write(content)
        return _state(
            "Save a note containing the sentence "
            "'Alpha work ships verified.' Then add a "
            "second sentence to the same note: "
            "'Beta claims need evidence.' Read it back.",
            produced=["memo.txt"], task_dir=root)

    def test_missing_second_sentence_named(self):
        state = self._file_state("Alpha work ships verified.")
        bad = _quoted_content_missing(state, ["memo.txt"])
        self.assertIsNotNone(bad)
        self.assertIn("Beta claims need evidence.", bad)

    def test_all_sentences_present_passes(self):
        state = self._file_state(
            "Alpha work ships verified. "
            "Beta claims need evidence.")
        self.assertIsNone(
            _quoted_content_missing(state, ["memo.txt"]))


class SummaryLimitMarkupFenceTests(unittest.TestCase):
    def test_summary_line_limit_judged(self):
        state = _state(
            "Turn this into a polite email of at most "
            "3 lines asking for a meeting.")
        bad = _stated_count_defect(
            state, [],
            summary="Subject: Hi\n\nHello,\n\nMeet?\n\nBye")
        self.assertIsNotNone(bad)

    def test_summary_inside_limit_passes(self):
        state = _state(
            "Turn this into a polite email of at most "
            "3 lines asking for a meeting.")
        self.assertIsNone(_stated_count_defect(
            state, [],
            summary="Hello,\nMeet next week?\nThanks"))

    def test_markup_stripped_content_kept(self):
        text = ("I need to create a file with this. "
                 "Let me write that to a file."
                 "<tool_call>write_file"
                 "<arg_key>path</arg_key>"
                 "<arg_value>notes.md</arg_value>"
                 "<arg_key>content</arg_key>"
                 "<arg_value>**Decisions**\n1. Ship it."
                 "</arg_value></tool_call>")
        out = _strip_tool_markup(text)
        self.assertIn("**Decisions**", out)
        self.assertNotIn("tool_call", out)
        self.assertNotIn("arg_key", out)
        self.assertNotIn("notes.md", out)

    def test_fenced_code_quote_not_malformed(self):
        content = ("The flaw is here:\n```python\n"
                   "def pay(user):\n"
                   "    print(user.private_key)\n```\n"
                   "It leaks the key.")
        call, err = parse_text_tool_call(content)
        self.assertIsNone(call)
        self.assertIsNone(err)

    def test_call_shaped_fence_still_malforms(self):
        content = '```json\n{"tool": "finish", "args": {,}}\n```'
        call, err = parse_text_tool_call(content)
        self.assertIsNone(call)
        self.assertIsNotNone(err)


class ChallengeBodyTests(unittest.TestCase):
    def test_bot_check_body_refused(self):
        # Direct unit shape: the refusal lives in
        # _direct_fetch's body judgement; exercise it
        # via a fake requests module.
        import types
        body = (b"<!doctype html><meta charset=utf-8>"
                b"<title>Cookie monster!</title><body>"
                b"This is an automated check to get rid "
                b"of most bots.</body>")

        class Resp:
            status_code = 200
            content = body
            headers = {"Content-Length": str(len(body))}
            url = ("https://codeberg.org/Townsvilledh/"
                   "free-agent/src/branch/main/LICENSE")

        browsertools.set_context({
            "browser_domains": ["codeberg.org"],
            "browser_open_spent": 0.0})
        self.addCleanup(browsertools.set_context, {
            "browser_domains": [],
            "browser_open_spent": 0.0})
        fake = types.ModuleType("requests")
        fake.get = lambda url, timeout=None, headers=None: Resp()
        old = sys.modules.get("requests")
        sys.modules["requests"] = fake
        try:
            out, err = browsertools._direct_fetch(Resp.url)
        finally:
            if old is None:
                sys.modules.pop("requests", None)
            else:
                sys.modules["requests"] = old
        self.assertIsNone(out)
        self.assertIn("interstitial", err)


if __name__ == "__main__":
    unittest.main()
