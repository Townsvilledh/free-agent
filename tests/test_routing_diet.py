"""v1.0.22 routing fix — the token diet, persistent route
health, per-route budgeting, and the widened keyless chain.

Born of battery round 7 (router audit 2026-12-07): Groq 429
in all 24 tasks, ~1.34M tokens of demand against a 200k/day
pool, while the subsetting machinery sat unused on the
--task path and three hunts' worth of keyless routes sat
unwired. These pins hold:

- plain tasks derive their schema subset from their own
  words (spec runs have subsetted since v0.8), compact
  schemas ride every subset call, and the subset is a WIRE
  optimisation only — a real tool called from outside the
  subset executes and escalates the run to the full set, as
  does the unknown-tool repair;
- held-out phrasings: the derivation keys on task CLASS
  signals, never on battery sentences;
- the raw transport sends a max_tokens cap (per-provider);
- Groq's rotation spare is a model that exists on the
  account (llama-3.1-8b-instant), not the 404ing versatile;
- route cooldowns/fail counts/call budgets persist across
  processes via route_health.json beside the task store;
- Kilo's documented 200 req/hr/IP cap is a router budget:
  the walk rotates BEFORE the cap, and the budget state is
  part of the persisted health;
- the keyless walk order is Kilo -> BlockRun -> ch.at ->
  free.ai -> Pollinations -> AI Horde, all keyless, all
  untrusted for private content;
- FREEAGENT_PACE_SECONDS reaches the engine's loops
  (battery pacing under Groq's 8k TPM line).
"""
import io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import tasktools
from free_agent.config import Config, ProviderCfg
from free_agent.loop import TaskLoop
from free_agent.router import Router, effective_providers
from free_agent.routes import live_chain
from free_agent.taskstore import TaskEngine


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def provider(name):
    cfg = Config.from_env()
    for p in cfg.providers:
        if p.name == name:
            return p
    raise AssertionError(f"no provider {name}")


# ---------- schema subsets: derivation ----------

