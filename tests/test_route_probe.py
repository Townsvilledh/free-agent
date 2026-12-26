"""Pre-flight route probe (free_agent/routeprobe.py) — unit tests.

No live calls: the model-list fetcher and every router transport are
stubs. What is pinned:
- verdict logic: groq serving -> ROUTE_OK exit 0; groq 429 (or every
  route down) -> ROUTE_STARVED exit 1; no key at all -> ROUTE_ERROR
  exit 2;
- the probe makes exactly ONE completion attempt on groq and reads
  the route audit (it never re-runs the completion to chase a 429);
- per-route rate-limit detail is reported (Retry-After from the
  completion transport, x-ratelimit-* headers from the model list);
- the probe never prints the key/surrogate and never reorders the
  production provider catalogue.
"""
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import routeprobe
from free_agent.config import Config, ProviderCfg
from free_agent.router import Router

SECRET = "SECRET-XYZ-surrogate"


def stub_config():
    """Catalogue-order config (as Config.from_env builds it): keyless
    pair first in the list, groq after them — the router's
    effective_providers computes the walk order (own keys lead)."""
    cfg = Config()
    cfg.providers = [
        ProviderCfg("keyless-pollinations", "https://text.pollinations.ai/openai", "",
                    ["openai"], keyless=True, cooldown_seconds=45),
        ProviderCfg("ai-horde", "https://stablehorde.net/api/v2", "",
                    ["any"], keyless=True, cooldown_seconds=300, kind="horde"),
        ProviderCfg("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                    ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]),
    ]
    return cfg


def ok_message(content="OK"):
    return {"role": "assistant", "content": content}


class FakeTransports:
    """Stub raw/horde transports: canned (status, message, retry_after)
    per provider name, with a call count per provider."""

    def __init__(self, replies):
        # replies: {provider_name: (status, message_or_text, retry_after)}
        self.replies = replies
        self.calls = []

    def raw(self, provider, messages, tools=None):
        self.calls.append(provider.name)
        status, message, retry_after = self.replies[provider.name]
        return status, message, retry_after

    def horde(self, provider, messages):
        self.calls.append(provider.name)
        status, text, retry_after = self.replies[provider.name]
        return status, text, retry_after


def stub_router(config, replies):
    transports = FakeTransports(replies)
    router = Router(config)
    router.clock = lambda: 1000.0
    router.sleeper = lambda s: None
    router.raw_transport = transports.raw
    router.horde_transport = transports.horde
    router.transports = transports
    return router


def stub_list_ok(provider):
    return {"status": 200,
            "models": ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"],
            "error": None,
            "ratelimit": {"x-ratelimit-remaining-requests": "998",
                          "x-ratelimit-remaining-tokens": "7990",
                          "x-ratelimit-reset-tokens": "12.5s"}}


class VerdictTests(unittest.TestCase):
    def test_verdict_logic(self):
        self.assertEqual(routeprobe.verdict_for(True), ("ROUTE_OK", 0))
        self.assertEqual(routeprobe.verdict_for(False), ("ROUTE_STARVED", 1))
        self.assertEqual(routeprobe.verdict_for(False, probe_ran=False),
                         ("ROUTE_ERROR", 2))


class ProbeTests(unittest.TestCase):
    def run_probe(self, replies, list_fn=None):
        cfg = stub_config()
        router = stub_router(cfg, replies)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": SECRET}):
            result, code = routeprobe.run_probe(
                config=cfg, router=router,
                list_models_fn=list_fn or stub_list_ok, out=out)
        return cfg, router, result, code, out.getvalue()

    def test_groq_serving_gives_route_ok_exit_0(self):
        replies = {
            "groq": (200, ok_message(), None),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        }
        cfg, router, result, code, text = self.run_probe(replies)
        self.assertEqual(code, 0)
        self.assertEqual(result["verdict"], "ROUTE_OK")
        self.assertTrue(result["groq_served"])
        self.assertIn("ROUTE_OK groq", text)
        # Exactly ONE completion attempt, on groq — the walk stops
        # at the first serving route; nothing else was tried.
        self.assertEqual(router.transports.calls, ["groq"])

    def test_groq_429_gives_route_starved_exit_1(self):
        replies = {
            "groq": (429, None, 120),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        }
        cfg, router, result, code, text = self.run_probe(replies)
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "ROUTE_STARVED")
        self.assertFalse(result["groq_served"])
        self.assertIn("ROUTE_STARVED groq", text)
        self.assertIn(("groq", "http-429"),
                      result["completion"]["route_events"])
        # The transport's Retry-After is surfaced, and the route's
        # cooling-until time follows from it (fake clock 1000 + 120).
        self.assertEqual(result["completion"]["retry_after"]["groq"], 120)
        self.assertIn("groq", result["completion"]["cooling_until"])
        # Groq was attempted exactly once — no re-run chasing the 429.
        self.assertEqual(router.transports.calls.count("groq"), 1)

    def test_all_routes_down_gives_route_starved(self):
        replies = {
            "groq": (429, None, None),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        }
        cfg, router, result, code, text = self.run_probe(replies)
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "ROUTE_STARVED")
        self.assertTrue(result["completion"]["queued"])

    def test_all_providers_failed_exception_is_starved_not_crash(self):
        # (v1.0.23, battery fix 8) 400s demote like other
        # request-shape failures: the walk returns a queued
        # result with the routes cooling, and the probe
        # reports starvation — it does not crash.
        replies = {
            "groq": (400, None, None),
            "keyless-pollinations": (400, None, None),
            "ai-horde": (400, "", None),
        }
        cfg, router, result, code, text = self.run_probe(replies)
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "ROUTE_STARVED")
        self.assertIn("ROUTE_STARVED groq", text)
        self.assertTrue(result["completion"]["queued"])
        self.assertIn("groq", result["completion"]["cooling_until"])

    def test_no_key_gives_route_error_exit_2(self):
        cfg = stub_config()
        router = stub_router(cfg, {
            "groq": (200, ok_message(), None),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        })
        env = {k: v for k, v in os.environ.items()
               if k != "GROQ_API_KEY"}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            result, code = routeprobe.run_probe(
                config=cfg, router=router,
                list_models_fn=stub_list_ok, out=out)
        self.assertEqual(code, 2)
        self.assertEqual(result["verdict"], "ROUTE_ERROR")
        self.assertIn("ROUTE_ERROR groq", out.getvalue())
        # The model list was never attempted without a key.
        self.assertIsNone(result["model_list"])

    def test_model_list_headers_reported_and_key_never_printed(self):
        replies = {
            "groq": (200, ok_message(), None),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        }
        cfg, router, result, code, text = self.run_probe(replies)
        self.assertIn("x-ratelimit-remaining-requests=998", text)
        self.assertIn("x-ratelimit-remaining-tokens=7990", text)
        self.assertIn("openai/gpt-oss-120b present", text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn(SECRET, json.dumps(result))

    def test_probe_does_not_reorder_production_config(self):
        cfg = stub_config()
        before = [p.name for p in cfg.providers]
        replies = {
            "groq": (429, None, 60),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        }
        self.run_probe(replies)
        self.assertEqual([p.name for p in cfg.providers], before)
        # Catalogue order is untouched (keyless listed first); the
        # WALK order is the router's own effective_providers, groq
        # first among enabled own keys — the probe changed neither.
        from free_agent.router import effective_providers
        self.assertEqual(effective_providers(cfg.providers)[0].name, "groq")

    def test_json_mode_is_parseable_and_carries_verdict(self):
        cfg = stub_config()
        router = stub_router(cfg, {
            "groq": (200, ok_message(), None),
            "keyless-pollinations": (402, None, None),
            "ai-horde": (0, "", None),
        })
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": SECRET}):
            code = routeprobe.main(["--json"], out=out, config=cfg,
                                   router=router,
                                   list_models_fn=stub_list_ok)
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["verdict"], "ROUTE_OK")
        self.assertTrue(parsed["groq_served"])


