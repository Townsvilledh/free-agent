"""Provider router: FALLBACK LAW + PRIVACY ROUTING.

Fallback law (Lubrica's routing discipline, applied to AI providers):
every capability has an ordered route chain (see routes.py /
ROUTES.md). The router:

- tries routes in order — OWN KEYS LEAD (v1.0.2, Ethuram 2026-11-27):
  an ENABLED personal-key provider (the user's OWN key: Groq first,
  then Gemini, Cerebras, OpenRouter, AgentRouter, custom) is tried
  FIRST, and the KEYLESS public providers (Pollinations, AI Horde)
  are the fallback; with no own key supplied the keyless pair leads
  exactly as it always has. The reorder is order-only: it never
  widens which routes are eligible for a content class (privacy
  routing below is applied per provider, before and regardless of
  position);
- respects rate limits: on HTTP 402/429/503 (or a network error) it
  COOLS THAT ROUTE DOWN — records an unlock time from the provider's
  Retry-After when the transport reports one, else the route's
  configured cooldown — and moves to the next route automatically;
  auth/config failures (401/403/404) demote the same way (v1.0.15),
  a 404 first rotates to the route's next listed model, and when
  every route is cooling but the earliest recovery is near, the
  call WAITS it out in-run and re-walks rather than queueing;
- SKIPS routes still cooling down, and returns to the preferred route
  once its cooldown expires (health re-probe is simply trying it
  first again);
- keeps the surface seamless: the caller gets ONE answer, never a raw
  provider error. The audit log records which route served (provider
  + capability/category only, never content);
- has NO silent dead ends: if every route is cooling down, it returns
  a queued result saying so plainly, with the earliest retry time —
  the task is queued, the user never has to re-send it. One-move
  composition: a multi-step task auto-continues across route switches
  because switching happens inside a single chat() call.

Privacy routing (strict, overrides availability): private content
(Gmail, account data) is NEVER routed to an untrusted route just
because it is available. Untrusted = the keyless PUBLIC endpoint,
AgentRouter (community relay, unknown retention), Groq, and every
other external provider. Private content goes only to a trusted route
(e.g. local Ollama); with no trusted route it raises PrivacyBlocked,
and with a trusted route that is merely cooling down it returns the
honest queued result. A per-task explicit override is the only way
past this, and it is logged (metadata only).

Transports return (status, text) or (status, text, retry_after_seconds).
"""
import json, threading, time, urllib.request, urllib.error
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import chatguard, privacy, recovery

# Overall wall-clock cap for one streamed model call
# (v1.0.49): slow-drip streams are cut and the route
# chain walks on instead of eating the task budget.
STREAM_DEADLINE_SECONDS = 90
# (v1.0.58, Ethuram phone defect 2026-12-15: stuck
# "waiting route / thinking" 17+ minutes.) The stream
# deadline above was checked only when a line arrived,
# the raw loop path had no overall deadline at all
# (socket inactivity only — a slow drip reset it), the
# queued route polled ~6 minutes plus drip reads, and
# retryable exhaustion re-scheduled without a bound.
# Now EVERY route attempt is bounded overall, enforced
# even if no byte ever arrives (_bounded_call), a hung
# route falls through immediately and invisibly, one
# walk is bounded, and exhaustion queues with the
# shortest-cooldown wake. No route names on surfaces.
ROUTE_TIMEOUT_SECONDS = 45.0
HORDE_TIMEOUT_SECONDS = 90.0
WALK_BUDGET_SECONDS = 180.0

FALLBACK_STATUSES = {402, 429, 503}
# v1.0.15 (battery round 2, class 1): statuses that DEMOTE a
# route in the health system. 402/429/503 are quota/transient.
# 401/403/404 are auth/config failures — the route is not
# merely busy, it is answering wrongly for this caller (a dead
# key, a credential the egress never swapped, a model the
# account does not have). Before this fix they recorded NO
# cooldown and NO fail count: a dead route led every walk,
# burned a round trip on every call, never demoted — and
# contributed no unlock time, which also hid it from the
# queued result's retry maths.
# v1.0.23 (battery fix 8): 400 joins them. A 400 means the
# route rejects the request's shape — ch.at 400'd every
# tool-call walk in round 8 (36x) with unsupported_tools
# while the walk kept paying a round trip to re-learn it.
# A route that cannot serve the request shape rests like
# any other failing route; a success clears it as usual.
DEMOTE_STATUSES = FALLBACK_STATUSES | {400, 401, 403, 404}
MAX_STREAM_CONTINUATIONS = 3
# v1.0.15 (class 1): how many times one call may wait out a
# near route recovery in-run before returning its queued
# result (see Router.route_wait_budget).
MAX_ROUTE_WAITS = 3
# (v1.0.40, round-25 fix 1) Cumulative in-run wait cap
# per call: waits may cover a base cooldown (60s) and
# a burst recovery, never the whole task wall.
MAX_ROUTE_WAIT_TOTAL = 180.0

# Groq's edge rejects the default Python urllib User-Agent with an
# HTTP 403 (live-verified 2026-11-26 via the hostkeys bridge: a valid
# credential 403'd with the default UA and succeeded with this one).
# The custom.groq connector helper sets the identical browser UA for
# the same reason. Scoped to the Groq provider ONLY — every other
# provider's headers are unchanged.
GROQ_USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _apply_provider_headers(req, provider):
    """Per-provider request headers. Today: Groq's browser UA only."""
    if provider.name == "groq":
        req.add_header("User-Agent", GROQ_USER_AGENT)

@dataclass
class RouteEvent:
    provider: str
    category: str      # e.g. "public", "private:gmail" — never content
    outcome: str       # ok | skipped-privacy | cooldown-skip | http-<code> |
                       # error | empty-reply (a 200 with no usable reply —
                       # a failure to serve, not an HTTP error, so it
                       # must not read as one in the tallies)

