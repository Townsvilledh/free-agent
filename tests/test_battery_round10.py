"""v1.0.25 tests — the eleven fix classes of battery
round 10 (releases/lille-1.0.24/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. FINISH-REPAIR PATH: a bounce for not carrying content
   the run already produced offers that content as the
   finish text — including content that lives only in a
   tool observation (a price in a search snippet) — and a
   refused finish is closed deterministically from the
   record before the task parks. A rounded value is
   grounded by the unrounded value its tool printed, so
   the degenerate bounce and the grounding gate can no
   longer contradict each other.
2. FALSE CONSISTENCY BOUNCE: clock times ("17:00") and UTC
   offsets ("+0100") are single tokens, not competing
   numbers; a restatement of the task's own premise is
   not the agent's assertion.
3. SEARCH WITHOUT OPENING: the open-after-search steer
   also widens the schemas and admits the top result's
   domain — the steer names a tool the run can now call;
   a reply denying a tool the subset hid is answered
   with the tool list.
4. FINISH MUST CARRY THE ANSWER: a finish over a produced
   prose file must carry the file's content, not merely
   describe it; the repair offers the file's own content.
5. FINISH/FILE CONTRADICTION: a finish presenting JSON
   while claiming the .json file holding it must agree
   with the file — correcting the JSON in the finish
   without rewriting the file is rejected, with the
   differing keys named.
6. FINISH-STATED COUNTS MUST BE COMPUTED: a count about
   the run's own production that a recount contradicts
   is rejected with the computed value.
7. BROWSER RETRY LOOP: the load-patience fix (120s
   navigate budget, paced re-navigation on chrome-error,
   480s open RPC budget) is wired in — pinned here, not
   re-implemented.
8. TRACE RETENTION: LANDED in 1.0.24 — kept, covered by
   the existing suite (test_battery_round9).
9. ROUTE CONCENTRATION is a standing condition, not a
   build fix — no test.
10. NO COUNTING FROM A TRUNCATED FETCH: carried — the
    mechanism still holds (test_battery_round9).
11. FORMAT-A VALIDATOR CONTRADICTION: LANDED in 1.0.24 —
    kept, covered by the existing suite.
Minor artefact: a 200 with no usable reply is recorded
as "empty-reply", not "http-200", in the route audit.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import tasktools
from free_agent.loop import (
    TaskLoop, _carry_repair_summary, _counted_value,
    _figure_evidence_lines,
    _file_deliverable_carried, _finish_json_differs_from_file,
    _is_carry_defect, _miscounted_assertion,
    _names_unseen_tool, _number_spans, _rounded_grounding,
    _ungrounded_numbers, degenerate_finish,
    number_contradiction, step_date_contradiction,
    weekday_contradictions,
)
from free_agent.config import Config, ProviderCfg
from free_agent.router import Router
from free_agent.tools import search_tool


def cfg_with(providers):
    c = Config()
    c.providers = providers
    return c


def prov(name, trusted=False):
    return ProviderCfg(name, "https://example.invalid/v1",
                       "NOPE_KEY", ["m"],
                       trusted_for_private=trusted)


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def text(content):
    return {"content": content, "tool_calls": None}


def asst(content):
    return {"role": "assistant", "content": content}


def call_msg(name, cid="c1"):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": cid,
                            "function": {"name": name}}]}


def tool_msg(name, content, cid="c1"):
    return {"role": "tool", "tool_call_id": cid, "content": content}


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


SCHEDULE_A_TASK = (
    "A workshop runs 17:00-18:00 Lagos time. What time is "
    "that in London and in New York on 28 November 2026?")

SCHEDULE_A_WORKING = (
    "Lagos (WAT): 2026-11-28 17:00 WAT+0100 / London (GMT): "
    "2026-11-28 16:00 GMT+0000 / New York (EST): 2026-11-28 "
    "11:00 EST-0500")

SCHEDULE_A_FINISH = (
    "The workshop running 17:00-18:00 Lagos time on "
    "28 November 2026 corresponds to:\n"
    "- London: 16:00-17:00 GMT\n"
    "- New York: 11:00-12:00 EST")

SCHEDULE_B_TASK = (
    "A deadline is 10 working days after Friday 28 November "
    "2026, not counting the start day. What date is it?")

SCHEDULE_B_FINISH = (
    "The task stated \"Friday 28 November 2026\" but 28 Nov "
    "2026 is a Saturday. The calendar-correct Friday is "
    "27 Nov 2026. Counting 10 working days after that date "
    "(not counting the start day) gives a deadline of "
    "Friday, 11 December 2026.")

DATA_A_TASK = (
    "From items.csv (in your workspace), report the total "
    "price, the average price, and the most expensive item.")

DATA_A_ITEMS = (
    "item,price\nNotebook,4.50\nPen,1.25\nBackpack,32.00\n"
    "Water bottle,8.75\nHeadphones,59.99\nMug,6.00\n")

DATA_A_REPLY = (
    "**Result**\n\n- **Total price:** 112.49\n"
    "- **Average price:** 18.75\n"
    "- **Most expensive item:** Headphones (price 59.99)")

DATA_A_PROSE = (
    "The total price of all items is 112.49, the average "
    "price is 18.75, and the most expensive item is "
    "Headphones priced at 59.99.")

DATA_A_CODE = (
    "import csv\n"
    "rows = list(csv.DictReader(open('items.csv')))\n"
    "prices = [float(r['price']) for r in rows]\n"
    "print('total', sum(prices))\n"
    "print('average', sum(prices) / len(prices))\n"
    "top = max(rows, key=lambda r: float(r['price']))\n"
    "print('max_item', top['item'], 'max_price', top['price'])\n")

WRITING_A_TASK = (
    "Write one X post, maximum 280 characters, announcing "
    "that our wallet app now lets users send Bitcoin over "
    "the Lightning Network. One hashtag at most, no "
    "giveaways, no invented offers.")

WRITING_A_DRAFT = (
    "\U0001F680 Fluid wallet now lets you send Bitcoin "
    "instantly over the Lightning Network! Enjoy fast, "
    "low\u2011fee payments directly from your phone. Update "
    "now to experience seamless Lightning transactions. "
    "#Lightning")

PLAN_TASK = (
    "Create a 3-day hackathon submission plan as a Markdown "
    "file covering the final build, the README, and the "
    "demo video.")

PLAN_CONTENT = (
    "# 3-Day Hackathon Submission Plan\n\n"
    "## Day 1 - Core Product (4-6 hours)\n"
    "1. Define MVP - list the core features for the demo\n"
    "2. Set up CI - ensure the repo builds in one command\n"
    "3. Implement missing pieces and write unit tests\n\n"
    "## Day 2 - Documentation (3-4 hours)\n"
    "1. Draft README outline - title, problem, solution\n"
    "2. Write each section - keep sentences short\n\n"
    "## Day 3 - Demo Video (4-5 hours)\n"
    "1. Storyboard the demo - 30-45s total\n"
    "2. Record screen - capture the app running\n")

PLAN_DESCRIBING = (
    "Created a 3-day hackathon submission plan as a "
    "Markdown file covering Day 1 (core product build), "
    "Day 2 (README/documentation), and Day 3 (demo video "
    "& polish), with estimated hours and task breakdown.")

RESEARCH_A_TASK = (
    "Find hackathons open right now for solo online entry; "
    "give me the ones with deadlines still ahead, with the "
    "deadline for each.")

RESEARCH_B_TASK = (
    "What is the price of Bitcoin in USD right now? Check "
    "more than one source and tell me both numbers.")

RESEARCH_B_PRICE_LINE = (
    "[DuckDuckGo] $48,351.95 Bitcoin Price (BTC/USD) Today "
    "| Live Chart - Binance - "
    "https://www.binance.com/en/price/bitcoin")


class TimeAndPremiseTests(unittest.TestCase):
    def test_time_components_are_not_numbers(self):
        # Round 10 schedule-a: "17:00" parsed as amount 17
        # answering 00, against the "+0100" offset.
        self.assertEqual(_number_spans("17:00 WAT+0100"), [])
        self.assertEqual(
            _number_spans("London: 16:00-17:00 GMT"), [])
        self.assertEqual(
            _number_spans("New York: 11:00-12:00 EST-0500"), [])
        # Genuine numbers still read: arithmetic, decimals,
        # and the values around a time.
        self.assertEqual(_number_spans("100-5000"),
                         [(0, 3, "100"), (4, 8, "5000")])
        self.assertEqual(_number_spans("2.5 SOL"),
                         [(0, 3, "2.5")])
        self.assertEqual(_number_spans("fee $0.15 on $30"),
                         [(5, 9, "0.15"), (14, 16, "30")])

    def test_schedule_a_no_false_consistency_bounce(self):
        state = {"task_text": SCHEDULE_A_TASK,
                 "messages": [asst(SCHEDULE_A_WORKING)]}
        self.assertIsNone(number_contradiction(
            SCHEDULE_A_FINISH, state))

    def test_premise_restatement_not_a_weekday_contradiction(self):
        # Round 10 schedule-b: the finish quotes the task's
        # own wrong premise while flagging it, and states
        # its own corrected date alongside.
        self.assertEqual(
            weekday_contradictions(SCHEDULE_B_FINISH,
                                   SCHEDULE_B_TASK), [])
        state = {"task_text": SCHEDULE_B_TASK,
                 "messages": [
                     asst("2026-11-28 is a Saturday / "
                          "2026-11-27 is a Friday / "
                          "Deadline: 2026-12-11 (Friday)")]}
        self.assertIsNone(step_date_contradiction(
            SCHEDULE_B_FINISH, state))

    def test_premise_only_finish_still_bounced(self):
        # A finish asserting nothing but the premise date is
        # still judged on it — the exclusion only covers a
        # quotation alongside the agent's own date.
        self.assertEqual(
            len(weekday_contradictions(
                "The deadline is Friday 28 November 2026.",
                SCHEDULE_B_TASK)), 1)
        state = {"task_text": SCHEDULE_B_TASK,
                 "messages": [
                     asst("Deadline: 2026-12-11 (Friday)")]}
        contra = step_date_contradiction(
            "The deadline is Friday 28 November 2026.", state)
        self.assertIsNotNone(contra)
        self.assertEqual(contra[0], ["2026-11-28"])


class RoundingAndCarryTests(unittest.TestCase):
    def test_rounded_values_are_grounded(self):
        # Round 10 data-a: the bounce ordered the rounded
        # values, then the grounding gate rejected them.
        state = {"task_text": DATA_A_TASK,
                 "messages": [
                     {"role": "tool", "tool_call_id": "c1",
                      "content":
                          "total 112.49000000000001\n"
                          "average 18.748333333333335\n"
                          "max_item Headphones max_price 59.99"}],
                 "task_dir": "/tmp", "steps": [],
                 "baseline": {}}
        self.assertEqual(
            _ungrounded_numbers(
                "Total price: 112.49, Average price: 18.75, "
                "Headphones 59.99", state, []), [])
        # A genuinely different value is still ungrounded.
        self.assertEqual(
            _ungrounded_numbers("Total price: 112.60", state, []),
            ["112.6"])

    def test_rounded_grounding_is_precision_bound(self):
        allowed = {"112.49000000000001", "18.748333333333335"}
        self.assertTrue(_rounded_grounding("112.49", allowed))
        self.assertTrue(_rounded_grounding("18.75", allowed))
        self.assertTrue(_rounded_grounding("112.5", allowed))
        self.assertFalse(_rounded_grounding("112.6", allowed))
        self.assertFalse(_rounded_grounding("112", allowed))

    def test_carry_defect_markers_cover_every_degenerate_rule(self):
        # Every degenerate wording that withholds carried
        # content must earn the repair offer, including the
        # figure/date rules that previously did not.
        self.assertTrue(_is_carry_defect(
            "the summary carries none of the answer your own "
            "steps produced"))
        self.assertTrue(_is_carry_defect(
            "your finish describes the answer your reply "
            "already produced"))
        self.assertTrue(_is_carry_defect(
            "the finish still carries no answer after its "
            "bounce: the task asks for a figure and the "
            "summary states none"))
        self.assertTrue(_is_carry_defect(
            "the task asks for a figure and the summary "
            "states none"))
        self.assertFalse(_is_carry_defect(
            "the finish still contradicts this run's own "
            "steps after its bounce"))

    def test_evidence_lines_carry_the_answer(self):
        # Round 10 research-b: the price sat in a search
        # snippet, never in a reply — the repair quotes the
        # run's own observation lines.
        state = {"task_text": RESEARCH_B_TASK,
                 "messages": [
                     {"role": "tool", "tool_call_id": "c1",
                      "content":
                          "[DuckDuckGo] $48,351.95 Bitcoin Price "
                          "(BTC/USD) Today | Live Chart - Binance "
                          "- https://www.binance.com/en/price/"
                          "bitcoin"}],
                 "task_dir": "/tmp", "steps": [],
                 "produced": [], "baseline": {}}
        lines = _figure_evidence_lines(state)
        self.assertEqual(len(lines), 1)
        self.assertIn("48,351.95", lines[0])
        repair = _carry_repair_summary(
            state,
            "Unable to retrieve the current Bitcoin price.")
        self.assertIsNotNone(repair)
        self.assertIn("48,351.95", repair)


class FinishRepairLoopTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        tasktools.set_browser_domains([])

    def test_data_a_repair_lands_after_rounding_fix(self):
        # Round 10 data-a, replayed: the first finish is
        # bounced for describing the reply's list; the
        # repair offers the list itself; the second finish
        # uses it — and must now LAND, because the rounded
        # values the tool printed unrounded ground it.
        task_dir = os.path.join(self.root, "data-a")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "items.csv"), "w") as f:
            f.write(DATA_A_ITEMS)
        model = ScriptedModel([
            native("read_file", {"path": "items.csv"}),
            native("run_python", {"code": DATA_A_CODE}),
            text(DATA_A_REPLY),
            native("finish", {"summary": DATA_A_PROSE,
                              "outputs": []}),
            native("finish", {"summary": DATA_A_REPLY,
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(DATA_A_TASK, task_id="data-a",
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        self.assertIn("112.49", res.summary)
        self.assertIn("18.75", res.summary)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-refused"],
            [])

    def test_research_b_repair_quotes_search_evidence(self):
        # Round 10 research-b, replayed: the finish that
        # gives up is bounced for stating no figure, and
        # the repair offers the price line the search
        # already returned; using it lands.
        listing = {"route": "duckduckgo-instant",
                   "title": "Bitcoin price",
                   "text": "$48,351.95 Bitcoin Price (BTC/USD) "
                           "Today | Live Chart - Binance - "
                           "https://www.binance.com/en/price/"
                           "bitcoin",
                   "source": "DuckDuckGo",
                   "url": "https://www.binance.com/en/price/"
                          "bitcoin"}
        with mock.patch.object(search_tool, "search",
                               return_value=listing):
            model = ScriptedModel([
                native("web_search",
                       {"query": "Bitcoin price USD"}),
                native("finish",
                       {"summary":
                           "Unable to retrieve the current "
                           "Bitcoin price in USD because the "
                           "available tools do not provide a way "
                           "to fetch and read the contents of "
                           "webpages.",
                        "outputs": []}),
                native("finish",
                       {"summary": RESEARCH_B_PRICE_LINE,
                        "outputs": []}),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(RESEARCH_B_TASK, task_id="research-b")
        self.assertEqual(res.status, "done")
        self.assertIn("48,351.95", res.summary)
        rejection = next(
            m["content"] for m in model.seen[-1]
            if m.get("role") == "tool"
            and "finish REJECTED" in (m.get("content") or ""))
        self.assertIn("Repair it with this summary:", rejection)
        self.assertIn("48,351.95", rejection)

    def test_deterministic_close_runs_before_parking(self):
        # A finish that contradicts its own steps twice
        # parks — unless the record already holds a finish
        # that verifies, in which case the loop closes on
        # it instead of parking.
        task = ("What date is 10 working days after "
                "27 November 2026, not counting the start day?")
        model = ScriptedModel([
            native("run_python", {"code": "print('ok')"}),
            text("The deadline is Friday, 11 December 2026."),
            native("finish",
                   {"summary":
                       "The deadline is Friday, "
                       "28 November 2026.",
                    "outputs": []}),
            native("finish",
                   {"summary":
                       "The deadline is Friday, "
                       "28 November 2026.",
                    "outputs": []}),
            native("finish",
                   {"summary":
                       "The deadline is Friday, "
                       "28 November 2026.",
                    "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(task, task_id="schedule-park")
        self.assertEqual(res.status, "done")
        self.assertIn("11 December 2026", res.summary)
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-refused"],
            [])


class SearchOpenTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        tasktools.set_browser_domains([])

    def test_search_open_steer_widens_schemas_and_domain(self):
        # Round 10 research-a: the steer names browser_open
        # — so the run must be able to call it afterwards.
        # Firing the steer widens the schemas to the full
        # set and admits the top result's domain.
        listing = {"route": "duckduckgo-html",
                   "title": "solo hackathon",
                   "text": "Top web results for 'solo hackathon "
                           "open now deadline':\n1. Devpost - "
                           "https://devpost.com/hackathons "
                           "(submissions open, deadline "
                           "31 Dec 2026)\n2. Solo Hacks 1.0 - "
                           "https://example.invalid/solo-hacks",
                   "source": "DuckDuckGo",
                   "url": "https://devpost.com/hackathons"}
        with mock.patch.object(search_tool, "search",
                               return_value=listing):
            model = ScriptedModel([
                native("web_search",
                       {"query": "solo hackathon open now"}),
                native("web_search",
                       {"query": "devpost online hackathons"}),
                native("finish",
                       {"summary":
                           "Found open solo hackathons including "
                           "Devpost at "
                           "https://devpost.com/hackathons, "
                           "deadline 31 December 2026.",
                        "outputs": []}),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root,
                            tool_names=tasktools.task_tool_names(
                                RESEARCH_A_TASK))
            # The task's own words carry no browser signal,
            # so the run starts on the subset without the
            # browser tools — the shape research-a met.
            self.assertNotIn("browser_open",
                             tasktools.task_tool_names(RESEARCH_A_TASK))
            res = loop.run(RESEARCH_A_TASK, task_id="research-a")
        self.assertEqual(res.status, "done")
        steer = [m for m in model.seen[2]
                 if m.get("role") == "user"
                 and "open the top result" in (m.get("content") or "")]
        self.assertEqual(len(steer), 1)
        self.assertIn("https://devpost.com/hackathons",
                      steer[0]["content"])
        self.assertIsNone(loop.tool_names)
        self.assertIn(
            "devpost.com",
            loop.sentinel.spec_context.get("browser_domains") or [])

    def test_denied_tool_reply_gets_tool_list(self):
        # Round 10 research-a/b: the reply denies a tool
        # the subset hid — the loop answers with the tool
        # list and widens the schemas, instead of the
        # generic nudge. The denial arrives after one
        # search, so no search-open steer has fired yet:
        # the tool list is what shows the model the tool.
        listing = {"route": "duckduckgo-html",
                   "title": "solo hackathon",
                   "text": "Top web results for 'solo hackathon "
                           "open now deadline':\n1. Devpost - "
                           "https://devpost.com/hackathons "
                           "(submissions open, deadline "
                           "31 Dec 2026)",
                   "source": "DuckDuckGo",
                   "url": "https://devpost.com/hackathons"}
        denial = ("I was unable to complete the request because "
                  "the available toolset does not include a "
                  "web-page browsing capability (e.g., "
                  "browser_open or browser_read).")
        with mock.patch.object(search_tool, "search",
                               return_value=listing):
            model = ScriptedModel([
                native("web_search",
                       {"query": "solo hackathon open now"}),
                text(denial),
                native("finish",
                       {"summary":
                           "Found open solo hackathons including "
                           "Devpost at "
                           "https://devpost.com/hackathons, "
                           "deadline 31 December 2026.",
                        "outputs": []}),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root,
                            tool_names=tasktools.task_tool_names(
                                RESEARCH_A_TASK))
            res = loop.run(RESEARCH_A_TASK, task_id="research-a")
        self.assertEqual(res.status, "done")
        nudges = [m["content"] for m in model.seen[2]
                  if m.get("role") == "user"]
        self.assertTrue(any(
            "browser_open is a tool you can call" in (c or "")
            and "browser_read" in (c or "")
            for c in nudges))
        self.assertIsNone(loop.tool_names)

    def test_names_unseen_tool_only_matches_hidden_tools(self):
        subset = ["finish", "write_file", "read_file",
                  "list_files", "run_python", "web_search",
                  "repo_tree"]
        self.assertEqual(
            _names_unseen_tool(
                "the toolset does not include browser_open",
                subset),
            "browser_open")
        self.assertIsNone(
            _names_unseen_tool(
                "I used web_search and will finish now.",
                subset))
        self.assertIsNone(
            _names_unseen_tool(
                "the toolset does not include browser_open",
                None))


class CarryTheFileTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_prose_file_finish_must_carry_it(self):
        # Round 10 planning-a: a finish describing a plan
        # file is bounced; the repair offers the file's own
        # content; finishing with it lands.
        model = ScriptedModel([
            native("write_file", {"path": "hackathon_plan.md",
                                  "content": PLAN_CONTENT}),
            native("finish", {"summary": PLAN_DESCRIBING,
                              "outputs": ["hackathon_plan.md"]}),
            native("finish", {"summary": PLAN_CONTENT,
                              "outputs": ["hackathon_plan.md"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(PLAN_TASK, task_id="planning-a")
        self.assertEqual(res.status, "done")
        self.assertIn("Define MVP", res.summary)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("describes the answer",
                      rejected[0].result_summary)

    def test_file_deliverable_carried_judges_content(self):
        self.assertFalse(_file_deliverable_carried(
            PLAN_CONTENT, PLAN_DESCRIBING))
        self.assertTrue(_file_deliverable_carried(
            PLAN_CONTENT,
            "Day 1: Define MVP - list the core features for "
            "the demo. Day 2: Draft README outline."))
        sentence = ("Our app makes sending money easy, and "
                    "thousands use it daily for all their "
                    "transaction needs.")
        self.assertFalse(_file_deliverable_carried(
            sentence,
            "Created a concise app store description sentence "
            "and saved it to app_store_description.txt."))
        self.assertTrue(_file_deliverable_carried(
            sentence, sentence))

    def test_carry_repair_offers_file_content(self):
        state = {"task_text": PLAN_TASK,
                 "messages": [],
                 "task_dir": self.root,
                 "steps": [], "produced": ["hackathon_plan.md"]}
        with open(os.path.join(self.root, "hackathon_plan.md"),
                  "w") as f:
            f.write(PLAN_CONTENT)
        repair = _carry_repair_summary(state, PLAN_DESCRIBING)
        self.assertEqual(repair, PLAN_CONTENT)


class FormatFileTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_format_a_finish_must_match_its_file(self):
        # Round 10 format-a, replayed: the finish presents
        # corrected JSON while claiming output.json, but the
        # file still holds the rejected string amount — the
        # finish is rejected with the differing key named;
        # rewriting the file first lands it.
        task = ("Give me a JSON object with exactly the keys "
                "name, chain, amount for: 2.5 SOL belonging to "
                "Adaeze on Solana. Nothing else in your reply "
                "but the JSON.")
        model = ScriptedModel([
            native("write_file",
                   {"path": "output.json",
                    "content":
                        '{"name": "Adaeze", "chain": "Solana", '
                        '"amount": "2.5 SOL"}'}),
            native("finish",
                   {"summary":
                       '{"name": "Adaeze", "chain": "Solana", '
                       '"amount": 2.5}',
                    "outputs": ["output.json"]}),
            native("write_file",
                   {"path": "output.json",
                    "content":
                        '{"name": "Adaeze", "chain": "Solana", '
                        '"amount": 2.5}'}),
            native("finish",
                   {"summary":
                       '{"name": "Adaeze", "chain": "Solana", '
                       '"amount": 2.5}',
                    "outputs": ["output.json"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(task, task_id="format-a")
        self.assertEqual(res.status, "done")
        self.assertIn('"amount": 2.5', res.summary)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("differs from output.json",
                      rejected[0].result_summary)
        self.assertIn("amount", rejected[0].result_summary)
        with open(os.path.join(
                res.task_dir, "output.json")) as f:
            self.assertEqual(json.load(f)["amount"], 2.5)

    def test_json_differs_names_the_keys(self):
        task_dir = tempfile.mkdtemp(prefix="lille-json-")
        try:
            with open(os.path.join(task_dir, "output.json"),
                      "w") as f:
                f.write('{"name": "Adaeze", "chain": "Solana", '
                        '"amount": "2.5 SOL"}')
            state = {"task_text": "x", "messages": [],
                     "task_dir": task_dir, "steps": [],
                     "produced": ["output.json"]}
            reason = _finish_json_differs_from_file(
                state,
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": 2.5}',
                ["output.json"])
            self.assertIsNotNone(reason)
            self.assertIn("amount", reason)
            self.assertIsNone(_finish_json_differs_from_file(
                state,
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": "2.5 SOL"}',
                ["output.json"]))
        finally:
            shutil.rmtree(task_dir, ignore_errors=True)


class MiscountTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_writing_a_miscount_bounces_with_computed_value(self):
        # Round 10 writing-a: the draft is 204 characters;
        # the finish claims 279. The recount names 204.
        state = {"task_text": WRITING_A_TASK,
                 "messages": [asst(WRITING_A_DRAFT)],
                 "task_dir": "/tmp", "steps": [],
                 "produced": [], "baseline": {}}
        self.assertEqual(len(WRITING_A_DRAFT), 202)
        bad = _miscounted_assertion(
            "Drafted an X post (279 characters) announcing "
            "wallet app support for sending Bitcoin over "
            "Lightning Network.", state, [])
        self.assertIsNotNone(bad)
        self.assertEqual(bad[0], "279")
        self.assertEqual(bad[1], "characters")
        self.assertEqual(bad[2], 202)
        self.assertIsNone(_miscounted_assertion(
            "Drafted an X post (202 characters) announcing "
            "wallet app support for sending Bitcoin over "
            "Lightning Network.", state, []))

    def test_miscount_skips_ambiguous_referents(self):
        # Two candidate texts: the count could describe
        # either, so it is not judged here.
        state = {"task_text": WRITING_A_TASK,
                 "messages": [asst(WRITING_A_DRAFT),
                              asst("Here is a second long reply "
                                   "that also counts as a "
                                   "candidate text for the check.")],
                 "task_dir": "/tmp", "steps": [],
                 "produced": [], "baseline": {}}
        self.assertIsNone(_miscounted_assertion(
            "Drafted an X post (279 characters).", state, []))

    def test_miscount_never_rejudges_a_counted_count(self):
        # A count the evidence already earns (counted with
        # run_python) is not bounced against a reply.
        state = {"task_text": "How many rows are there?",
                 "messages": [
                     call_msg("run_python", "c1"),
                     tool_msg("run_python", "count: 39 rows",
                            "c1"),
                     asst("The table holds 39 rows in total, "
                          "counted from the full list.")],
                 "task_dir": "/tmp", "steps": [],
                 "produced": [], "baseline": {}}
        self.assertIsNone(_miscounted_assertion(
            "The table holds 39 rows.", state, []))

    def test_counted_value_rows_and_words(self):
        table = ("| Name | Chain | Amount |\n"
                 "|---|---|---|\n"
                 "| Adaeze | Solana | 2.5 |\n"
                 "| Musa | Bitcoin | 0.014 |\n")
        self.assertEqual(_counted_value(table, "rows"), 2)
        self.assertEqual(_counted_value("one two three", "words"),
                         3)
        self.assertEqual(_counted_value("abc", "characters"), 3)

    def test_writing_a_loop_rejects_then_lands(self):
        model = ScriptedModel([
            text(WRITING_A_DRAFT),
            native("finish",
                   {"summary":
                       "Drafted an X post (279 characters) "
                       "announcing Fluid wallet support for "
                       "sending Bitcoin over Lightning Network, "
                       "with one hashtag (#Lightning).",
                    "outputs": [WRITING_A_DRAFT]}),
            native("finish",
                   {"summary":
                       "Drafted an X post (279 characters) "
                       "announcing Fluid wallet support for "
                       "sending Bitcoin over Lightning Network, "
                       "with one hashtag (#Lightning).",
                    "outputs": []}),
            native("finish",
                   {"summary":
                       "Drafted an X post (202 characters) "
                       "announcing Fluid wallet support for "
                       "sending Bitcoin over Lightning Network, "
                       "with one hashtag (#Lightning).",
                    "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(WRITING_A_TASK, task_id="writing-a")
        self.assertEqual(res.status, "done")
        # (v1.0.36, round-21 fix 1) The described-only
        # summary no longer lands even with a true count:
        # the draft itself is carried into the finish.
        self.assertIn("Lightning", res.summary)
        self.assertNotIn("Drafted an X post", res.summary)
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertTrue(any("counts 202 characters" in
                            (s.result_summary or "")
                            for s in rejected))


class BrowserLaneAndRouterTests(unittest.TestCase):
    def test_load_patience_fix_is_wired_in(self):
        # Round 10 class 7, first item: the browser-lane
        # load-patience fix that landed after 1.0.24 staged
        # — 120s navigate budget, paced re-navigation on
        # chrome-error, 480s open RPC budget.
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(
                root, "free_agent", "tools", "capture",
                "browse.mjs")) as f:
            driver = f.read()
        self.assertIn("const NAV_TIMEOUT_MS = 120000;", driver)
        self.assertIn("const LOAD_ATTEMPTS = 3;", driver)
        self.assertIn("await sleep(attempt * 8000);", driver)
        with open(os.path.join(
                root, "free_agent", "browsertools.py")) as f:
            tools = f.read()
        self.assertIn("480 if action == \"open\" else 120", tools)

    def test_empty_200_is_not_an_http_error(self):
        # Round 10 minor artefact: a 200 with no usable
        # reply was tallied as an HTTP error ("http-200").
        r = Router(cfg_with([prov("r1")]),
                   transport=lambda p, m: (200, "", None))
        with self.assertRaises(Exception):
            r.chat([{"role": "user", "content": "hi"}])
        outcomes = [e.outcome for e in r.audit]
        self.assertIn("empty-reply", outcomes)
        self.assertNotIn("http-200", outcomes)


if __name__ == "__main__":
    unittest.main()
