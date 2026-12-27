# Agentic web slice into Lille — licence audit (27 Dec 2026)

Findings: ~/workspace/research_notes/x-leads-2026-12-27-saluiux.md
(@saluiux post on the Cognizant Open Agentic Web Challenge).
Rule applied: audit-first, licence read per repo, no bulk install,
own-written pack, pattern study only.

## Contest verdict — unchanged, do not revive

The challenge was already known and scrapped by Ethuram on
24 Nov 2026 because the demo video must include him personally
explaining, not AI-generated. Nothing in this slice re-opens,
re-pitches or enters it. Only the underlying engineering pattern
is taken, as the findings' Lille slice directed.

## Licence audit (verified in-repo, 27 Dec 2026)

- cognizant-ai-labs/agentic-web — Apache-2.0 (repo licence field
  and LICENSE file), main at a5efcf59148eebb7f37a97874532f9f6d03637df.
  Spec (MVP profile), browser runtime, agentify-website skill and
  conformance/check_site.mjs all live in this repo. Apache-2.0
  would permit vendoring with licence/NOTICE kept, but nothing
  was copied or installed: wallet-adjacent surfaces do not take
  unreviewed bulk code (skill-safety). Any future adoption pins
  a commit, keeps notices, diff-audits one component at a time.
- projnanda/nanda-index-v2 — Apache-2.0 (repo licence field and
  LICENSE file), main at 7d6b46635252f8c473fec157e200dbeb6c6d6ae3.
  Its demo/ is separately MIT-licensed per its README; neither
  was taken. Index/resolution concepts studied as pattern only.
- NANDA framing ("identity is not authority", index as pointer
  switchboard, signed agent records) taken as concepts in
  own words; no paper or site text reproduced.
- Neuro SAN, Otari and other starter tools named by the spec:
  not audited, not adopted, no dependency created. Caller-owned
  inference in the pack is keyless-first per Lille law; a
  visitor's own key is their option, never shipped or required.

## Landed (new files only)

- skills/agentic-web/SKILL.md — three-part surface (public
  manifest + network as data; browser runtime on static HTTPS,
  caller-owned inference, deny-by-default peer policy with
  consent card; one interaction interface for humans and agents,
  actions classified read/write/irreversible, confirmation
  before irreversible), NANDA trust split (discovery / identity
  / capability / authority / trust — identity is not authority,
  capped allowances even for verified agents), bounded Fluid /
  TALA / Lille surfaces, and the three-stage conformance-checker
  QA gate (files, partner view, page drive; skipped checks named,
  never silent passes).
- skills/agentic-web/manifest.json — own-work, triggers fitted
  to the pack, no collision with existing packs (no agentic-web,
  NANDA or agent-manifest material existed in skills/, specs/ or
  free_agent/ before this slice).
- skills/agentic-web/templates/{fluid,tala,lille}.agent-manifest.draft.json
  — own-written draft manifests, valid JSON, status
  draft-not-deployed, placeholder origins on purpose so no
  checker can pass them as live. Field names must be verified
  against a pinned upstream spec version before deployment;
  they claim no conformance today.

## Not done, deliberately

- No deployment to Fluid, TALA or Lille origins; no NANDA Index
  or directory registration (a listing before a live,
  conformance-proven surface is a false claim).
- No upstream runtime/checker/skill vendored or installed.
- No existing file touched: BuiltinSkills.kt, existing tests,
  loop.py and tasktools.py untouched by design.

## Left to parent (next release after 1.0.86)

1.0.86 committed at 46 packs while this slice was written;
agentic-web is +1 on top, with parallel slices also landing.
Android mirror (BuiltinSkills.kt), pack-count strings, SelfFacts,
tests and version bumps are the parent's to reconcile at commit. Deployment/registration of any template is
a later, separately verified step, gated on the conformance
checker existing and passing on the real origin.
