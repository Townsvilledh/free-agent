"""Cheap pre-flight route probe — battery gate for the Groq own-key route.

Run BEFORE a battery round, through the hostkeys launcher (the same
surrogate path the battery uses, so the real key is never on disk):

    cd ~/workspace/.worktrees/lille-104 && \
      python3 -m free_agent.hostkeys -- python3 -m free_agent.routeprobe

Cost: one model list (a free read, no tokens) + exactly ONE short
completion. The completion goes through the exact path a battery task
uses — Router.complete(..., category="task") — with an empty tool set
so the probe itself stays tiny (a battery task's full 38-tool schema
payload is ~4k tokens a call; the probe sends none of it).

Verdicts (also the exit codes):
    ROUTE_OK groq        exit 0 — Groq served the completion.
    ROUTE_STARVED groq   exit 1 — Groq served nothing. Label the
                         round a keyless-brain grade, not a fair round.
    ROUTE_ERROR          exit 2 — the probe itself could not run
                         (no Groq key in the environment, groq
                         provider absent, both steps failed).

SCOPE — read before gating on ROUTE_OK: the probe completion is TINY
(~30 tokens: no tools payload, one-word reply). ROUTE_OK certifies
that Groq serves a minimal completion right now — the key is alive
and the remainder is not zero. It does NOT certify that a battery
task's first call fits: that call carries the system prompt + the
full 38-tool schemas (~5.5k tokens), so a thin remainder can pass
this probe and still 429 the battery. Live evidence 2026-11-29:
after round 4 starved (00:24–01:03 UTC), the tiny probe served at
01:48 and a ~5k-token diagnostic served at 01:51 — the route
recovers within ~an hour, i.e. the daily token window refills
continuously (rolling), it is NOT a hard cap that stays dead until
the next midnight. So gate on the probe AND expect early-round
per-minute pressure; a ROUTE_OK minutes before a round is a green
light for a minimal call, not a guarantee of 24 full tasks.

What the probe prints, per route: the provider, the outcome, and any
rate-limit/reset detail the response carries — the model-list
response's x-ratelimit-* headers, the completion's Retry-After (as
reported by the transport, surfaced as the route's cooling-until
time). Metadata only: model ids, counts, header values. The key, the
surrogate, and any prompt/completion content beyond the fixed probe
word are never printed.

Known gap (documented, not hidden): Groq names WHICH limit a 429 hit
(tokens-per-minute vs tokens-per-day) only in the 429 response BODY,
and the router's transports discard that body before the audit sees
it — so on a 429 the probe can report the outcome + Retry-After +
the minute-window headers, but cannot name the limit from the
completion alone. Do NOT burn a second completion to fetch the body;
if the verdict is ROUTE_STARVED, the operator already has what the
gate needs. Recording 429 bodies in the route audit is a router
change for a later build, not part of this probe.

Production route ordering is untouched: this module only READS
Config.from_env() and walks it through the normal Router. It never
reorders config.providers and never pins a route.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

# Tiny fixed prompt — generic, no battery content. One word back.
PROBE_MESSAGES = [
    {"role": "system", "content": "Reply with exactly the word OK."},
    {"role": "user", "content": "Reply with exactly the word OK."},
]

# Groq's edge rejects the default Python urllib User-Agent with a 403
# — same header the router sends for Groq (router.GROQ_USER_AGENT).
GROQ_USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# Rate-limit headers Groq documents on every response (console.groq.com
# /docs/rate-limits). x-ratelimit-*-requests is always Requests Per Day;
# x-ratelimit-*-tokens is always Tokens Per Minute. There is NO header
# for the daily token cap — a tokens-per-day exhaustion is visible only
# as a 429 (named in its body, which the router discards) or by
# elimination: minute-window headers healthy + completion still 429.
RATELIMIT_HEADERS = (
    "retry-after",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
)

VERDICT_OK = "ROUTE_OK"
VERDICT_STARVED = "ROUTE_STARVED"
VERDICT_ERROR = "ROUTE_ERROR"

# The probe measures the route's state NOW: a battery task would wait
# out a seconds-scale recovery in-run (router.route_wait_budget), but
# the probe must not sleep-and-retry its one completion into a second
# one, and must answer fast when the route is down.
PROBE_WAIT_BUDGET = 0.0
# When Groq is down the walk falls through to the keyless tail; AI
# Horde is a minutes-long queue by nature. One short poll bounds the
# probe instead of letting the tail eat the pre-flight window.
PROBE_HORDE_MAX_POLLS = 1
PROBE_HORDE_POLL_SECONDS = 5


def _fmt_ts(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%H:%M:%S UTC")


def _ratelimit_detail(headers):
    """The rate-limit/reset headers Groq documents, lowercased keys,
    values verbatim. `headers` is any mapping with .get (an
    HTTPMessage works). Missing headers are simply absent."""
    if not headers:
        return {}
    out = {}
    for name in RATELIMIT_HEADERS:
        try:
            value = headers.get(name)
        except Exception:
            value = None
        if value is not None:
            out[name] = str(value)
    return out


def list_models(provider, urlopen=None):
    """GET <groq base>/models with the provider's key, exactly as the
    router authenticates (Bearer key from the environment — the
    surrogate under hostkeys). Returns a dict: status, models (ids),
    error (short provider message, if any), ratelimit (header detail).
    Never returns or prints the key."""
    urlopen = urlopen or urllib.request.urlopen
    url = provider.base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, method="GET")
    req.add_header("User-Agent", GROQ_USER_AGENT)
    key = provider.key()
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode())
            models = [m.get("id") for m in payload.get("data", [])
                      if isinstance(m, dict)]
            return {"status": resp.status, "models": models, "error": None,
                    "ratelimit": _ratelimit_detail(resp.headers)}
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
            detail = json.loads(body).get("error", {}).get("message") or body
        except Exception:
            detail = ""
        return {"status": e.code, "models": [], "error": str(detail)[:300],
                "ratelimit": _ratelimit_detail(e.headers)}
    except Exception as e:
        return {"status": 0, "models": [], "error": f"{type(e).__name__}: {e}"[:300],
                "ratelimit": {}}


def _groq_provider(config):
    for p in config.providers:
        if p.name == "groq":
            return p
    return None


def verdict_for(groq_served, probe_ran=True):
    """Pure verdict logic (pinned by tests): Groq serving the probe
    completion is ROUTE_OK; Groq serving nothing is ROUTE_STARVED;
    a probe that could not run at all is ROUTE_ERROR."""
    if not probe_ran:
        return VERDICT_ERROR, 2
    if groq_served:
        return VERDICT_OK, 0
    return VERDICT_STARVED, 1


def run_probe(config=None, router=None, list_models_fn=None, out=None):
    """Run the probe. Returns (result dict, exit code). `out` receives
    the human-readable lines (defaults to stdout). `router` and
    `list_models_fn` are injection points for tests — production runs
    build both from the live config.

    Result shape:
      {"verdict": "ROUTE_OK"|"ROUTE_STARVED"|"ROUTE_ERROR",
       "provider": "groq",
       "groq_served": bool,
       "model_list": {...} | None,
       "completion": {"provider": str|None, "queued": bool,
                      "route_events": [(provider, outcome), ...],
                      "retry_after": {provider: seconds|None},
                      "cooling_until": {provider: "HH:MM:SS UTC"}}}
    """
    out = out if out is not None else sys.stdout

    def emit(line=""):
        out.write(line + "\n")
        out.flush()

    if config is None:
        from .config import Config
        config = Config.from_env()
    groq = _groq_provider(config)
    if groq is None or not groq.enabled or not os.environ.get("GROQ_API_KEY"):
        emit("groq: model list not attempted — no enabled groq provider "
             "(GROQ_API_KEY absent; run through hostkeys).")
        emit(f"{VERDICT_ERROR} groq (probe could not run: no key)")
        return ({"verdict": VERDICT_ERROR, "provider": "groq",
                 "groq_served": False, "model_list": None,
                 "completion": None}, 2)

    # (a) Model list — free read, proves the key is alive + carries the
    # rate-limit headers. Never prints the key.
    list_fn = list_models_fn or list_models
    models_result = list_fn(groq)
    ids = models_result.get("models") or []
    rl = models_result.get("ratelimit") or {}
    rl_text = ("; ".join(f"{k}={v}" for k, v in sorted(rl.items()))
               if rl else "no ratelimit headers")
    if models_result.get("status") == 200:
        served_model = ("openai/gpt-oss-120b" in ids)
        emit(f"groq: model list ok ({len(ids)} models"
             f"{'; openai/gpt-oss-120b present' if served_model else '; openai/gpt-oss-120b ABSENT'}"
             f"; {rl_text})")
    else:
        emit(f"groq: model list http-{models_result.get('status')}"
             f"{(': ' + models_result['error']) if models_result.get('error') else ''}"
             f"; {rl_text}")

    # (b) One short completion through the exact battery path:
    # Router.complete(..., category="task"). A pass-through wrapper
    # around the probe router's transports records each attempt's
    # Retry-After without changing behaviour; the walk order and the
    # transports themselves are the production ones.
    if router is None:
        from .router import Router
        router = Router(config)
    router.route_wait_budget = PROBE_WAIT_BUDGET
    router.horde_max_polls = PROBE_HORDE_MAX_POLLS
    router.horde_poll_seconds = PROBE_HORDE_POLL_SECONDS
    retry_after_seen = {}

    def _recording(raw, kind):
        def wrapped(provider, *args):
            status, message, retry_after = raw(provider, *args)
            retry_after_seen[provider.name] = retry_after
            return status, message, retry_after
        return wrapped

    # complete() uses raw_transport for OpenAI-kind routes and
    # horde_transport for the horde route; wrap both, pass through.
    base_raw = router.raw_transport
    base_horde = router.horde_transport
    router.raw_transport = _recording(base_raw, "raw")
    router.horde_transport = _recording(base_horde, "horde")
    audit_before = len(router.audit)
    completion = {"provider": None, "queued": False, "route_events": [],
                  "retry_after": {}, "cooling_until": {}}
    groq_served = False
    probe_ran = True
    try:
        result = router.complete(list(PROBE_MESSAGES), tools=None,
                                 category="task")
        completion["provider"] = result.get("provider")
        completion["queued"] = bool(result.get("queued"))
    except Exception as e:
        # AllProvidersFailed / PrivacyBlocked: the walk ran, nothing
        # served — that is starvation evidence, not a probe crash.
        from .router import AllProvidersFailed, PrivacyBlocked
        if isinstance(e, (AllProvidersFailed, PrivacyBlocked)):
            completion["provider"] = None
        else:
            emit(f"routeprobe: probe error: {type(e).__name__}: {e}")
            probe_ran = False
    finally:
        router.raw_transport = base_raw
        router.horde_transport = base_horde
    tail = router.audit[audit_before:]
    completion["route_events"] = [(ev.provider, ev.outcome) for ev in tail]
    groq_served = any(ev.provider == "groq" and ev.outcome == "ok"
                      for ev in tail)
    completion["retry_after"] = {name: retry_after_seen.get(name)
                                 for name in retry_after_seen}
    # Cooling-until is read off the router's own clock (injected in
    # tests), not the wall clock, so a stubbed clock still reports.
    now = router.clock()
    for name, unlock in router.cooldowns.items():
        if unlock > now:
            completion["cooling_until"][name] = _fmt_ts(unlock)

    for provider, outcome in completion["route_events"]:
        detail = ""
        if provider in completion["retry_after"]:
            ra = completion["retry_after"][provider]
            detail += f"; retry-after={ra}" if ra is not None else "; retry-after=none"
        if provider in completion["cooling_until"]:
            detail += f"; cooling until {completion['cooling_until'][provider]}"
        emit(f"{provider}: completion {outcome}{detail}")
    if completion["queued"]:
        emit("completion: queued — every route cooling, nothing served")
    elif completion["provider"]:
        emit(f"completion: served by {completion['provider']}")

    verdict, code = verdict_for(groq_served, probe_ran=probe_ran)
    emit(f"{verdict} groq")
    return ({"verdict": verdict, "provider": "groq",
             "groq_served": groq_served, "model_list": models_result,
             "completion": completion}, code)


def main(argv=None, out=None, config=None, router=None, list_models_fn=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    if as_json:
        # Machine-readable only: the human lines go to a scratch
        # buffer, stdout carries exactly one JSON object.
        import io
        result, code = run_probe(config=config, router=router,
                                 list_models_fn=list_models_fn,
                                 out=io.StringIO())
        (out if out is not None else sys.stdout).write(
            json.dumps(result) + "\n")
        return code
    result, code = run_probe(config=config, router=router,
                             list_models_fn=list_models_fn, out=out)
    return code


if __name__ == "__main__":
    sys.exit(main())
