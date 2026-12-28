# horizon-web-intake

Browser/scraping tooling for Horizon deep-scout intake, audited
27 Dec 2026 (licence read per repo). Nothing bulk-installed;
adopt one tool at a time when a scout job needs it. Intake depth,
source tiers and the shallow-scan gate live in deep-scout; route
fallback and account safety live in source-reach. This pack is
which tool, under what licence, inside what bounds. Own-written.

## The audited tools (licence verified 27 Dec 2026)
- Playwright (microsoft/playwright) — Apache-2.0. Deterministic
  browser automation: render JS pages, capture network/DOM,
  repeatable walks. The default intake engine; no model, no key.
- Crawl4AI (unclecode/crawl4ai) — Apache-2.0. Crawl-to-markdown
  for research corpora. Check its optional LLM-extraction features
  stay off or on free routes (keyless rule below).
- Scrapy (scrapy/scrapy) — BSD-3-Clause. Structured crawling
  pipelines for large, regular monitoring jobs; honour its
  robots/rate machinery rather than disabling it.
- Stagehand (browserbase/stagehand) — MIT. AI-driven browser
  actions (act/extract/observe). Pattern value is high; two
  traps: it needs a model to drive it, and its hosted Browserbase
  cloud is a paid, keyed service. Adopt only self-hosted, driven
  by free/keyless routes, degrading to deterministic Playwright
  steps when no free route answers — never a hard dependency on a
  paid key, never Lille's brain by the back door.

## Keyless rule
Intake must run with no personal key shipped and no paid account:
deterministic tools first (Playwright/Scrapy/plain fetch), model-
assisted extraction only on free routes with a deterministic
fallback. A tool that stops working when a credit runs out is a
route, not infrastructure.

## Hard bounds (ToS, rate, accounts)
- Authorised, public targets only. Respect robots.txt, site terms
  and rate limits; a 429 or bot-check is a stop for that surface,
  not a puzzle to defeat. No paywall, login-wall or CAPTCHA bypass.
- Never scrape logged-in as the user, never risk the user's main
  accounts (@jeetethuram, @ethuram or any successor), no alt
  accounts to route around limits. Public routes, official APIs,
  feeds and mirrors first.
- Pace like a reader, not a flood: bounded concurrency, delays,
  caching and dedupe against memory (canonical URL key) so no run
  re-fetches what a previous run understood. Identify honestly
  where a user-agent is set; no impersonation of a human browser
  to evade a stated block.
- Personal data minimisation: collect what the need statement
  requires, strip tracking parameters, date every capture, and
  never present a dated capture as current state.
- A wall is reported exactly (page, what it showed) after
  legitimate routes are exhausted — never dressed as success,
  never pushed through.

## Research stack candidates (28 Dec)
Crawl/parse/store/memory components (Crawl4AI-class crawling,
Docling-class document parsing, Chroma-class vector store,
mem0-class long-term memory) enter the audit queue as patterns
for research intake: licence in-repo, paid-API/key assumptions
named (most stacks assume paid model APIs — keyless law means
patterns only), local-first storage, dedupe and source
weighting preserved. No bulk install of a research stack.
