# Security-agent taxonomy note (2026-12-27) — taxonomy only, no import

Source lead: X batch2 2026-12-27 (@didi_xbt): a follow-gated list claiming
38 open-source "self-running AI hacking agents" in four categories. The
list itself is **unverified** (follow-gate not passed; repos, licences and
code quality unchecked). This note records the taxonomy and the adoption
bar. **Nothing is installed, run, connected to keys, or imported.**

## Taxonomy (concepts, not tools)

1. **Recon / bug-bounty agents** — asset discovery, scope mapping,
   hypothesis generation for authorised programs. Lille already covers
   this method-side (bug-bounty-discipline, red-team-audit-roles:
   scope allowlist first, PoC or it is not a finding).
2. **LLM / contract red-team tools** — prompt-injection and model-abuse
   test harnesses, contract analysis. Useful as *test-design* ideas for
   Lille's own red-team lanes against her own surfaces.
3. **Honeypots / tarpits** — defensive decoys that waste an attacker's
   time and log their behaviour. The one genuinely defensive category;
   relevant if Lille/Fluid ever run a public endpoint worth decoying.
4. **Exploit factories** — mass exploit generation/deployment. **Cut,
   permanently.** No adoption, no study-for-use, no "authorised" framing
   makes this Lille's lane; her security work is authorised-scope
   research with reproduced PoCs and coordinated disclosure.

## Adoption bar (any repo, from any list)

- Each repo audited individually before any use: licence compatible with
  AGPL-3.0-or-later, code read (not just README claims), provenance and
  maintainer sanity, no bundled credentials/telemetry, no offensive
  payloads. A list's marketing count ("38 agents") is evidence of nothing.
- Follow-gates and engagement farming lower trust, never raise it; a
  gated list is treated as unverified until the repos are seen directly.
- Authorised own-system / published-scope testing only, scope allowlist
  enforced before any tool runs, findings privately disclosed first —
  the existing discipline packs govern, this note adds no exceptions.