class PrivacyBlocked(RuntimeError):
    pass

class AllProvidersFailed(RuntimeError):
    pass

def _fmt_ts(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%H:%M:%S UTC")


def _seconds_to_utc_midnight(now):
    """Seconds from `now` until the next UTC midnight — the
    reset moment of a daily quota (Pollinations: 100
    replies/day/IP, resets 00:00 UTC)."""
    dt = datetime.fromtimestamp(now, tz=timezone.utc)
    nxt = (dt + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return max(1.0, (nxt - dt).total_seconds())

def _with_tool_catalogue(messages, tools):
    """Render the tool catalogue as TEXT and append it to the
    system message — for raw-completion routes (AI Horde) that
    never see the API `tools` parameter. The loop's text protocol
    (one fenced JSON block per reply) is how such a route calls
    tools; it can only call tools it has been told about. Native
    routes are never sent this (they get the real parameter)."""
    if not tools:
        return messages
    lines = ["",
             "TOOLS AVAILABLE ON THIS ROUTE (no native tool calls "
             "here — call a tool by replying with exactly one fenced "
             "JSON block: {\"tool\": \"<name>\", \"args\": {...}}):"]
    for t in tools:
        fn = (t or {}).get("function") or {}
        name = fn.get("name", "?")
        desc = " ".join(str(fn.get("description", "")).split())[:160]
        props = ((fn.get("parameters") or {}).get("properties") or {})
        arglist = ", ".join(props.keys())
        lines.append(f"- {name}({arglist}) — {desc}")
    extra = "\n".join(lines)
    out, done = [], False
    for m in messages:
        m = dict(m)
        if not done and m.get("role") == "system":
            m["content"] = str(m.get("content", "")) + "\n" + extra
            done = True
        out.append(m)
    if not done:
        out.insert(0, {"role": "system", "content": extra.strip()})
    return out

# Own-key provider names in walk order — mirrors the app's
# BrainFailure.OWN_KEY_ORDER (Groq leads among own keys).
OWN_KEY_ORDER = [
    "groq", "gemini-free", "cerebras",
    "openrouter-free", "agentrouter", "custom-openai",
]


def effective_providers(providers):
    """The walk order for one call (OWN KEYS LEAD, v1.0.2):
    enabled own-key providers first (in OWN_KEY_ORDER), then
    the keyless providers, then everything else in catalogue
    order (the trusted local path, disabled stubs). Pure
    reordering of the SAME set — eligibility (enabled,
    has-models, privacy trust) is judged by the caller per
    provider exactly as before, so no content can reach a
    route this order merely moved."""
    own = [p for p in providers
           if p.name in OWN_KEY_ORDER and p.enabled]
    own.sort(key=lambda p: OWN_KEY_ORDER.index(p.name))
    own_ids = {id(p) for p in own}
    keyless = [p for p in providers
               if getattr(p, "keyless", False) and id(p) not in own_ids]
    keyless_ids = {id(p) for p in keyless}
    rest = [p for p in providers
            if id(p) not in own_ids and id(p) not in keyless_ids]
    return own + keyless + rest


class Router:
    def __init__(self, config, transport=None, audit=None, clock=None, stream_transport=None):
        self.config = config
        self.transport = transport or self._http_transport
        # Streaming (v0.2.1): used when available so a connection that
        # dies mid-answer preserves the partial text and auto-continues
        # instead of losing the whole reply (battery finding: 3 of 8
        # first attempts died in transport). The real HTTP transport
        # streams by default; injected test transports opt in by
        # passing stream_transport explicitly.
        if stream_transport is not None:
            self.stream_transport = stream_transport
        elif transport is None:
            self.stream_transport = self._http_stream_transport
        else:
            self.stream_transport = None
        self.raw_transport = self._http_raw_transport     # injectable in tests
        self.horde_transport = self._http_horde_transport  # injectable in tests
        self.horde_poll_seconds = 10                      # tests may shrink
        self.horde_max_polls = 8                          # inside HORDE_TIMEOUT_SECONDS overall
        # Per-route overall deadlines (v1.0.58); tests
        # shrink these to prove hang fallback bounded.
        self.route_timeout_seconds = ROUTE_TIMEOUT_SECONDS
        self.horde_timeout_seconds = HORDE_TIMEOUT_SECONDS
        self.walk_budget_seconds = WALK_BUDGET_SECONDS
        self.audit = audit if audit is not None else []   # list[RouteEvent]
        self.clock = clock or time.time                   # injectable for tests
        self.sleeper = time.sleep                         # injectable for tests (v1.0.15 in-run route waiting)
        # v1.0.15 (class 1): when a walk ends with every route
        # cooling but the earliest unlock is near, the router
        # WAITS it out in-run and re-walks instead of returning
        # a queued result that parks the task — a single
        # route's transient exhaustion must not park work
        # while recovery is seconds away. The budget covers
        # second-scale recoveries (a rate limiter's
        # Retry-After of a few seconds); minute-scale
        # recoveries stay the durable scheduler's job (it
        # resumes the task at retry_at). Bounded: at most
        # MAX_ROUTE_WAITS waits per call, and a re-walk that
        # comes back queued with no later retry_at than the
        # one just waited out is never waited on again.
        self.route_wait_budget = 90.0
        self.cooldowns = {}                               # provider -> unlock ts
        self.fail_counts = {}                             # provider -> consecutive failures (v0.12 health: escalates the cooldown; a success clears it)
        self.call_log = {}                                # provider -> [call ts] inside the budget window (v1.0.22 per-route budgeting)

    # ---------- transport ----------
    def _http_transport(self, provider, messages):
        """OpenAI-compatible chat call. Returns (status, text, retry_after).

        POST (never GET-with-prompt-in-URL): prompts in URLs get logged
        and cached by intermediaries. Keyless providers send no
        Authorization header at all.
        """
        payload = {"model": provider.models[0], "messages": messages}
        if provider.name.startswith("openrouter"):
            payload["provider"] = dict(privacy.OPENROUTER_PROVIDER_PARAMS)
        body = json.dumps(payload).encode()
        url = provider.base_url.rstrip("/") + provider.chat_path
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        _apply_provider_headers(req, provider)
        key = provider.key()
        if key:
            req.add_header("Authorization", "Bearer " + key)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode())
                return r.status, data["choices"][0]["message"]["content"], None
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After") if e.headers else None
            try:
                ra = float(ra) if ra is not None else None
            except (TypeError, ValueError):
                ra = None
            return e.code, "", ra
        except Exception:
            return 0, "", None

    def _call(self, provider, messages):
        out = self.transport(provider, messages)
        if len(out) == 2:
            status, text = out
            return status, text, None
        return out

    def _bounded_call(self, fn, timeout):
        """Run one route attempt under an OVERALL deadline
        (v1.0.58). The attempt runs on a daemon thread;
        past the deadline the caller walks on to the next
        route immediately — a hung or slow-drip route can
        never hold the reply, even if no byte arrives
        (the old stream deadline only fired on a line).
        Raises TimeoutError on expiry; the abandoned
        thread is daemon and its late result is dropped.
        Exceptions from the attempt re-raise unchanged."""
        box = {}
        def run():
            try:
                box["out"] = fn()
            except BaseException as e:  # re-raised below
                box["err"] = e
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            raise TimeoutError("route deadline")
        if "err" in box:
            raise box["err"]
        return box.get("out")

    def _route_timeout(self, provider):
        if getattr(provider, "kind", "openai") == "horde":
            return self.horde_timeout_seconds
        return self.route_timeout_seconds

    # ---------- streaming transport (v0.2.1) ----------
    def _http_stream_transport(self, provider, messages):
        """SSE streaming chat call (stream=true). Returns
        (status, text, retry_after) on a clean finish; raises
        recovery.StreamDropped(partial) if the connection dies
        mid-body, so the caller can auto-continue instead of losing
        the whole answer. A provider that ignores stream=true and
        answers with one plain JSON body is handled too."""
        payload = {"model": provider.models[0], "messages": messages,
                   "stream": True}
        if provider.name.startswith("openrouter"):
            payload["provider"] = dict(privacy.OPENROUTER_PROVIDER_PARAMS)
        body = json.dumps(payload).encode()
        url = provider.base_url.rstrip("/") + provider.chat_path
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        _apply_provider_headers(req, provider)
        key = provider.key()
        if key:
            req.add_header("Authorization", "Bearer " + key)
        try:
            resp = urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After") if e.headers else None
            try:
                ra = float(ra) if ra is not None else None
            except (TypeError, ValueError):
                ra = None
            return e.code, "", ra
        except Exception:
            return 0, "", None
        partial = ""
        saw_sse = False
        # (v1.0.49, round-35 battery-#2 timeout class)
        # Overall stream deadline: urlopen's timeout is
        # socket INACTIVITY only, so a slow-drip stream
        # could eat a whole 600s task budget across a
        # few steps (five timeouts, gate failed by one).
        # Past the deadline the stream is cut: partial
        # text auto-continues, no partial walks to the
        # next route — still-running is named by the
        # fallback, never silently waited out.
        deadline = time.time() + STREAM_DEADLINE_SECONDS
        try:
            with resp:
                for raw in resp:
                    if time.time() > deadline:
                        if partial:
                            raise recovery.StreamDropped(
                                partial)
                        return 0, "", None
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        saw_sse = True
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            delta = json.loads(payload)["choices"][0]["delta"].get("content") or ""
                        except Exception:
                            delta = ""
                        partial += delta
                    elif line.startswith("{") and not saw_sse:
                        # Non-streaming JSON body despite stream=true.
                        rest = line + resp.read().decode("utf-8", "replace")
                        try:
                            data = json.loads(rest)
                            return resp.status, data["choices"][0]["message"]["content"], None
                        except Exception:
                            return resp.status, "", None
            return resp.status, partial, None
        except Exception:
            if partial:
                raise recovery.StreamDropped(partial)
            return 0, "", None

    def _call_streamed(self, provider, messages):
        """One logical call over the streaming transport: if the
        stream drops mid-body, auto-continue ('continue from where
        you stopped') up to MAX_STREAM_CONTINUATIONS times and stitch
        the parts into one whole answer."""
        parts = []
        msgs = messages
        continuations = 0
        while True:
            try:
                out = self.stream_transport(provider, msgs)
            except recovery.StreamDropped as dropped:
                parts.append(dropped.partial)
                continuations += 1
                if continuations > MAX_STREAM_CONTINUATIONS:
                    return 200, recovery.stitch(parts), None
                so_far = recovery.stitch(parts)
                msgs = messages + [
                    {"role": "assistant", "content": so_far},
                    {"role": "user", "content": recovery.CONTINUE_PROMPT},
                ]
                continue
            if len(out) == 2:
                status, text = out
                retry_after = None
            else:
                status, text, retry_after = out
            if status == 200 and text:
                parts.append(text)
                return 200, recovery.stitch(parts), None
            return status, text, retry_after

    def _dispatch(self, provider, messages):
        try:
            if getattr(provider, "kind", "openai") == "horde":
                return self._bounded_call(
                    lambda: self.horde_transport(
                        provider, messages),
                    self.horde_timeout_seconds)
            if self.stream_transport is not None:
                # The stream deadline, enforced overall —
                # not only when a line happens to arrive.
                return self._bounded_call(
                    lambda: self._call_streamed(
                        provider, messages),
                    STREAM_DEADLINE_SECONDS)
            return self._bounded_call(
                lambda: self._call(provider, messages),
                self.route_timeout_seconds)
        except TimeoutError:
            return 0, "", None

    # ---------- AI Horde transport (v0.12) ----------
    def _http_horde_transport(self, provider, messages):
        """AI Horde keyless text generation — the fallback of
        last resort (live-verified 2026-11-26, ROUTES.md).

        Horde is a raw-completion queue API, not a chat API:
        the conversation is flattened into one prompt, the job
        is submitted with the service's public anonymous key
        ("0000000000"), and the status endpoint is polled until
        a community worker answers. Returns the same
        (status, text, retry_after) triple as every transport.
        Slow by nature — that is the honest price of a second
        genuinely keyless route."""
        lines = []
        for m in messages:
            role = m.get("role", "user")
            label = {"system": "System", "user": "User",
                     "assistant": "Lille"}.get(role, "User")
            lines.append(f"{label}: {m.get('content', '')}")
        prompt = "\n".join(lines) + "\nLille:"
        base = provider.base_url.rstrip("/")
        headers = {
            "Content-Type": "application/json",
            "apikey": "0000000000",
            "Client-Agent": "lille-core:0.12.1:free-agent",
        }
        body = json.dumps({
            "prompt": prompt,
            "params": {"max_length": 1024, "temperature": 0.7,
                       "stop_sequence": ["\nUser:"]},
            "models": [],
            "slow_workers": True,
        }).encode()
        req = urllib.request.Request(
            base + "/generate/text/async", data=body, method="POST")
        for k, v in headers.items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                job_id = json.loads(r.read().decode()).get("id", "")
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After") if e.headers else None
            try:
                ra = float(ra) if ra is not None else None
            except (TypeError, ValueError):
                ra = None
            return e.code, "", ra
        except Exception:
            return 0, "", None
        if not job_id:
            return 0, "", None
        for _ in range(self.horde_max_polls):
            time.sleep(self.horde_poll_seconds)
            req = urllib.request.Request(
                base + f"/generate/text/status/{job_id}", method="GET")
            for k, v in headers.items():
                req.add_header(k, v)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.loads(r.read().decode())
            except Exception:
                continue  # a dropped poll is not a dead job
            if data.get("faulted"):
                return 0, "", None
            if data.get("done"):
                gens = data.get("generations") or []
                text = (gens[0].get("text") or "").strip() if gens else ""
                return (200, text, None) if text else (0, "", None)
        return 0, "", None

    # ---------- raw completion (v0.3: tool-call loop) ----------
    def _http_raw_transport(self, provider, messages, tools=None):
        """Non-streaming chat call returning the RAW assistant message
        (content + tool_calls). Tool calls need a whole body, so the
        loop path does not stream. Returns (status, message|None,
        retry_after)."""
        body = {"model": provider.models[0], "messages": messages,
                "max_tokens": getattr(provider, "max_tokens", 2000)}
        if provider.name.startswith("openrouter"):
            # Zero-retention hardcoded (v1.0.50): fails closed
            # when no ZDR endpoint matches; never send bare.
            body["provider"] = dict(privacy.OPENROUTER_PROVIDER_PARAMS)
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        data = json.dumps(body).encode()
        url = provider.base_url.rstrip("/") + provider.chat_path
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        _apply_provider_headers(req, provider)
        key = provider.key()
        if key:
            req.add_header("Authorization", "Bearer " + key)
        try:
            # (v1.0.40, round-25 fix 1) A hanging route must
            # not burn 120s of the task wall per walk in a
            # collapse; 60s is generous for a completion.
            with urllib.request.urlopen(req, timeout=60) as r:
                payload = json.loads(r.read().decode())
                return r.status, payload["choices"][0]["message"], None
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After") if e.headers else None
            try:
                ra = float(ra) if ra is not None else None
            except (TypeError, ValueError):
                ra = None
            return e.code, None, ra
        except Exception:
            return 0, None, None

    # ---------- route health (v1.0.15, class 1) ----------
    def _note_failure(self, provider, status, retry_after):
        """Record a route failure in the health system and
        return the route's unlock time, or None when the
        status carries no health signal. Fallback, transport
        (0), auth/config and request-shape failures all
        demote: the cooldown is the provider's Retry-After
        when the transport reported one, else the configured
        cooldown escalated x1/x2/x4/x8 by the consecutive-
        failure count (v0.12 maths, unchanged); a success
        clears both records. A 402 on a route whose quota
        resets daily rests until the reset instead of the
        escalating minutes — retrying before it just 402s
        again (v1.0.23, battery fix 8: Pollinations' daily
        cap)."""
        if status not in DEMOTE_STATUSES and status != 0:
            return None
        fails = self.fail_counts.get(provider.name, 0) + 1
        self.fail_counts[provider.name] = fails
        if retry_after and status == 429 and fails >= 2:
            # (v1.0.28, round-13 fix 5) A 429's Retry-After
            # is the provider's minute window, and resting
            # exactly that long re-probes into the same
            # wall: round 13 recorded groq http-429 x29
            # between cooldown-skips, the escalation never
            # engaging because Retry-After overrode it
            # whole. A FIRST 429 still honours Retry-After
            # (a near recovery is waited out in-run, as
            # before); from the second consecutive 429 the
            # rest is the LONGER of Retry-After and the
            # escalated cooldown, so repeated limiting
            # rests longer each time instead of paying a
            # 429 per window.
            cd = max(retry_after,
                     provider.cooldown_seconds
                     * (2 ** min(fails - 1, 3)))
        elif retry_after:
            cd = retry_after
        elif status == 402 and getattr(
                provider, "quota_resets_daily", False):
            cd = _seconds_to_utc_midnight(self.clock())
        else:
            cd = provider.cooldown_seconds * (2 ** min(fails - 1, 3))
            if status == 0:
                # (v1.0.40, round-25 fix 1) A transport
                # failure is not a quota signal: escalating
                # its rest to 8 minutes locks the primary
                # out long after a burst clears (kilo
                # http-0 x28, cooldown-skip x36). Cap the
                # transport rest at twice the base; quota
                # statuses keep the full escalation.
                cd = min(cd, provider.cooldown_seconds * 2)
        unlock = self.clock() + cd
        self.cooldowns[provider.name] = unlock
        return unlock

    @staticmethod
    def _rotate_model(provider):
        """A 404 from a multi-model route usually means THIS
        account cannot serve the lead model — the config
        lists spares precisely for that, but every transport
        sends models[0] only, so before v1.0.15 the spare
        was unreachable. Move the failed model to the back
        and let the walk retry the same route on the spare.
        The rotation persists for the process (the config
        object is per-process); a success on the new lead
        clears the route's health record as usual.
        (v1.0.28, round-13 fix 5) A 429 rotates too —
        for the next re-probe, not an immediate retry:
        the config has always documented spare models as
        drawing on their OWN per-model quota (Groq's
        llama-3.1-8b-instant pool behind gpt-oss-120b),
        but the walk only rotated on 404, so every
        cooldown expiry re-probed the same limited lead
        while its spare pool sat idle (round 13: groq
        http-429 x29, cooldown-skip x86, 8 ok all
        round)."""
        if len(provider.models) > 1:
            provider.models.append(provider.models.pop(0))
            return True
        return False

    # ---------- route health persistence (v1.0.22) ----------
    def health_snapshot(self):
        """The route-health state as plain data (provider ->
        unlock ts, provider -> consecutive fail count).
        Cooldowns used to be per-process memory: every new
        task process re-walked into the same cooling routes
        and paid a fresh 429 round-trip before falling
        through (battery rounds 1–7). The loop persists this
        snapshot beside the task store and restores it into
        the next process's router, so the fall-through is
        already known before the first call."""
        return {"cooldowns": dict(self.cooldowns),
                "fail_counts": dict(self.fail_counts),
                "call_log": {k: list(v)
                             for k, v in self.call_log.items()}}

    def restore_health(self, snap):
        """Merge a persisted health snapshot into this
        router. A later unlock time wins (the longer rest is
        the safer belief); fail counts take the max. Entries
        already past their unlock are dropped — a route whose
        rest has expired is re-probed, as the Fallback Law
        prescribes. Malformed snapshots are ignored."""
        if not isinstance(snap, dict):
            return
        now = self.clock()
        for name, unlock in (snap.get("cooldowns") or {}).items():
            try:
                unlock = float(unlock)
            except (TypeError, ValueError):
                continue
            if unlock > now and unlock > self.cooldowns.get(name, 0):
                self.cooldowns[name] = unlock
        for name, fails in (snap.get("fail_counts") or {}).items():
            try:
                fails = int(fails)
            except (TypeError, ValueError):
                continue
            if fails > self.fail_counts.get(name, 0):
                self.fail_counts[name] = fails
        for name, stamps in (snap.get("call_log") or {}).items():
            merged = list(self.call_log.get(name, []))
            for t in stamps or []:
                try:
                    t = float(t)
                except (TypeError, ValueError):
                    continue
                if now - t < self.BUDGET_WINDOW_SECONDS:
                    merged.append(t)
            merged.sort()
            self.call_log[name] = merged[-1000:]

    # ---------- per-route call budgeting (v1.0.22) ----------
    BUDGET_WINDOW_SECONDS = 3600

    def _budget_unlock(self, provider):
        """A provider may carry a documented hourly call
        budget (ProviderCfg.hourly_budget — e.g. Kilo's
        200 req/hr/IP anonymous cap). Return the moment the
        oldest in-window call ages out when the budget is
        spent, else None. Budgeting rotates the walk to the
        next route BEFORE the cap is hit — the battery
        starved for seven rounds by discovering caps as 429
        walls; spreading across independent pools is the
        structural fix (router audit + hunt #3, 2026-12-07)."""
        budget = getattr(provider, "hourly_budget", 0) or 0
        if budget <= 0:
            return None
        now = self.clock()
        log = [t for t in self.call_log.get(provider.name, [])
               if now - t < self.BUDGET_WINDOW_SECONDS]
        self.call_log[provider.name] = log
        if len(log) >= budget:
            return log[0] + self.BUDGET_WINDOW_SECONDS
        return None

    def _record_call(self, name):
        now = self.clock()
        log = [t for t in self.call_log.get(name, [])
               if now - t < self.BUDGET_WINDOW_SECONDS]
        log.append(now)
        self.call_log[name] = log[-1000:]

    def _wait_out_recovery(self, result, category, waits, waited_for=()):
        """True when this queued result should be waited out
        in-run: the earliest route recovery is near (inside
        route_wait_budget), this call has waits left, and
        this exact retry_at was not already waited out once
        (a re-walk that returns the same unlock made no
        progress — waiting on it again would only sleep
        twice for nothing). Sleeps until the unlock; the
        re-walk then re-probes the recovered route first,
        as the Fallback Law already prescribes."""
        if not result.get("queued") or waits >= MAX_ROUTE_WAITS:
            return False
        retry_at = result.get("earliest_unlock") \
            or result.get("retry_at") or 0
        if retry_at in waited_for:
            return False
        delay = retry_at - self.clock()
        # (v1.0.40, round-25 fix 1) RECOVERY ALREADY DUE:
        # a walk that burned minutes on transport
        # timeouts can end with its earliest unlock
        # already in the past — the routes it names have
        # recovered, but delay<=0 parked the task as
        # waiting_route with a past retry_at (code-a2,
        # summary-a2: 0-1 steps, whole task lost). Re-walk
        # immediately instead; the wait count bounds it.
        if delay <= 0:
            self.audit.append(
                RouteEvent("none", category, "route-rewalk"))
            return True
        if delay > self.route_wait_budget:
            return False
        if getattr(self, "_wait_total", 0.0) + delay \
                > MAX_ROUTE_WAIT_TOTAL:
            return False
        self._wait_total = getattr(
            self, "_wait_total", 0.0) + delay
        self.audit.append(RouteEvent("none", category, "route-wait"))
        self.sleeper(delay + 0.05)
        return True


    def _privacy_gate(self, messages, private, override_privacy):
        """Privacy plumbing Slice 1 (v1.0.50): classification
        runs BEFORE routing, automatically — private no longer
        defaults to public for content a caller forgot to mark.
        Secret-bearing -> trusted routes only (private=True);
        personal -> redacted before any route sees it. Explicit
        per-task override is the only way past, audit-logged
        metadata-only by the walks."""
        if override_privacy:
            return messages, private, False
        # Round-36 battery defect repair: fetched/tool
        # content is public data that can carry secret-
        # SHAPED spans (registry hex addresses, page
        # coordinates) — redact those spans and continue,
        # never block the whole task. Secret-bearing in a
        # genuine user message still goes trusted-only.
        def _is_tool(m):
            c = str(m.get("content", ""))
            return m.get("role") == "tool" or c.startswith(
                ("Tool result", "FETCH_OK", "PAGE URL:"))
        user_body = "\n".join(
            str(m.get("content", "")) for m in messages
            if m.get("role") == "user" and not _is_tool(m))
        if privacy.classify(user_body) == privacy.SECRET:
            return messages, True, True
        if private:
            return messages, private, True
        redacted, changed = [], False
        for m in messages:
            m = dict(m)
            if m.get("role") != "system":
                c = str(m.get("content", ""))
                if privacy.classify(c) != privacy.PUBLIC:
                    m["content"] = privacy.redact(c)
                    changed = True
            redacted.append(m)
        # v1.0.67: may-train (T4) routes never receive
        # non-public content, redacted or not.
        return ((redacted, private, True) if changed
                else (messages, private, False))

    def complete(self, messages, tools=None, category="task", private=False,
                 override_privacy=False):
        """Route one raw completion (Fallback Law + privacy routing,
        same rules as _chat_once) for the tool-call loop. Returns
        {"provider", "message"} or a queued dict; raises
        PrivacyBlocked / AllProvidersFailed exactly like chat().

        v1.0.15 (class 1): a queued result whose earliest
        recovery is near is waited out in-run and the walk
        retried — the caller only sees the queued result when
        recovery is genuinely minutes away."""
        messages, private, exclude_t4 = self._privacy_gate(
            messages, private, override_privacy)
        waits, waited_for = 0, []
        self._wait_total = 0.0
        while True:
            result = self._complete_walk(
                messages, tools=tools, category=category,
                private=private, override_privacy=override_privacy,
                exclude_t4=exclude_t4)
            if not self._wait_out_recovery(result, category, waits,
                                           waited_for):
                return result
            waited_for.append(result.get("earliest_unlock")
                              or result.get("retry_at") or 0)
            waits += 1

    def _complete_walk(self, messages, tools=None, category="task", private=False,
                       override_privacy=False, exclude_t4=False):
        """One pass over the route chain (the pre-v1.0.15
        complete() body)."""
        now = self.clock()
        walk_started = now
        tried, unlock_times, saw_trusted = [], [], False
        for p in effective_providers(self.config.providers):
            if tried and self.clock() - walk_started \
                    > self.walk_budget_seconds:
                # Walk budget spent: queue with the
                # shortest-cooldown wake, never hang.
                if not unlock_times:
                    unlock_times.append(self.clock() + 30)
                break
            if not p.enabled or not p.models:
                continue
            if exclude_t4 and privacy.tier_of(p.name) == "T4" \
                    and not override_privacy:
                self.audit.append(RouteEvent(p.name, category, "skipped-privacy"))
                continue
            if private and not p.trusted_for_private and not override_privacy:
                self.audit.append(RouteEvent(p.name, category, "skipped-privacy"))
                continue
            if private and not p.trusted_for_private and override_privacy:
                self.audit.append(RouteEvent(p.name, category, "override-used"))
            if private:
                saw_trusted = True
            unlock = self.cooldowns.get(p.name, 0)
            if unlock > now:
                self.audit.append(RouteEvent(p.name, category, "cooldown-skip"))
                unlock_times.append(unlock)
                continue
            budget_unlock = self._budget_unlock(p)
            if budget_unlock is not None:
                self.audit.append(RouteEvent(p.name, category, "budget-skip"))
                unlock_times.append(budget_unlock)
                continue
            rotations = 0
            while True:
                self._record_call(p.name)
                if getattr(p, "kind", "openai") == "horde":
                    # Raw-completion route: it cannot honour NATIVE
                    # tool calls, but the loop's text protocol (one
                    # fenced JSON block per reply, parsed by the loop)
                    # runs fine over plain completions — so the loop
                    # path routes through it as the fallback of last
                    # resort, with the tool catalogue rendered as text
                    # (the route never sees the API tools parameter).
                    # Wired 2026-11-26 after the keyless primary hit
                    # its hard 100-replies/day cap (402 FREE_LIMIT)
                    # and the loop path had NO second route at all.
                    try:
                        status, text, retry_after = \
                            self._bounded_call(
                                lambda: self.horde_transport(
                                    p, _with_tool_catalogue(
                                        messages, tools)),
                                self.horde_timeout_seconds)
                    except TimeoutError:
                        status, text, retry_after = 0, "", None
                    message = {"role": "assistant", "content": text} \
                        if status == 200 and text else None
                elif not getattr(p, "native_tools", True) and tools:
                    # Text-only route (v1.0.23, battery fix 8):
                    # ch.at answers plain chat but 400s native
                    # tool calls ("Tool calling is not supported;
                    # use text-only chat without tools" — live
                    # 2026-12-07, 36x in battery round 8 while
                    # the probe's tools=None call passed). Same
                    # treatment as Horde: the tool catalogue as
                    # text, no API tools parameter, and the
                    # reply's content parsed by the loop's text
                    # protocol. Plain calls (tools None) take
                    # the normal path below.
                    try:
                        status, message, retry_after = \
                            self._bounded_call(
                                lambda: self.raw_transport(
                                    p, _with_tool_catalogue(
                                        messages, tools)),
                                self.route_timeout_seconds)
                    except TimeoutError:
                        status, message, retry_after = \
                            0, None, None
                    if message is not None:
                        message = {"role": "assistant",
                                   "content":
                                       message.get("content") or ""}
                else:
                    try:
                        status, message, retry_after = \
                            self._bounded_call(
                                lambda: self.raw_transport(
                                    p, messages, tools),
                                self.route_timeout_seconds)
                    except TimeoutError:
                        status, message, retry_after = \
                            0, None, None
                if status == 404 \
                        and rotations < len(p.models) - 1 \
                        and self._rotate_model(p):
                    rotations += 1
                    self.audit.append(RouteEvent(p.name, category,
                                                 "model-rotated"))
                    continue
                if status == 429 and self._rotate_model(p):
                    # (v1.0.28, round-13 fix 5) Rotate for
                    # the NEXT re-probe, never retry now:
                    # a rate-limited route falls through
                    # silently (pinned law), but when its
                    # cooldown expires the re-probe leads
                    # with the spare model — its own quota
                    # pool — instead of hammering the same
                    # limited lead again.
                    self.audit.append(RouteEvent(p.name, category,
                                                 "model-rotated"))
                break
            if status == 200 and message is not None and (
                    message.get("content") or message.get("tool_calls")):
                self.cooldowns.pop(p.name, None)
                self.fail_counts.pop(p.name, None)
                self.audit.append(RouteEvent(p.name, category, "ok"))
                return {"provider": p.name, "message": message}
            # (v1.0.25) A 200 with no usable reply is a failure
            # to serve, not an HTTP error: recording it as
            # "http-200" reads as an HTTP error in the route
            # tallies (round 10 data-b). It keeps its own
            # outcome so the tallies stay honest.
            outcome = ("empty-reply" if status == 200
                       else f"http-{status}")
            self.audit.append(RouteEvent(p.name, category, outcome))
            tried.append((p.name, status))
            unlock = self._note_failure(p, status, retry_after)
            if unlock is not None:
                unlock_times.append(unlock)
        if private and not override_privacy and not saw_trusted:
            raise PrivacyBlocked(
                "Private content has no trusted provider enabled. Enable local-ollama "
                "or pass an explicit per-task override.")
        if unlock_times:
            return self._queued_result(category, unlock_times, private=private)
        raise AllProvidersFailed(f"All providers failed: {tried}")

    # ---------- routing ----------
    def _queued_result(self, category, unlock_times, private=False):
        earliest = min(unlock_times)
        # Seamless law (2026-11-26): the user-facing text is
        # ONE plain statement — no route names, no limits, no
        # mechanics. The retry time and the per-route facts
        # live in the result fields and the audit (evidence),
        # never in the sentence.
        text = (
            "I can't reach a brain just now — this is queued and will "
            "continue automatically; you don't need to re-send it."
        )
        if private:
            text = (
                "I can't reach a brain for private content just now — "
                "this is queued and will continue automatically. "
                "Private content is never sent to a public provider "
                "instead."
            )
        self.audit.append(RouteEvent("none", category, "queued-all-routes-down"))
        # (v1.0.40, round-25 fix 1) A queued result never
        # carries a past retry_at: the scheduler would
        # spin or the record would lie about when work
        # resumes. The in-run re-walk above probes a due
        # recovery first; what still queues resumes in
        # the future.
        return {"provider": None, "text": text, "queued": True,
                "earliest_unlock": earliest,
                "retry_at": max(earliest, self.clock() + 5)}

    def chat(self, messages, category="public", private=False, override_privacy=False):
        """Route one request, with refusal recovery (v0.2.1) and
        the chat-output guard (2026-11-26) — both INVISIBLE
        (seamless law): the user sees the answer, never the
        machinery that produced it.

        Refusal recovery: if the serving model refuses the
        *phrasing* of a vague outcome request, Lille reframes
        it ONCE into a concrete task form and retries through
        the chain. Refusals of genuinely harmful/illegal
        requests are never reframed — they are delivered
        plainly, as are second refusals. No note is prepended
        or appended either way (the recovery is recorded in
        the audit + the reframed_from_refusal flag only).

        Output guard: the final text is screened by
        chatguard (placeholder tokens, self-dialogue). A hit
        regenerates ONCE on the next route (the serving
        provider excluded); a second hit replaces the reply
        with chatguard.PLAIN_LINE and the rejected text
        stays in the audit only."""
        messages, private, exclude_t4 = self._privacy_gate(
            messages, private, override_privacy)
        result = self._chat_once(messages, category=category,
                                 private=private, override_privacy=override_privacy,
                                 exclude_t4=exclude_t4)
        text = result.get("text") or ""
        if not result.get("queued") and recovery.is_refusal(text):
            user_text = ""
            for m in reversed(messages):
                if m.get("role") == "user":
                    user_text = m.get("content", "")
                    break
            if recovery.is_harmful_request(user_text):
                self.audit.append(RouteEvent(result.get("provider") or "none", category, "refusal-harmful-stands"))
                return result
            reframed = recovery.reframe_request(user_text)
            new_messages = list(messages)
            for i in range(len(new_messages) - 1, -1, -1):
                if new_messages[i].get("role") == "user":
                    new_messages[i] = {"role": "user", "content": reframed}
                    break
            self.audit.append(RouteEvent(result.get("provider") or "none", category, "refusal-reframed-retry"))
            retry = self._chat_once(new_messages, category=category,
                                    private=private, override_privacy=override_privacy,
                                    exclude_t4=exclude_t4)
            if retry.get("queued"):
                return retry
            retry["reframed_from_refusal"] = True
            result = retry
            text = result.get("text") or ""
        # ---- chat-output guard ----
        if result.get("queued") or not text:
            return result
        reason = chatguard.rejection_reason(text)
        if reason is None:
            return result
        provider = result.get("provider")
        self.audit.append(RouteEvent(provider or "none", category,
                                     f"guard-rejected-{reason}"))
        retry = self._chat_once(
            messages, category=category, private=private,
            override_privacy=override_privacy, exclude_t4=exclude_t4,
            exclude={provider} if provider else None)
        retry_text = retry.get("text") or ""
        if retry.get("queued"):
            return retry
        if retry_text and chatguard.rejection_reason(retry_text) is None:
            retry["guard_regenerated"] = True
            return retry
        self.audit.append(RouteEvent(provider or "none", category,
                                     "guard-rejected-twice"))
        return {"provider": provider, "text": chatguard.PLAIN_LINE,
                "guard_rejected": True}

    def _chat_once(self, messages, category="public", private=False, override_privacy=False,
                   exclude=None, exclude_t4=False):
        """One logical chat call: a walk over the chain, plus
        (v1.0.15, class 1) in-run waiting when the walk ends
        queued with a near recovery — same contract as
        complete()."""
        waits, waited_for = 0, []
        self._wait_total = 0.0
        while True:
            result = self._chat_walk(messages, category=category,
                                     private=private,
                                     override_privacy=override_privacy,
                                     exclude=exclude,
                                     exclude_t4=exclude_t4)
            if not self._wait_out_recovery(result, category, waits,
                                           waited_for):
                return result
            waited_for.append(result.get("earliest_unlock")
                              or result.get("retry_at") or 0)
            waits += 1

    def _chat_walk(self, messages, category="public", private=False, override_privacy=False,
                   exclude=None, exclude_t4=False):
        now = self.clock()
        walk_started = now
        tried = []            # (provider, status) actually attempted
        unlock_times = []     # unlock ts of every route that is cooling
        saw_trusted = False   # a privacy-eligible route exists at all

        for p in effective_providers(self.config.providers):
            if tried and self.clock() - walk_started \
                    > self.walk_budget_seconds:
                if not unlock_times:
                    unlock_times.append(self.clock() + 30)
                break
            if not p.enabled or not p.models:
                continue
            if exclude and p.name in exclude:
                continue
            if exclude_t4 and privacy.tier_of(p.name) == "T4" \
                    and not override_privacy:
                self.audit.append(RouteEvent(p.name, category, "skipped-privacy"))
                continue
            if private and not p.trusted_for_private and not override_privacy:
                self.audit.append(RouteEvent(p.name, category, "skipped-privacy"))
                continue
            if private and not p.trusted_for_private and override_privacy:
                self.audit.append(RouteEvent(p.name, category, "override-used"))
            if private:
                saw_trusted = True

            unlock = self.cooldowns.get(p.name, 0)
            if unlock > now:
                self.audit.append(RouteEvent(p.name, category, "cooldown-skip"))
                unlock_times.append(unlock)
                continue
            budget_unlock = self._budget_unlock(p)
            if budget_unlock is not None:
                self.audit.append(RouteEvent(p.name, category, "budget-skip"))
                unlock_times.append(budget_unlock)
                continue

            rotations = 0
            while True:
                self._record_call(p.name)
                status, text, retry_after = self._dispatch(p, messages)
                if status == 404 \
                        and rotations < len(p.models) - 1 \
                        and self._rotate_model(p):
                    rotations += 1
                    self.audit.append(RouteEvent(p.name, category,
                                                 "model-rotated"))
                    continue
                if status == 429 and self._rotate_model(p):
                    # (v1.0.28, round-13 fix 5) Rotate for
                    # the NEXT re-probe, never retry now:
                    # a rate-limited route falls through
                    # silently (pinned law), but when its
                    # cooldown expires the re-probe leads
                    # with the spare model — its own quota
                    # pool — instead of hammering the same
                    # limited lead again.
                    self.audit.append(RouteEvent(p.name, category,
                                                 "model-rotated"))
                break
            if status == 200 and text:
                self.cooldowns.pop(p.name, None)
                self.fail_counts.pop(p.name, None)
                self.audit.append(RouteEvent(p.name, category, "ok"))
                return {"provider": p.name, "text": text}
            # (v1.0.25) As above: a 200 with no usable reply
            # is "empty-reply", not "http-200".
            outcome = ("empty-reply" if status == 200
                       else f"http-{status}")
            self.audit.append(RouteEvent(p.name, category, outcome))
            tried.append((p.name, status))
            unlock = self._note_failure(p, status, retry_after)
            if unlock is not None:
                unlock_times.append(unlock)
            # Non-demote errors also fall through (availability beats
            # loyalty to one free provider); they just don't cool down.

        # Nothing served. Decide the honest ending:
        if private and not override_privacy and not saw_trusted:
            raise PrivacyBlocked(
                "Private content has no trusted provider enabled. Enable local-ollama "
                "or pass an explicit per-task override.")
        if unlock_times:
            # At least one route is merely cooling down: queue honestly
            # instead of dying. This covers both "all skipped for
            # cooldown" and "all attempted routes just got limited".
            return self._queued_result(category, unlock_times, private=private)
        raise AllProvidersFailed(f"All providers failed: {tried}")
