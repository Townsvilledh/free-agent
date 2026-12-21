"""Config from environment only. No secrets in code, files, or git.

Real keys belong in the vault (see vault.py) or in a local .env that is
gitignored — .env.example lists names only, never values.
"""
import os
from dataclasses import dataclass, field

@dataclass
class ProviderCfg:
    name: str
    base_url: str
    api_key_env: str
    models: list
    trusted_for_private: bool = False   # may this provider receive private content?
    enabled: bool = True
    # Path appended to base_url for the chat call. OpenAI-compatible
    # gateways use "/chat/completions"; Pollinations' keyless endpoint
    # takes the POST at the base URL itself ("" = POST to base_url).
    chat_path: str = "/chat/completions"
    keyless: bool = False               # True = works with NO key at all
    # Fallback law: when this route answers 402/429/503, the router
    # cools it down for this many seconds (or the provider's
    # Retry-After, when the transport reports one) and moves on.
    # The route is automatically re-probed after the cooldown.
    cooldown_seconds: int = 60
    # Transport kind (v0.12): "openai" = OpenAI-compatible chat
    # completions (the default for every route above). "horde" =
    # AI Horde's raw-completion queue API — no chat format and NO
    # tool calls, so the router skips it on the complete() path.
    kind: str = "openai"
    # Output cap for the raw (tool-call) transport (v1.0.22):
    # the request body carries this as max_tokens so a
    # reasoning model cannot burn unbounded output tokens
    # against the same daily pool its input draws from.
    # Reasoning-heavy routes override with a generous cap —
    # a small one truncates them mid-thought.
    max_tokens: int = 2000
    # Documented hourly call budget (v1.0.22): when > 0 the
    # router counts this route's calls in a rolling hour and
    # rotates to the next route BEFORE the cap is hit, instead
    # of discovering it as a 429 wall (Kilo's anonymous lane
    # documents 200 req/hr/IP). 0 = unbudgeted.
    hourly_budget: int = 0
    # (v1.0.23, battery fix 8) False when the route cannot
    # honour NATIVE tool calls at all: the router serves it
    # through the loop's text protocol instead (tool
    # catalogue rendered as text, no API tools parameter).
    # ch.at 400s native tool calls with unsupported_tools.
    native_tools: bool = True
    # (v1.0.23, battery fix 8) True when a 402 from this
    # route means a DAILY quota that resets at 00:00 UTC:
    # the route rests until the reset instead of the
    # escalating minutes (Pollinations: 100 replies/day/IP).
    # A Retry-After, when the transport reports one, still
    # wins over the reset.
    quota_resets_daily: bool = False

    def key(self):
        if self.keyless or not self.api_key_env:
            return ""
        return os.environ.get(self.api_key_env, "")

