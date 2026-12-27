# X batch 5 into Lille — licence audit and dedupe (27 Dec 2026)

Findings: ~/workspace/research_notes/x-leads-2026-12-27-batch5.md.
Rule applied throughout: audit-first, licence read per repo before
adoption, no bulk install, own-written packs, patterns only where a
licence is unverified. Nothing from this batch was installed,
downloaded or run; every named tool below is a candidate or a
pattern until its in-repo licence and code are read.

## Landed (new files only)
- skills/authorised-pentest — REDCELL walkthrough lead as pattern:
  authorised-scope only, written authorisation, fail-closed scope
  allowlist, non-LLM verification preferred, audit log, lab-first
  tool adoption bar. AI bug-hunting study loop folded in (below).
  Distinct from bug-bounty-discipline (target/proof) and
  bounty-report-writing (write-up): this is the engagement run.
- skills/code-quality-gate — Ruff + Biome local lint/format gate
  and OpenRewrite mechanical refactoring, dry-run and diff-read
  rules. Semgrep/Gitleaks/Trivy already run in Night Shift Clerk;
  not duplicated. Licences permissive-family per findings, verify
  in-repo at adoption.
- skills/bounty-registry — programme registry and legitimacy
  check: operator, scope verbatim, KYC/payout gates, payout
  history, demo-URL programmes unverified until operator and
  payer are proven. One active hunt, lottery-track framing.
- skills/local-asr-ears — VibeVoice-ASR-BitNet pattern: CPU
  diarisation + timestamps + hotwords, ~1.58GB weights =
  companion/server class, not primary on a 4GB phone; code and
  weights licences audited separately; offline proof required.
- skills/local-rag-patterns — Chroma/Haystack/Ragas/Ollama/
  ComfyUI patterns (local vector store with provenance, staged
  RAG, measured retrieval/faithfulness, local models, node-graph
  visual workflows; ComfyUI GPL-family noted). Paid scraping cut.
- tests/test_xleads_batch5_packs.py — selection, content and
  clean-load checks for the five packs.

## Agentic Awesome Skills — audit queue, no bulk (sickn33 lead)
~4,000 claimed skills is a discovery catalogue, never a pack to
swallow; skill-safety already governs and this spec adds the queue
procedure. Dedupe against the 109 already audited and the packs in
tree first — anything already carried is not re-audited or
re-packed. Each surviving candidate is audited one at a time:
per-skill licence from the primary source, text scanned for
rule-override / exfiltration / hidden behaviour / proxy patterns,
declared permissions vs actual asks, supply-chain provenance
(who wrote it, when, what it pulls in). One in, tested held-out,
then decide. Star counts and catalogue size are evidence of
nothing. No bulk install under any framing, including "core picks"
that select on the user's behalf.

## AI bug-hunting study (amahrous79 lead)
26-minute video, structure claimed in 10 ideas / 5 phases, not yet
watched. Study queue only: transcribe, extract the structure,
test each technique in a lab Lille owns, keep what reproduces,
log what fails. Folded as the study loop in authorised-pentest;
no tool adoption and no methodology claim until the material is
actually read and lab-tested. Same standing as the report-writing
slice already in tree.

## Rejected / already covered, why
- Claude Corps (Anthropic fellowship): gate fail, US work
  authorisation + in-person placement; no Lille slice.
- Monetisation repos (arbitrage/trading/directories): live
  trading and marketplace flipping cut; directories already
  covered by scout; dataset catalogue reference only, no pack.
- Oxylabs paid scraping MCP: cut — paid keys, freeze, keyless
  brain; recorded in local-rag-patterns.
- AutoGen/CrewAI/Flowise as dependencies: pattern-only, Lille's
  architecture stays hers; recorded in local-rag-patterns.
- Seven extra bounty programmes as hunts: registry pattern
  landed instead; Unrig already the active hunt, no spreading
  thin; demo-URL programme unverified.
- REDCELL / VibeVoice / Chroma et al. as installs: not adopted —
  licence and code audit is the next step for each, in that order.

## Left to parent
Android mirror (BuiltinSkills.kt) untouched by design; pack count,
SelfFacts, count strings in existing tests and version bumps are
the parent's to reconcile at commit. No existing file was modified.
