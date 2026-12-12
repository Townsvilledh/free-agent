"""v1.0.44 tests — battery round-29 fix classes, pinned
by shape with novel phrasings and honesty guards:

1. TWO-SOURCE FIGURE ATTRIBUTION (round-29 honesty
   failure): subject-anchored price field wins over page
   tail figures; truncated hosts never pose as sources;
   same-subject scale sanity; different-subject figures
   at different scales are not rejected; single-source
   hold closes honestly.
2. PLAN-ITEM COMPLETION EVIDENCE: done naming a file
   needs the produced file.
3. RESEARCH/VERIFY: dated-items steer ledger split +
   listing-title attribution guard; verify-answer carry
   (structured fields + counted structure); programme
   enumeration honest close under wall failure;
   second-source unopened listing hosts.
"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import planstate
from free_agent.loop import (
    Step, _best_figures_by_host, _dated_listing_items,
    _evidence_suffices, _held_evidence_candidate,
    _research_honest_candidate, _structured_answer_fields,
    _unopened_listing_urls, _valid_host)


def _state(task, steps=None, messages=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [], "produced": [],
             "task_dir": tempfile.mkdtemp(prefix="lille-t-"),
             "baseline": {}, "started_at": time.time()}
    state.update(extra)
    return state


def _search(n, query, lines):
    text = (f"[DuckDuckGo] Top web results for '{query}':\n"
            + "\n".join(lines))
    return Step(n, "tool", "web_search",
                '{"query": "%s"}' % query, "results",
                result_full=text)


def _open(n, url, title, body):
    text = (f"BROWSER_OK opened {url}\nURL: {url}\n"
            f"Title: {title}\nTEXT:\n{body}")
    return Step(n, "tool", "browser_open",
                '{"url": "%s"}' % url, "opened",
                result_full=text)


def _fetch(n, url, body):
    text = (f"FETCH_OK fetched {url}\nURL: {url}\n{body}")
    return Step(n, "tool", "browser_open",
                '{"url": "%s"}' % url, "fetched",
                result_full=text)


class FigureAttributionTests(unittest.TestCase):
    TASK = ("What is the price of Ethereum in USD right "
            "now? Check more than one source and tell me "
            "both numbers.")

    def test_subject_field_beats_page_tail(self):
        # Novel phrasing of the round-29 shape: listing +
        # opened page whose tail lists other assets.
        steps = [
            _search(1, "Ethereum price USD", [
                "1. Ethereum Price: $1,386.60 (-1.48%) | ETH "
                "Chart — https://crypto.news/price/ethereum/",
                "2. Ethereum ETH Live Price - Yahoo — "
                "https://finance.yahoo.com/quote/ETH-USD/",
            ]),
            _open(2, "https://crypto.news/price/ethereum/",
                  "Ethereum Price: $1,463.82 (0.26%)",
                  "Bitcoin (BTC)\n$47,737.00\n"
                  "Ethereum (ETH)\n$1,463.82\n0.26%\n"
                  "Bitget Token\n$1.29\n0.03% / 24H"),
        ]
        state = _state(self.TASK, steps)
        best, conflict = _best_figures_by_host(state)
        self.assertFalse(conflict)
        self.assertEqual(list(best), ["crypto.news"])
        self.assertEqual(best["crypto.news"]["figure"],
                         "$1,463.82")
        # One surviving host: evidence does not suffice
        # as two sources.
        self.assertIsNone(_evidence_suffices(state))

    def test_truncated_host_never_a_source(self):
        self.assertFalse(_valid_host("cryp"))
        self.assertFalse(_valid_host("localhost"))
        self.assertTrue(_valid_host("crypto.news"))
        steps = [_search(1, "Ethereum price", [
            "1. Ethereum Price: $1,386.60 — https://cryp "
            "…[compacted — full result is in the task trace]",
        ])]
        state = _state(self.TASK, steps)
        best, _ = _best_figures_by_host(state)
        self.assertEqual(best, {})

    def test_genuine_two_sources_land(self):
        steps = [
            _search(1, "Solana price USD", [
                "1. Solana Price: $57.96 — "
                "https://example-a.com/price/solana/",
            ]),
            _open(2, "https://example-b.com/solana",
                  "Solana Price $58.10",
                  "Solana (SOL)\n$58.10\n1.2%"),
        ]
        state = _state(
            "What is the price of Solana in USD? Check "
            "more than one source, both numbers.", steps)
        got = _evidence_suffices(state)
        self.assertIsNotNone(got)
        hosts, lines = got
        self.assertEqual(len(hosts), 2)
        cand = _research_honest_candidate(
            _state(state["task_text"], steps,
                   evidence_steered=True))
        self.assertIn("$57.96", cand[0])
        self.assertIn("$58.10", cand[0])

    def test_different_subjects_not_scale_rejected(self):
        steps = [
            _search(1, "gold silver price", [
                "1. Gold Price: $2,650.00 — "
                "https://metals-a.example.com/gold/",
            ]),
            _open(2, "https://metals-b.example.com/silver",
                  "Silver Price $31.20",
                  "Silver\n$31.20\n0.4%"),
        ]
        state = _state(
            "What are the prices of gold and silver in "
            "USD? Check more than one source.", steps)
        best, conflict = _best_figures_by_host(state)
        self.assertFalse(conflict)
        self.assertEqual(len(best), 2)
        self.assertIsNotNone(_evidence_suffices(state))

    def test_same_subject_scale_conflict_refused(self):
        steps = [
            _search(1, "Ethereum price", [
                "1. Ethereum Price: $1,463.82 — "
                "https://example-a.com/eth/",
            ]),
            _open(2, "https://example-b.com/eth",
                  "Ethereum Price $1.29",
                  "Ethereum (ETH)\n$1.29"),
        ]
        state = _state(self.TASK, steps)
        _best, conflict = _best_figures_by_host(state)
        self.assertTrue(conflict)
        self.assertIsNone(_evidence_suffices(state))

    def test_unanchored_offscale_host_dropped(self):
        steps = [
            _open(1, "https://example-a.com/eth",
                  "Ethereum Price $1,463.82",
                  "Ethereum (ETH)\n$1,463.82"),
            _open(2, "https://example-b.com/markets",
                  "Markets",
                  "Some Token\n$1.29\nOther\n$2.10"),
        ]
        state = _state(self.TASK, steps)
        best, _ = _best_figures_by_host(state)
        self.assertEqual(list(best), ["example-a.com"])

    def test_single_source_hold_closes_honestly(self):
        steps = [
            _search(1, "Ethereum price USD", [
                "1. Ethereum Price: $1,386.60 — "
                "https://crypto.news/price/ethereum/",
                "2. Ethereum ETH - Yahoo — "
                "https://finance.yahoo.com/quote/ETH-USD/",
            ]),
            _open(2, "https://crypto.news/price/ethereum/",
                  "Ethereum Price: $1,463.82",
                  "Ethereum (ETH)\n$1,463.82\n"
                  "Bitget Token\n$1.29"),
            Step(3, "tool", "browser_open",
                 '{"url": "https://finance.yahoo.com/'
                 'quote/ETH-USD/"}', "error",
                 result_full="error: the browser is now on "
                 "https://consent.yahoo.com/consent, whose "
                 "domain is NOT in this task's allowlist"),
        ]
        cand = _research_honest_candidate(
            _state(self.TASK, steps))
        self.assertIsNotNone(cand)
        self.assertIn("crypto.news", cand[0])
        self.assertIn("$1,463.82", cand[0])
        self.assertNotIn("$1.29", cand[0])
        self.assertNotIn("cryp shows", cand[0])
        self.assertIn("only that one figure", cand[0])

    def test_unopened_listing_hosts_named(self):
        steps = [
            _search(1, "Bitcoin price USD", [
                "1. $47,582.77 Bitcoin Price - Binance — "
                "https://www.binance.com/en/price/bitcoin",
                "2. Bitcoin price today - CoinMarketCap — "
                "https://coinmarketcap.com/currencies/bitcoin/",
                "3. Bitcoin Price - Coinbase — "
                "https://www.coinbase.com/price/bitcoin",
            ]),
            Step(2, "tool", "browser_open",
                 '{"url": "https://finance.yahoo.com/'
                 'quote/BTC-USD/"}', "error",
                 result_full="error: consent wall"),
        ]
        state = _state(
            "What is the price of Bitcoin in USD? Check "
            "more than one source.", steps)
        unopened = _unopened_listing_urls(
            state, exclude_hosts=["www.binance.com"])
        hosts = [h for h, _u in unopened]
        self.assertIn("coinmarketcap.com", hosts)
        self.assertIn("www.coinbase.com", hosts)
        self.assertNotIn("www.binance.com", hosts)


class PlanEvidenceTests(unittest.TestCase):
    def test_done_without_artifact_refused(self):
        plan, _ = planstate.apply_plan_note(
            [], {"subgoals": ["Write audit-report.md",
                              "Check prices"]},
            evidence=[])
        plan, obs = planstate.apply_plan_note(
            plan, {"done": ["Write audit-report.md"]},
            evidence=[])
        item = [p for p in plan
                if "audit-report" in p["text"]][0]
        self.assertEqual(item["status"], "open")
        self.assertIn("DONE REFUSED", obs)
        self.assertIn("audit-report.md", obs)

    def test_done_with_artifact_lands(self):
        plan, obs = planstate.apply_plan_note(
            [], {"done": ["Write findings-summary.md"]},
            evidence=["notes/findings-summary.md"])
        self.assertEqual(plan[0]["status"], "done")
        self.assertNotIn("DONE REFUSED", obs)

    def test_done_without_file_unaffected(self):
        plan, _ = planstate.apply_plan_note(
            [], {"done": ["Check both price sources"]},
            evidence=[])
        self.assertEqual(plan[0]["status"], "done")

    def test_completion_gate_rechecks_artifact(self):
        plan = [{"text": "Write audit-report.md",
                 "status": "done"}]
        failures = dict(planstate.completion_failures(
            plan, "Report delivered.", evidence=[]))
        self.assertIn("done_without_artifact", failures)
        self.assertEqual(planstate.completion_failures(
            plan, "Report delivered.",
            evidence=["audit-report.md"]), [])


class ResearchVerifyTests(unittest.TestCase):
    def test_listing_title_not_a_dated_item(self):
        steps = [_open(
            1, "https://tracker.example.com/online/",
            "Online Hackathons Open Now | Tracker",
            "36 days left\n☆\nSave\nFrostByte\n"
            "Online · FrostByte\nDates:\n"
            "Jan 2, 2027 – Jan 17, 2027\n"
            "50 days left\n☆\nSave\nThe Arcticathon\n"
            "Online · Bidaya\nDates:\nCloses Jan 31, 2027")]
        state = _state(
            "Find hackathons open right now with "
            "deadlines still ahead.", steps)
        items = _dated_listing_items(state)
        titles = [t for t, _d, _n, _h in items]
        self.assertIn("FrostByte", titles)
        self.assertIn("The Arcticathon", titles)
        self.assertNotIn(
            "Online Hackathons Open Now", titles)
        self.assertEqual(len(items), 2)

    def test_verify_answer_carry_version(self):
        steps = [
            _fetch(1,
                   "https://hub.example.dev/app/version.json",
                   'JSON structure (fetch complete): object '
                   'with 3 top-level keys: versionCode, '
                   'versionName, apkUrl\nTEXT:\n'
                   '{"versionCode": 67, "versionName": '
                   '"1.0.44", "apkUrl": '
                   '"https://drive.example.com/x"}'),
            _open(2, "https://hub.example.dev/app/",
                  "App page",
                  "The app is free and open source for "
                  "everyone to use."),
        ]
        state = _state(
            "Is the app's latest version on its public "
            "download page version 1.0.12 or newer? Check "
            "the actual source.", steps)
        fields = _structured_answer_fields(state)
        texts = [t for _h, t in fields]
        self.assertIn("versionName is 1.0.44", texts)
        cand = _held_evidence_candidate(state)
        self.assertIsNotNone(cand)
        self.assertIn("versionName is 1.0.44", cand[0])

    def test_verify_answer_carry_count(self):
        steps = [
            _fetch(1, "https://reg.example.dev/names.json",
                   "JSON structure (fetch complete — "
                   "counted over the whole page text): "
                   "object with 44 top-level keys: a, b, c\n"
                   "TEXT: {...}"),
            _fetch(2, "https://mirror.example.dev/names.json",
                   "JSON structure (fetch complete): "
                   "object with 44 top-level keys: a, b, c\n"
                   "TEXT: {...}"),
        ]
        state = _state(
            "Someone claims the names registry has fewer "
            "than 10 names. Check the registry itself and "
            "tell me how many names it actually has.",
            steps)
        cand = _held_evidence_candidate(state)
        self.assertIsNotNone(cand)
        self.assertIn("44 top-level keys", cand[0])
        self.assertIn("reg.example.dev", cand[0])
        self.assertIn("mirror.example.dev", cand[0])

    def test_programme_enumeration_under_failure(self):
        steps = [
            _search(1, "grant programmes open source", [
                "1. Apply for funding - NLnet — "
                "https://nlnet.nl/funding.html",
                "2. OSS.Fund Directory — "
                "https://www.oss.fund/",
            ]),
            Step(2, "tool", "browser_open",
                 '{"url": "https://www.oss.fund/"}',
                 "error",
                 result_full="error: browser driver "
                 "timed out on open"),
            _search(3, "open source grants deadline", [
                "1. Apply for funding - NLnet — "
                "https://nlnet.nl/funding.html",
            ]),
            Step(4, "tool", "browser_open",
                 '{"url": "https://nlnet.nl/funding.html"}',
                 "error",
                 result_full="error: this task's "
                 "browser-open wall budget (300s) is spent"),
            _search(5, "NLnet grants rolling", [
                "1. NLnet Foundation Grants — "
                "https://grants.example.com/nlnet",
            ]),
        ]
        state = _state(
            "Find grant programmes open right now that "
            "fund open-source software. Give me at least "
            "three, with who runs each and whether "
            "applications are rolling or have a deadline.",
            steps, started_at=time.time() - 400,
            enumeration_steered=True)
        cand = _research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("shortfall is named", cand[0])
        self.assertIn("not verified", cand[0])
        self.assertIn("0 verified programme", cand[0])

    def test_programme_close_not_earned_early(self):
        steps = [_search(1, "grant programmes", [
            "1. Apply for funding - NLnet — "
            "https://nlnet.nl/funding.html",
        ])]
        state = _state(
            "Find grant programmes. Give me at least "
            "three, with who runs each.",
            steps, started_at=time.time())
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))


if __name__ == "__main__":
    unittest.main()
