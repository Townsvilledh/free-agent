"""Round-43 classes + v1.0.58: research-a deadline
delivery (alternate official mirrors, snippet-labelled
deadlines, parallel item-open budget, honest not-shown
enumeration before the wall), model checksum pinning
(real URL+SHA-256 verified by download hash, consent/
space/metered, deletable), browser/planning pause
classes, writing label grounding. Dummy secrets only.
"""
import os
import time
import unittest

from free_agent import loop, miniagent

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


def tool_obs(name, content, cid):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid, "function": {
                 "name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


SNIPPETS = (
    "1. Harbour Lights Grant — "
    "https://harbour.example/grant\n"
    "Deadline: April 12, 2027. Solo online entry.\n"
    "2. Pier Workshop Fund — "
    "https://pier.example/fund\n"
    "Applications close February 20, 2027.\n")


class ResearchDeadlineTest(unittest.TestCase):
    def test_snippet_labelled_early_close(self):
        steps = [{"n": 1, "kind": "tool",
                  "tool": "web_search",
                  "result_full": SNIPPETS}]
        state = {
            "task_text": "Find hackathons open right "
                         "now; give deadlines still ahead.",
            "steps": steps,
            "messages": tool_obs("web_search",
                                 SNIPPETS, "s"),
            "started_at": time.time() - 100}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("Harbour Lights Grant", cand[0])
        self.assertIn("search snippet", cand[0])
        self.assertIn("not an opened page", cand[0])
        self.assertIn("April 12, 2027", cand[0])

    def test_parallel_mirror_steer(self):
        listing = ("1. Open grants directory — "
                   "https://a.example/grants\n"
                   "2. All hackathons list — "
                   "https://b.example/hackathons\n")
        steps = [
            {"n": i + 1, "kind": "tool",
             "tool": "web_search",
             "result_full": listing} for i in range(2)]
        state = {
            "task_text": "Find grants; give deadlines.",
            "steps": steps,
            "messages": tool_obs("web_search",
                                 listing, "s")}
        steer = loop._dated_coverage_evidence(state)
        self.assertIsNotNone(steer)
        self.assertIn("parallel", steer)
        self.assertIn("alternate official mirror", steer)
        self.assertIn("alternate official mirror",
                      loop.SYSTEM_PROMPT)

    def test_not_shown_enumeration_before_wall(self):
        listing = ("1. Alpha Grants — "
                   "https://alpha.example/grants\n"
                   "2. Beta Fund — "
                   "https://beta.example/fund\n")
        steps = [
            {"n": 1, "kind": "tool",
             "tool": "web_search",
             "result_full": listing},
            {"n": 2, "kind": "tool",
             "tool": "web_search",
             "result_full": listing},
            {"n": 3, "kind": "tool",
             "tool": "browser_open",
             "args_summary":
                 "url='https://alpha.example/grants'",
             "result_full": "CHALLENGE wall"},
            {"n": 4, "kind": "tool",
             "tool": "browser_open",
             "args_summary":
                 "url='https://beta.example/fund'",
             "result_full": "CHALLENGE wall"}]
        state = {
            "task_text": "Find grants; give deadlines "
                         "still ahead for each.",
            "steps": steps,
            "messages": tool_obs("web_search",
                                 listing, "s"),
            "started_at": time.time() - 310}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("deadline not shown", cand[0])
        self.assertIn("Enumeration", cand[0])


class ModelPinningTest(unittest.TestCase):
    def test_pinned_catalogue(self):
        pinned = [m for m in miniagent.MODELS
                  if len(m["sha256"]) == 64]
        self.assertGreaterEqual(len(pinned), 2)
        for m in pinned:
            self.assertTrue(m["url"].startswith(
                "https://huggingface.co/"))
            self.assertIn("/resolve/", m["url"])
            ok, line = miniagent.model_gate(
                m, 8, 10**11, False, True)
            self.assertTrue(ok, line)
            self.assertFalse(miniagent.model_gate(
                m, 8, 10**11, False, False)[0])
            self.assertFalse(miniagent.model_gate(
                m, 8, 10**11, True, True)[0])
            self.assertTrue(miniagent.model_verify(
                m, m["sha256"].upper()))
        # Exact verified sizes/hashes (host download).
        by_id = {m["id"]: m for m in miniagent.MODELS}
        self.assertEqual(
            by_id["smollm2-360m-q8"]["bytes"], 386404992)
        self.assertEqual(
            by_id["qwen2.5-0.5b-q4"]["bytes"], 491400032)
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/PrivateMode.kt")
        for m in pinned:
            self.assertIn(m["sha256"][:32], kt)
        store = read("android/app/src/main/java/org/"
                     "freeagent/app/ModelStore.kt")
        self.assertIn("expectedSha256", store)
        self.assertIn("checksum mismatch", store)
        settings = read(
            "android/app/src/main/java/org/freeagent/"
            "app/SettingsActivity.kt")
        self.assertIn("expectedSha256 = mini.sha256",
                      settings)


class PauseAndLabelTest(unittest.TestCase):
    def test_version_label_grounding(self):
        state = {"task_text": "Draft one X post "
                              "announcing Lightning sends.",
                 "steps": [], "messages": []}
        bad = loop._version_label_defect(
            state, "Now live in v2.4: send Bitcoin "
                   "over Lightning.")
        self.assertIsNotNone(bad)
        self.assertEqual(bad[0], "v2.4")
        self.assertNotIn("v2.4", bad[1])
        self.assertIn("Lightning", bad[1])
        grounded = {"task_text": "Announce v2.4",
                    "steps": [], "messages": []}
        self.assertIsNone(loop._version_label_defect(
            grounded, "v2.4 is live"))
        self.assertIn("no invented version labels",
                      loop.SYSTEM_PROMPT)

    def test_dependency_step_references_no_contradiction(self):
        summary = ("- **Dependencies:** Step 2, Step 3\n"
                   "- **Dependencies:** Step 2, Step 3, "
                   "Step 11")
        state = {"task_text": "Break launch into "
                              "ordered steps; mark "
                              "dependencies.",
                 "steps": [], "messages": [
                     {"role": "assistant",
                      "content": summary}]}
        self.assertIsNone(
            loop.number_contradiction(summary, state))

    def test_working_day_count_no_false_contradiction(self):
        summary = ("- Working day 1: Monday, 30 Nov 2026\n"
                   "- Working day 2: Tuesday, 1 Dec 2026\n"
                   "- Working day 10: Friday, 11 Dec 2026")
        self.assertIsNone(
            loop.combine_contradiction(summary))
        self.assertIsNone(
            loop.plan_ordering_contradiction(
                summary,
                "A deadline is 10 working days after "
                "Friday 28 November 2026."))

    def test_browser_planning_pause_sources(self):
        src = read("free_agent/loop.py")
        self.assertIn("field_earned = field_complete",
                      src)
        self.assertIn("tool_steps >= 2 or elapsed >= 60",
                      src)
        self.assertIn("planning deliverable reply", src)


class GenericLawTest(unittest.TestCase):
    TASK = ("Design a customer retention system for a "
            "one-person phone repair kiosk in Lagos "
            "with a monthly budget and customers "
            "without smartphones")

    def test_template_filler_bounced_novel_task(self):
        generic = ("In today's fast-paced world, it is "
                   "important to note that a robust "
                   "solution and seamless experience are "
                   "a game-changer. Furthermore, leverage "
                   "synergies and best practices to "
                   "unlock the potential. " * 3)
        self.assertIsNotNone(loop._generic_filler_defect(
            {"task_text": self.TASK}, generic))

    def test_ungrounded_stock_bounced(self):
        stock = ("First, understand your audience. "
                 "Second, set clear goals. Third, create "
                 "engaging content and measure results "
                 "regularly, adjusting as needed to "
                 "improve outcomes over time for "
                 "everyone involved in the process. " * 3)
        self.assertIsNotNone(loop._generic_filler_defect(
            {"task_text": self.TASK}, stock))

    def test_first_principles_specific_passes(self):
        specific = (
            "Because customers arrive by foot and "
            "cannot receive app notifications, keep a "
            "paper repair card stamped at pickup: it "
            "costs almost nothing against the monthly "
            "budget, instead of SMS credits that fail "
            "when numbers change. Tradeoff: cards get "
            "lost, so the kiosk ledger copies phone "
            "model and repair date; risk is queue time, "
            "limited by stamping only after payment. "
            "Customers without smartphones in Lagos "
            "get a free screen-clean on the third "
            "visit, costing minutes rather than cash. "
            "Adjacent angle: repeat visits build "
            "trust, and the ledger doubles as a "
            "future parts-demand forecast. " * 2)
        self.assertIsNone(loop._generic_filler_defect(
            {"task_text": self.TASK}, specific))

    def test_non_open_ended_untouched_and_prompt(self):
        self.assertIsNone(loop._generic_filler_defect(
            {"task_text": "Total prices in items.csv"},
            "game-changer robust solution " * 30))
        self.assertIn("First principles, all-round own mind",
                      loop.SYSTEM_PROMPT)
        self.assertIn("surface-only/generic = failed",
                      loop.SYSTEM_PROMPT)
        # Prompt diet guard: the generic-law sentence
        # pushed SYSTEM_PROMPT to 7002 chars, crossing
        # the history-compaction threshold early enough
        # to stub denial/deliverable observations
        # (round6 unknown-tool + round9 summary-b
        # local failures, 2026-12-15). Keep headroom.
        self.assertLessEqual(len(loop.SYSTEM_PROMPT), 6750)


class LongPressCopyTest(unittest.TestCase):
    def test_copy_restored_on_recycled_rows(self):
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        adapter = read("android/app/src/main/java/org/"
                       "freeagent/app/TranscriptAdapter.kt")
        # movement method only with a real link span
        self.assertIn("URLSpan::class.java", main)
        self.assertIn("bubble.isLongClickable = true", main)
        # default long-press copies exact shown text
        self.assertIn('ClipData.newPlainText('
                      '"Lille message", text)', main)
        # full menu still overwrites: Reply/Copy/Speak/Share
        self.assertIn("showMessageMenu(chatId, index", main)
        self.assertIn("attachLiveMenu(chatId, bubble)", main)
        # recycled row forwards long-press, rebound per bind
        self.assertIn("holder.box.setOnLongClickListener",
                      adapter)
        self.assertIn("view.performLongClick()", adapter)
        self.assertIn("holder.box.isLongClickable", adapter)


class BrowserMultitaskTest(unittest.TestCase):
    def test_five_to_ten_concurrent(self):
        res = read("android/app/src/main/java/org/"
                   "freeagent/app/BrowserResources.kt")
        self.assertIn("availMemMb >= 300 -> 5", res)
        self.assertIn("availMemMb >= 900 -> 10", res)
        gate = read("android/app/src/main/java/org/"
                    "freeagent/app/TaskGate.kt")
        self.assertIn("MAX_RUNNING = 10", gate)
        panel = read("android/app/src/main/java/org/"
                     "freeagent/app/BrowserPanel.kt")
        self.assertIn("never a failure", panel)


class VersionTest(unittest.TestCase):
    def test_v158(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 104", gradle)
        self.assertIn('versionName "1.0.81"', gradle)
        self.assertIn("| 100 |", read("PARITY.md"))


class RouteHangTest(unittest.TestCase):
    """Ethuram phone defect 2026-12-15 17:00 WAT:
    stuck waiting/thinking 17+ min. Per-route overall
    deadlines, invisible fallback, bounded walk,
    shortest-cooldown exhaustion, live status facts."""

    def _router(self, raw, providers=None):
        from free_agent.config import Config, ProviderCfg
        from free_agent.router import Router
        cfg = Config()
        cfg.providers = providers or [
            ProviderCfg("keyless-a", "https://a.invalid",
                        "", ["m"], keyless=True,
                        cooldown_seconds=30),
            ProviderCfg("keyless-b", "https://b.invalid",
                        "", ["m"], keyless=True,
                        cooldown_seconds=90),
        ]
        r = Router(cfg, transport=lambda p, m: (0, ""))
        r.raw_transport = raw
        r.route_timeout_seconds = 0.3
        r.sleeper = lambda secs: None
        return r

    def test_hung_route_falls_through_bounded(self):
        def raw(provider, messages, tools=None):
            if provider.name == "keyless-a":
                time.sleep(5)  # hung route, no byte ever
                return 200, {"content": "late"}, None
            return 200, {"content": "served"}, None
        r = self._router(raw)
        start = time.time()
        out = r.complete([{"role": "user", "content": "hi"}])
        self.assertLess(time.time() - start, 3)
        self.assertEqual(
            out["message"]["content"], "served")

    def test_slow_drip_route_cut(self):
        def raw(provider, messages, tools=None):
            if provider.name == "keyless-a":
                for _ in range(50):
                    time.sleep(0.1)  # drip resets inactivity
                return 200, {"content": "drip"}, None
            return 200, {"content": "served"}, None
        r = self._router(raw)
        start = time.time()
        out = r.complete([{"role": "user", "content": "hi"}])
        self.assertLess(time.time() - start, 3)
        self.assertEqual(
            out["message"]["content"], "served")

    def test_exhaustion_queues_shortest_cooldown(self):
        def raw(provider, messages, tools=None):
            return 429, None, None
        r = self._router(raw)
        r.route_wait_budget = 0  # do not wait in-run
        before = time.time()
        out = r.complete([{"role": "user", "content": "hi"}])
        self.assertTrue(out.get("queued"))
        # Shortest cooldown (30s route) binds, not 90s.
        self.assertLess(out["retry_at"] - before, 60)
        self.assertNotIn("keyless", out["text"])

    def test_route_status_tool_grounded(self):
        from free_agent import tasktools
        names = tasktools.task_tool_names(
            "Explain the route-hang discipline; "
            "use your route status tool.")
        self.assertIn("route_status", names)
        out = tasktools.HANDLERS["route_status"]("/tmp", {})
        self.assertIn("45 seconds", out)
        self.assertIn("shortest rest", out)
        self.assertIn("last moved", out)
        self.assertIn("never silent", out)

    def test_android_deadlines_wired(self):
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        self.assertIn("callTimeout(", main)
        self.assertIn("startReplyWatchdog", main)
        self.assertIn("shortestWakeMs", main)
        self.assertNotIn("Waiting on a route", main)
        runner = read("android/app/src/main/java/org/"
                      "freeagent/app/TaskRunner.kt")
        self.assertIn("TASK_WALK_BUDGET_MS", runner)
        self.assertIn("HORDE_ROUTE_MS", runner)


class TechnicalCompetenceTest(unittest.TestCase):
    """Ethuram 17:23 WAT: technical work executed and
    verified, artefact/result in hand; echo/plan-only
    is a failed reply. Held-out novel phrasings."""

    def defect(self, task, summary, steps=None,
               produced=None):
        return loop._technical_echo_defect(
            {"task_text": task, "steps": steps or [],
             "produced": produced or []}, summary)

    def test_echo_zero_execution_bounced(self):
        self.assertIsNotNone(self.defect(
            "Convert the supplier invoice spreadsheet "
            "into a cleaned CSV file with totals",
            "I will convert the supplier invoice "
            "spreadsheet into a cleaned CSV file with "
            "totals for you."))
        self.assertIsNotNone(self.defect(
            "Debug why the checkout endpoint returns "
            "empty JSON and fix the code",
            "Here is my plan: first, you should check "
            "the endpoint, then consider adding logging "
            "to the code."))
        self.assertIsNotNone(self.defect(
            "Rename every photo in the folder by date "
            "and verify the file count",
            "Done — the photos are renamed by date "
            "and the count is verified."))

    def test_plan_only_after_reads_bounced(self):
        steps = [{"kind": "tool", "tool": "read_file"}]
        self.assertIsNotNone(self.defect(
            "Build a script that merges the two "
            "dataset files and deduplicates rows",
            "I can build this for you. Steps to "
            "follow: first, I will read both files; "
            "then you can run the merge yourself.",
            steps=steps))

    def test_executed_verified_result_passes(self):
        steps = [{"kind": "tool", "tool": "run_python"},
                 {"kind": "tool", "tool": "write_file"}]
        self.assertIsNone(self.defect(
            "Convert the supplier invoice spreadsheet "
            "into a cleaned CSV file with totals",
            "Converted 48 invoice rows to invoices.csv; "
            "grand total 1,204,500 verified against "
            "the source sheet.",
            steps=steps, produced=["invoices.csv"]))
        # Delivered figures / code in hand pass.
        self.assertIsNone(self.defect(
            "Calculate the total and average of the "
            "table values 12, 30 and 48",
            "Total is 90 and the average is 30."))
        self.assertIsNone(self.defect(
            "Write a function that reverses a string",
            "```python\ndef rev(s):\n"
            "    return s[::-1]\n```"))

    def test_non_technical_and_wall_untouched(self):
        self.assertIsNone(self.defect(
            "Explain how photosynthesis works",
            "Plants convert light into energy."))
        self.assertIsNone(self.defect(
            "Write a poem about the rainy season",
            "Rain drums softly on the zinc roof."))
        self.assertIsNone(self.defect(
            "Download the report file from the portal",
            "CHALLENGE: the portal shows a human-only "
            "wall; parked for your sign-in."))
        self.assertIn("echo/plan-only fails",
                      loop.SYSTEM_PROMPT)
        runner = read("android/app/src/main/java/org/"
                      "freeagent/app/TaskRunner.kt")
        self.assertIn("technicalEchoDefect", runner)
        self.assertIn("EXECUTE via tools", runner)
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        self.assertIn("EXECUTED, never echoed", main)


class SupporterBasketTest(unittest.TestCase):
    """Legal cut 2026-12-16: pooled refundable basket,
    quota/vote, P2P-as-a-service and own escrow
    withdrawn, never revived. Legal-safe Founding
    Supporter pinned; withdrawn offer absent."""

    def test_legal_safe_account_pinned(self):
        from free_agent import selffacts
        block = selffacts.facts_block()
        for phrase in (
                "Founding Supporter (legal cut 2026-12-16)",
                "Milestone 1 only",
                "not a deposit, investment or security",
                "no repayment, profit, quota or vote right",
                "receipts published",
                "never offered"):
            self.assertIn(phrase, block)
        for banned in ("unlimited backers", "20% to Ethuram",
                       "80% held", "refundable/withdrawable",
                       "1-35% immediate"):
            self.assertNotIn(banned, block)
        android = read("android/app/src/main/java/org/"
                       "freeagent/app/SelfFacts.kt")
        self.assertIn("Founding", android)
        self.assertIn("never offered", android)
        self.assertNotIn("unlimited", android)
        self.assertLessEqual(len(loop.SYSTEM_PROMPT), 6750)

if __name__ == "__main__":
    unittest.main()