@dataclass
class Config:
    privacy_mode: str = "strict"        # strict | override-per-task (explicit flag only)
    gmail_send_enabled: bool = False    # send/modify scopes OFF by default
    calendar_write_enabled: bool = False  # calendar create OFF by default
    prompt_logging: bool = False        # OFF by default — no telemetry, no analytics
    require_approval_for: tuple = ("send_email", "post", "delete", "money",
                                   "create_calendar_event")
    providers: list = field(default_factory=list)

    @classmethod
    def from_env(cls):
        c = cls(
            privacy_mode=os.environ.get("FREEAGENT_PRIVACY_MODE", "strict"),
            gmail_send_enabled=os.environ.get("FREEAGENT_GMAIL_SEND", "0") == "1",
            calendar_write_enabled=os.environ.get("FREEAGENT_CALENDAR_WRITE", "0") == "1",
        )
        c.providers = [
            # This list is the CATALOGUE, not the walk order: the
            # router computes the effective order per call
            # (router.effective_providers — OWN KEYS LEAD since
            # v1.0.2: enabled own-key providers first, the keyless
            # pair as fallback, the rest after).
            # KEYLESS CHAIN (catalogue order IS the keyless
            # walk order — router.effective_providers keeps
            # catalogue order inside the keyless group).
            # PRIMARY KEYLESS (v1.0.22, keyless hunt #3 —
            # 2026-12-07): the Kilo Gateway's anonymous free
            # lane. NO Authorization header on any call
            # (live-proven keyless: 4/4 completions + a
            # well-formed tool_calls probe on the 550B model).
            # The :free lineup rotates; the models below are
            # the hunt's recommended inside-route order. The
            # documented anonymous cap is 200 requests/hour
            # per IP — wired as hourly_budget so the router
            # rotates BEFORE the cap, not on it. The free
            # models are served by NVIDIA, whose free
            # endpoints log prompts: public-relay privacy
            # class, NOT trusted for private content.
            ProviderCfg("keyless-kilo", "https://api.kilo.ai", "",
                        ["nvidia/nemotron-3-ultra-550b-a55b:free",
                         "kilo-auto/free",
                         "nvidia/nemotron-3.5-lightning:free"],
                        trusted_for_private=False,
                        chat_path="/api/gateway/chat/completions",
                        keyless=True, cooldown_seconds=60,
                        max_tokens=4096, hourly_budget=200),
            # KEYLESS (v1.0.22, keyless hunts #2 + #3):
            # BlockRun's public free gateway, directly behind
            # Kilo. OpenAI-compatible, NO auth header on any
            # call (live-proven keyless in both hunts; tool
            # calls proven in hunt #3). The free lineup
            # rotates — /models is the source of truth and
            # the response's `model` field says what actually
            # served (the gateway silently substitutes); the
            # models below are the free-billing lineup as
            # last verified. Its capacity is a SHARED pool
            # that drains (429 FREE_MODEL_FAILED spells) — an
            # opportunistic fallback, never load-bearing: it
            # demotes on 429/5xx like any other route. Its
            # models are reasoning models, hence the generous
            # output cap. Public endpoint => NOT trusted for
            # private content.
            ProviderCfg("keyless-blockrun", "https://blockrun.ai/api/v1", "",
                        ["nvidia/nemotron-3-super-120b",
                         "nvidia/nemotron-3-ultra-550b",
                         "nvidia/nemotron-3.5-lightning",
                         "poolside/laguna-xs-2.1"],
                        trusted_for_private=False, keyless=True,
                        cooldown_seconds=60, max_tokens=4096),
            # KEYLESS (v1.0.22, hunt #3): ch.at's public demo
            # endpoint. NO auth (live-proven: 3/3 probes). It
            # self-reports its model as gpt-4o — that identity
            # is UNVERIFIED and unverifiable from outside, so
            # this is an untrusted-model route: fine for
            # general tasks, never for privacy-classed content
            # (it is a public relay; trusted_for_private=False
            # like every keyless route). Demo-grade: assume
            # it can vanish or tighten without notice; a
            # failure demotes it like any other route.
            # (v1.0.23, battery fix 8) TEXT-ONLY: the endpoint
            # answers plain chat but rejects native tool calls
            # with HTTP 400 unsupported_tools (live-proven
            # 2026-12-07; it 400'd all 36 tool-call walks of
            # battery round 8 while the probe's tools=None call
            # passed) — native_tools=False serves it through
            # the loop's text protocol, like AI Horde.
            ProviderCfg("keyless-chat", "https://ch.at", "",
                        ["gpt-4o"], trusted_for_private=False,
                        chat_path="/v1/chat/completions",
                        keyless=True, cooldown_seconds=60,
                        native_tools=False),
            # KEYLESS (v1.0.22, hunt #3): free.ai's self-hosted
            # free lane. NO auth (live-proven: 2/2 probes).
            # The "qwen7b" alias is what the lane answers to;
            # the served model (response field) is
            # Qwen3-30B-A3B-Instruct — a weak-to-mid fallback,
            # late in the chain on competence, above AI Horde
            # on latency. Capacity unproven (a small vLLM
            # box); failures demote it like any other route.
            ProviderCfg("keyless-freeai", "https://api.free.ai", "",
                        ["qwen7b"], trusted_for_private=False,
                        chat_path="/v1/chat/completions",
                        keyless=True, cooldown_seconds=60),
            # KEYLESS FLOOR (v0.2, NO-KEYS DOCTRINE): Pollinations keyless
            # public endpoint. No key, no signup, nothing to collect from
            # anybody. POST https://text.pollinations.ai/openai
            # (OpenAI-compatible). Anonymous limits are real (~1 concurrent
            # request, ~45s between requests per IP, 402 + Retry-After
            # beyond that) — the router falls through on 402/429.
            # (v1.0.23, battery fix 8) The 402 is a DAILY cap
            # (100 replies/day/IP, resets 00:00 UTC — the
            # shared egress IP is usually already over it, so
            # the route 402s all round): quota_resets_daily
            # rests it until the reset instead of re-trying
            # every few minutes.
            # It is a PUBLIC endpoint => NOT trusted for private content.
            ProviderCfg("keyless-pollinations", "https://text.pollinations.ai/openai", "",
                        ["openai"], trusted_for_private=False, chat_path="", keyless=True,
                        cooldown_seconds=45, quota_resets_daily=True),
            # FALLBACK OF LAST RESORT (v0.12, live-verified keyless
            # 2026-11-26 — ROUTES.md): AI Horde, the community
            # compute pool. The anonymous key "0000000000" is the
            # service's own public no-account key. Queue-based and
            # SLOW (tens of seconds to minutes), raw-completion API
            # only — no chat format, no tool calls, community
            # models of varying quality. It exists so a busy
            # Pollinations never dead-ends a chat. Public endpoint
            # => NOT trusted for private content.
            ProviderCfg("ai-horde", "https://stablehorde.net/api/v2", "",
                        ["any"], trusted_for_private=False, keyless=True,
                        cooldown_seconds=300, kind="horde"),
            # OPTIONAL personal keys (user's own, vault-only, never shipped
            # in the app and never collected by us). Enabled only when the
            # user has actually supplied their own key. v0.12.1: the own-key
            # walk order is Groq -> Gemini -> Cerebras -> OpenRouter ->
            # AgentRouter -> custom, the same order the app walks
            # (OwnKeyRoutes). v1.0.2 (OWN KEYS LEAD): enabled own-key
            # providers walk BEFORE the keyless pair — the router's
            # effective_providers performs the reorder; this catalogue
            # order is unchanged. Keys come from the environment ONLY;
            # absent = the route is simply not in the chain.
            # Groq free tier. External provider => not trusted by default.
            # Model order matters: the router sends models[0] only, and
            # the 2026-11-26 live proof 404'd on llama-3.3-70b-versatile
            # (model_not_found on this account) while openai/gpt-oss-120b
            # — the connector helper's proven model — answered 200. The
            # proven model leads. The spare (v1.0.22) is
            # llama-3.1-8b-instant: it exists on the account and draws
            # on its own per-model free quota (~500k tokens/day), so
            # the router's 404/429 rotation lands on a second, real
            # pool instead of the dead versatile id.
            ProviderCfg("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                        ["openai/gpt-oss-120b", "llama-3.1-8b-instant"], trusted_for_private=False,
                        enabled=bool(os.environ.get("GROQ_API_KEY"))),
            # Gemini free tier (AI Studio key), via Google's
            # OpenAI-compatible endpoint. gemini-flash-latest is the
            # documented alias for the current Flash model.
            ProviderCfg("gemini-free", "https://generativelanguage.googleapis.com/v1beta/openai/",
                        "GEMINI_API_KEY", ["gemini-flash-latest"], trusted_for_private=False,
                        enabled=bool(os.environ.get("GEMINI_API_KEY"))),
            # Cerebras free tier (~1M tokens/day; llama-3.3-70b is the
            # documented free-tier flagship).
            ProviderCfg("cerebras", "https://api.cerebras.ai/v1", "CEREBRAS_API_KEY",
                        ["llama-3.3-70b"], trusted_for_private=False,
                        enabled=bool(os.environ.get("CEREBRAS_API_KEY"))),
            # OpenRouter free models. "openrouter/free" is OpenRouter's
            # own free-model auto-router (verified present in the keyless
            # GET /models list 2026-11-26; the individual :free roster
            # rotates, the router id does not).
            # T1 zero-retention own-key (v1.0.67): trusted
            # ONLY because router hardcodes provider
            # {zdr:true, data_collection:"deny"} on every
            # OpenRouter request, both transports, failing
            # closed when no ZDR endpoint matches.
            ProviderCfg("openrouter-free", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                        ["openrouter/free"], trusted_for_private=True,
                        enabled=bool(os.environ.get("OPENROUTER_API_KEY"))),
            # AgentRouter free credit. Community relay, unknown retention
            # => NOT trusted for private content.
            ProviderCfg("agentrouter", "https://agentrouter.org/v1", "AGENTROUTER_API_KEY",
                        ["claude-opus-4-8", "gpt-5.6-sol", "deepseek-v4-flash"], trusted_for_private=False,
                        enabled=bool(os.environ.get("AGENTROUTER_API_KEY")),
                        cooldown_seconds=1800),  # daily batch quota: cool longer
            # Custom OpenAI-compatible endpoint (the user's own server
            # or a relay they trust). Needs base URL + key (+ optional
            # model name) in the environment; absent = absent.
            ProviderCfg("custom-openai", os.environ.get("CUSTOM_LLM_BASE_URL", ""),
                        "CUSTOM_LLM_API_KEY",
                        [os.environ.get("CUSTOM_LLM_MODEL", "default")],
                        trusted_for_private=False,
                        enabled=bool(os.environ.get("CUSTOM_LLM_BASE_URL")) and
                                bool(os.environ.get("CUSTOM_LLM_API_KEY"))),
            ProviderCfg("cloudflare-workers-ai", "", "CLOUDFLARE_API_TOKEN",
                        [], trusted_for_private=False, enabled=False),
            # A local model (Ollama on the host) is the ONLY default-trusted path
            # for private content. Enable when installed.
            ProviderCfg("local-ollama", "http://127.0.0.1:11434/v1", "",
                        ["llama3.1:8b"], trusted_for_private=True, enabled=False),
        ]
        return c