class TaskToolNamesTests(unittest.TestCase):
    def test_plain_file_task_is_core_only(self):
        names = tasktools.task_tool_names(
            "Write a haiku about rain into notes.txt")
        self.assertEqual(set(tasktools.CORE_TOOLS), set(names))

    def test_subset_is_much_smaller_than_full_set(self):
        names = tasktools.task_tool_names(
            "Write a haiku about rain into notes.txt")
        sub = len(json.dumps(tasktools.schemas_for(names)))
        full = len(json.dumps(tasktools.TOOL_SCHEMAS))
        self.assertLess(sub, full // 3)

    def test_held_out_browser_phrasing(self):
        # Not a battery sentence: a novel wording of the
        # browser class must still derive the browser group.
        names = tasktools.task_tool_names(
            "Log in to the community forum and read the "
            "announcement thread for me")
        for n in tasktools.BROWSER_TOOLS:
            self.assertIn(n, names)

    def test_held_out_x_phrasing(self):
        names = tasktools.task_tool_names(
            "Post a short update to my X profile about the launch")
        for n in tasktools.X_TOOLS + tasktools.BROWSER_TOOLS:
            self.assertIn(n, names)

    def test_held_out_mail_and_calendar_phrasings(self):
        mail = tasktools.task_tool_names(
            "Check my inbox for the invoice from the venue")
        for n in tasktools.MAIL_TOOLS:
            self.assertIn(n, mail)
        cal = tasktools.task_tool_names(
            "What is on my calendar tomorrow morning?")
        for n in tasktools.CALENDAR_TOOLS:
            self.assertIn(n, cal)

    def test_held_out_video_and_git_phrasings(self):
        vid = tasktools.task_tool_names(
            "Assemble the clips into a video with narration")
        for n in tasktools.VIDEO_TOOLS:
            self.assertIn(n, vid)
        git = tasktools.task_tool_names(
            "Clone the repository, run its test suite, and "
            "commit the fix")
        for n in tasktools.GIT_TOOLS:
            self.assertIn(n, git)

    def test_url_task_derives_browser(self):
        names = tasktools.task_tool_names(
            "Read https://en.wikipedia.org/wiki/Lagos and "
            "summarise it into a file")
        for n in tasktools.BROWSER_TOOLS:
            self.assertIn(n, names)


# ---------- schema subsets: loop behaviour ----------

class RecordingModel:
    """Plays a scripted list of replies; records the tool
    schema names each call was sent."""

    def __init__(self, script):
        self.script = list(script)
        self.sent = []

    def __call__(self, messages, tools):
        self.sent.append([t["function"]["name"] for t in tools])
        return self.script.pop(0)


class SchemaEscalationTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-diet-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_task_path_sends_subset_first(self):
        model = RecordingModel([
            native("write_file", {"path": "a.txt", "content": "x"}),
            native("finish", {"summary": "wrote a.txt",
                              "outputs": ["a.txt"]}),
        ])
        eng = TaskEngine(workspace_root=self.root, model_call=model)
        rec = eng.start("Write the letter x into a file")
        self.assertEqual(rec["state"], "completed")
        self.assertLess(len(model.sent[0]), len(tasktools.TOOL_SCHEMAS))
        self.assertIn("write_file", model.sent[0])
        self.assertNotIn("browser_open", model.sent[0])

    def test_out_of_subset_real_tool_executes_and_escalates(self):
        # The job's words are plain file work, but the model
        # reaches for browser_wait (a real tool outside the
        # subset): the call must EXECUTE (the Sentinel's
        # allowlist never narrowed) and the next call must
        # carry the full schema set.
        model = RecordingModel([
            native("browser_wait", {"seconds": 0}),
            native("finish", {"summary": "done waiting"}),
        ])
        eng = TaskEngine(workspace_root=self.root, model_call=model)
        rec = eng.start("Write the letter x into a file")
        self.assertEqual(rec["state"], "completed")
        self.assertEqual(len(model.sent[1]),
                         len(tasktools.TOOL_SCHEMAS))
        self.assertTrue(rec["checkpoint"]["schemas_escalated"])

    def test_unknown_tool_repair_escalates(self):
        model = RecordingModel([
            native("LFM", {"query": "anything"}),
            native("finish", {"summary": "recovered"}),
        ])
        eng = TaskEngine(workspace_root=self.root, model_call=model)
        rec = eng.start("Write the letter x into a file")
        self.assertEqual(rec["state"], "completed")
        self.assertEqual(len(model.sent[1]),
                         len(tasktools.TOOL_SCHEMAS))
        self.assertTrue(rec["checkpoint"]["schemas_escalated"])

    def test_escalation_rides_resume(self):
        # A checkpoint that already escalated resumes on the
        # full set even though the fresh loop re-derives the
        # subset from the task text.
        model = RecordingModel([
            native("finish", {"summary": "resumed done"}),
        ])
        eng = TaskEngine(workspace_root=self.root, model_call=model)
        loop = eng._loop_for(eng.store.create("Write the letter x"))
        snap = {"task_id": "t-resume", "task_text": "Write the letter x",
                "task_dir": os.path.join(self.root, "t-resume"),
                "messages": [{"role": "system", "content": "s"},
                             {"role": "user", "content": "Write the letter x"}],
                "steps": [], "iterations_done": 1,
                "schemas_escalated": True}
        os.makedirs(snap["task_dir"], exist_ok=True)
        result = loop.resume(snap)
        self.assertEqual(result.status, "done")
        self.assertEqual(len(model.sent[0]),
                         len(tasktools.TOOL_SCHEMAS))


# ---------- max_tokens on the raw transport ----------

class FakeResponse:
    def __init__(self, payload):
        self.status = 200
        self._body = json.dumps(payload).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class MaxTokensTests(unittest.TestCase):
    def _capture_body(self, prov):
        router = Router(Config())
        seen = {}

        def fake_urlopen(req, timeout=0):
            seen["body"] = json.loads(req.data.decode())
            return FakeResponse({"choices": [{"message": {
                "role": "assistant", "content": "ok"}}]})

        with mock.patch("free_agent.router.urllib.request.urlopen",
                        fake_urlopen):
            status, _msg, _ra = router._http_raw_transport(
                prov, [{"role": "user", "content": "hi"}],
                tools=tasktools.schemas_for(["finish"]))
        self.assertEqual(status, 200)
        return seen["body"]

    def test_default_cap_sent(self):
        body = self._capture_body(provider("keyless-pollinations"))
        self.assertEqual(body["max_tokens"], 2000)

    def test_reasoning_route_gets_generous_cap(self):
        body = self._capture_body(provider("keyless-blockrun"))
        self.assertEqual(body["max_tokens"], 4096)
        body = self._capture_body(provider("keyless-kilo"))
        self.assertEqual(body["max_tokens"], 4096)


# ---------- Groq spare ----------

class GroqSpareTests(unittest.TestCase):
    def test_spare_is_the_live_8b(self):
        groq = provider("groq")
        self.assertEqual(groq.models[0], "openai/gpt-oss-120b")
        self.assertIn("llama-3.1-8b-instant", groq.models)

    def test_dead_model_not_listed(self):
        self.assertNotIn("llama-3.3-70b-versatile",
                         provider("groq").models)


# ---------- persistent route health + budgeting ----------

class FakeClock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def budgeted_router(clock):
    cfg = Config()
    cfg.providers = [
        ProviderCfg("budgeted", "https://example.invalid", "",
                    ["m"], keyless=True, hourly_budget=2),
        ProviderCfg("spare-route", "https://example.invalid", "",
                    ["m"], keyless=True),
    ]
    return Router(cfg, clock=clock)


class RouteHealthTests(unittest.TestCase):
    def test_snapshot_restore_round_trip(self):
        clock = FakeClock()
        r1 = budgeted_router(clock)
        r1.cooldowns["budgeted"] = clock.now + 500
        r1.fail_counts["budgeted"] = 3
        r1._record_call("budgeted")
        snap = r1.health_snapshot()
        r2 = budgeted_router(clock)
        r2.restore_health(snap)
        self.assertEqual(r2.cooldowns["budgeted"], clock.now + 500)
        self.assertEqual(r2.fail_counts["budgeted"], 3)
        self.assertEqual(len(r2.call_log["budgeted"]), 1)

    def test_expired_cooldown_not_restored(self):
        clock = FakeClock()
        r1 = budgeted_router(clock)
        r1.cooldowns["budgeted"] = clock.now - 5
        r2 = budgeted_router(clock)
        r2.restore_health(r1.health_snapshot())
        self.assertNotIn("budgeted", r2.cooldowns)

    def test_budget_rotates_before_cap(self):
        clock = FakeClock()
        router = budgeted_router(clock)
        calls = []

        def raw(prov, messages, tools=None):
            calls.append(prov.name)
            return 200, {"content": "ok", "tool_calls": None}, None

        router.raw_transport = raw
        router.complete([{"role": "user", "content": "a"}])
        router.complete([{"role": "user", "content": "b"}])
        out = router.complete([{"role": "user", "content": "c"}])
        # Third call: the budgeted route is at its 2/hr cap,
        # so the walk rotates to the spare WITHOUT a call.
        self.assertEqual(calls, ["budgeted", "budgeted", "spare-route"])
        self.assertEqual(out["provider"], "spare-route")
        self.assertIn("budget-skip",
                      [e.outcome for e in router.audit])

    def test_health_file_crosses_processes(self):
        root = tempfile.mkdtemp(prefix="lille-health-")
        try:
            loop1 = TaskLoop(workspace_root=root)
            loop1.router.cooldowns["groq"] = 9999999999.0
            loop1._persist_route_health()
            self.assertTrue(os.path.isfile(
                os.path.join(root, "route_health.json")))
            loop2 = TaskLoop(workspace_root=root)
            self.assertEqual(loop2.router.cooldowns.get("groq"),
                             9999999999.0)
        finally:
            shutil.rmtree(root, ignore_errors=True)


# ---------- the widened keyless chain ----------

class KeylessChainTests(unittest.TestCase):
    EXPECTED = ["keyless-kilo", "keyless-blockrun", "keyless-chat",
                "keyless-freeai", "keyless-pollinations", "ai-horde"]

    def test_walk_order_without_own_keys(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = Config.from_env()
        order = [p.name for p in effective_providers(cfg.providers)
                 if getattr(p, "keyless", False)]
        self.assertEqual(order, self.EXPECTED)

    def test_routes_table_matches(self):
        keyless_live = [n for n in live_chain("text")
                        if n.startswith("keyless-") or n == "ai-horde"]
        self.assertEqual(keyless_live, self.EXPECTED)

    def test_all_keyless_untrusted_and_keyless(self):
        for name in self.EXPECTED:
            p = provider(name)
            self.assertTrue(p.keyless, name)
            self.assertFalse(p.trusted_for_private, name)
            self.assertTrue(p.enabled, name)
            self.assertEqual(p.key(), "", name)

    def test_kilo_shape(self):
        kilo = provider("keyless-kilo")
        self.assertEqual(kilo.base_url, "https://api.kilo.ai")
        self.assertEqual(kilo.chat_path,
                         "/api/gateway/chat/completions")
        self.assertEqual(kilo.models,
                         ["nvidia/nemotron-3-ultra-550b-a55b:free",
                          "kilo-auto/free",
                          "nvidia/nemotron-3.5-lightning:free"])
        self.assertEqual(kilo.hourly_budget, 200)

    def test_blockrun_behind_kilo(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = Config.from_env()
        order = [p.name for p in effective_providers(cfg.providers)]
        self.assertLess(order.index("keyless-kilo"),
                        order.index("keyless-blockrun"))
        self.assertLess(order.index("keyless-blockrun"),
                        order.index("keyless-pollinations"))

    def test_chat_and_freeai_shapes(self):
        chat = provider("keyless-chat")
        self.assertEqual(chat.base_url, "https://ch.at")
        self.assertEqual(chat.chat_path, "/v1/chat/completions")
        self.assertEqual(chat.models, ["gpt-4o"])
        freeai = provider("keyless-freeai")
        self.assertEqual(freeai.base_url, "https://api.free.ai")
        self.assertEqual(freeai.chat_path, "/v1/chat/completions")


# ---------- pacing (item 5: verify the mechanism) ----------

class PacingTests(unittest.TestCase):
    def test_env_pace_reaches_engine_loop(self):
        root = tempfile.mkdtemp(prefix="lille-pace-")
        try:
            with mock.patch.dict(os.environ,
                                 {"FREEAGENT_PACE_SECONDS": "7"}):
                eng = TaskEngine(workspace_root=root,
                                 model_call=lambda m, t: {})
                rec = eng.store.create("pace me")
                loop = eng._loop_for(rec)
                self.assertEqual(loop.pace_seconds, 7.0)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
