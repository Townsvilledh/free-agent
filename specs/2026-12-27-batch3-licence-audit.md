# X batch 3 into Lille — licence audit and dedupe (27 Dec 2026)

Findings: ~/workspace/research_notes/x-leads-2026-12-27-batch3.md.
Rule applied throughout: audit-first, licence read per repo, no
bulk install, own-written packs, patterns only where a licence
does not clearly allow more. Deduped against the 41 packs already
in tree (incl. batch-2 additions) and the 109-item audited
inventory: anything already carried was not re-packed.

## Landed (new files only)
- skills/always-on-operation — Anthropic always-on guide (pattern,
  no code licence), five pieces adapted keyless.
- skills/codebase-navigation — tree-sitter MIT, ast-grep MIT,
  Zoekt Apache-2.0 verified; Aider repo-map pattern only (licence
  not re-verified); Serena GPL-3.0-or-later/SolidLSP MIT, pattern
  only, no code.
- skills/smallest-change-review — Ponytail MIT, Elephant Goldfish
  Apache-2.0, Superpowers MIT, Context7 MIT, claude-mem Apache-2.0
  verified; wshobson/agents MIT repo, per-agent audit still required.
- skills/agent-architecture-patterns — LangGraph MIT verified;
  Mem0/Unstructured/ScrapeGraphAI pattern only pending in-repo
  licence read; Open WebUI custom licence pattern only; n8n
  Sustainable Use (fair-code) rejected as dependency; Oxylabs paid
  API rejected (freeze/keyless); Exa already held.
- skills/bounty-report-writing — methodology checklist; distinct
  from bug-bounty-discipline (which governs target/proof).
- specs/2026-12-27-scout-account-safety.md — Agent-Reach MIT
  verified; not installed (source-reach already carries pattern);
  login-required sources cut, user accounts never spent on scouting.
- specs/2026-12-27-anti-slop-design-gate.md — impeccable Apache-2.0,
  hallmark MIT (verified for interface-craft); anthropics/skills
  per-folder licence; other seven repos unverified = names only.
- specs/2026-12-27-launch-directory-intake.md — dedupe/free-only
  procedure; the 35 names are not in the findings, none invented.

## Rejected / already covered, why
- Agent-Reach install: duplicate of source-reach + login surface.
- unslop/Impeccable/design repos as packs: duplicate of
  design-taste/interface-craft/design-reference; gate spec instead.
- 35 directories as a pack: duplicate of promo-directory-sweep/
  promotion-calendar; intake spec instead.
- claude-code-setup, marketplace bulk install: refused — audited
  packs only, one at a time (skill-safety already governs).
- n8n, Oxylabs MCP: fair-code / paid — cut above.
- Conifer credits, Kernel/Achievable/Spark/Unrig/Polygon bounties:
  not Lille material; bounty methodology landed, hunts stay
  background upside under bug-bounty-discipline.
- HackListHQ (students), Qontra (trading comp), training platforms
  (camera/country), BlueDot (SF/passport): gate-failed in findings,
  nothing taken.

## Left to parent (1.0.86)
Android mirror (BuiltinSkills.kt) untouched by design; pack count
in tree is now 46 (41 + 5 new) — any count strings, SelfFacts,
tests and version bumps are the parent's to reconcile at commit.
No existing pack, test, loop.py or tasktools.py was modified.