class ListModelsTests(unittest.TestCase):
    def test_success_parses_models_and_headers(self):
        class Resp:
            status = 200
            headers = {"x-ratelimit-remaining-requests": "999",
                       "x-ratelimit-remaining-tokens": "8000",
                       "x-ratelimit-reset-tokens": "0.5s"}

            def read(self):
                return json.dumps({"data": [{"id": "openai/gpt-oss-120b"},
                                            {"id": "llama-3.3-70b-versatile"}]}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        provider = ProviderCfg("groq", "https://api.groq.com/openai/v1",
                               "GROQ_API_KEY", ["openai/gpt-oss-120b"])
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": SECRET}):
            result = routeprobe.list_models(provider, urlopen=lambda *a, **k: Resp())
        self.assertEqual(result["status"], 200)
        self.assertIn("openai/gpt-oss-120b", result["models"])
        self.assertEqual(result["ratelimit"]["x-ratelimit-remaining-tokens"], "8000")
        self.assertIsNone(result["error"])

    def test_429_body_message_is_kept_truncated(self):
        import urllib.error
        body = json.dumps({"error": {"message":
            "Rate limit reached for model openai/gpt-oss-120b on tokens "
            "per day (TPD): Limit 200000, Used 200000, Requested 1234."}}).encode()

        class FakeHeaders(dict):
            def get(self, k, default=None):
                return super().get(k.lower(), default)

        err = urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/models", 429,
            "Too Many Requests",
            FakeHeaders({"retry-after": "3600"}), io.BytesIO(body))
        provider = ProviderCfg("groq", "https://api.groq.com/openai/v1",
                               "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        def raising(*a, **k):
            raise err

        with mock.patch.dict(os.environ, {"GROQ_API_KEY": SECRET}):
            result = routeprobe.list_models(provider, urlopen=raising)
        self.assertEqual(result["status"], 429)
        self.assertIn("tokens per day (TPD)", result["error"])
        self.assertIn("Used 200000", result["error"])
        self.assertEqual(result["ratelimit"]["retry-after"], "3600")


if __name__ == "__main__":
    unittest.main()
