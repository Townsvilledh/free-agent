# Ensemble orchestration patterns (2026-12-27) — pattern-only, no import

Source lead: X post by @0xMovez, 26 Dec 2026 ("20 GitHub repos you
need to build Agent Ensembles with Opus 5.6"); research note
`~/workspace/research_notes/x-leads-2026-12-27-0xmovez.md`. The post's
claims ($100K/month savings, 10k+ ensembles) are unverified author
hype from an account whose listicles recycle formats across model
names. **Nothing was fetched, installed or copied.** This spec
patterns the seven transferable ideas into Lille, names the keyless
conflict, audits the named repos as far as the evidence goes, and
records the dedupe against existing packs. The working discipline
ships as `skills/ensemble-orchestration/` (own-written); this spec
holds the design and the adoption bar.

## The keyless conflict, stated plainly

The source stack is built on paid, keyed Claude models: Agent SDKs,
Managed Agents, Claude Code seats, GitHub Actions review. Lille's
brain is keyless (free routes, exhaustive fallbacks with cooldowns;
a personal key is an optional vault entry, never shipped, never
required). So: **patterns transfer, dependencies do not.** Every
pattern below is re-expressed in keyless terms — "second model"
means a different keyless route/model family where one is up, fresh
context on the same route (labelled weaker) where none is; "cost"
means route calls, cooldowns, wall time, bytes and battery, not
dollars; "10k ensembles" is rejected as a shape — on shared keyless
rate limits an oversized ensemble starves itself, and Lille's
default is the smallest ensemble that covers the work.

## Repo audit — status: all unverified, none adopted

The post names 20 repos under `github.com/anthropics/*`. In the
research pass, repo existence, licences and contents were **not**
verified, and this spec does not upgrade that: every entry below is
a name in a listicle, evidence of nothing. Grouping is the post's.

| Group (post's) | Named repos | Lille verdict |
|---|---|---|
| Rules, loaded first | skills, claude-plugins-official, knowledge-work-plugins, claude-cookbooks | Pattern only: skills-on-demand (§1 of pack). Plugin/knowledge packs = untrusted instructions until audited one by one (skill-safety); bulk import refused. |
| Lead model | claude-code, cwc-long-running-agents, single-agent-loop-kit, launch-your-agent | Patterns only: second-model done-check, subagent pruning (§§3–4). Managed-Agent hosting is a paid/keyed dependency — cut under keyless. |
| Parallel builders | Agent SDK Python, Agent SDK TypeScript, claude-agent-sdk-demos, claude-quickstarts, claudes-c-compiler, code-migration-kit | Dependency cut: SDKs bind the brain to a keyed vendor. Pattern kept: orchestrator-worker seats (§2). The C-compiler story is an anecdote, not evidence for Lille's shape. |
| Review ("no proof, no PR") | claude-code-action, claude-code-security-review, defending-code-reference-harness | Pattern kept: no proof, no ship (§3). Actions-hosted review is a keyed dependency; Lille's checker seat runs on her own routes. Security-review adoption, if ever, goes through the security packs' authorised-scope gates. |
| Watchdog tier | sandbox-runtime, claude-code-monitoring-guide, oncall-kit | Patterns kept: per-seat sandbox limits, cost accounting, investigate/escalate split (§§5–7). |

Adoption bar for any one of these, ever: licence read in the repo
itself and compatible with AGPL-3.0-or-later; code read, not README
claims; supply-chain check (maintainer, telemetry, bundled
credentials, install scripts); keyless cut applied (any paid/keyed
route removed or made a vault-optional extra); one repo at a time,
held-out test before it earns a place. Until a repo clears that bar
it stays a name in this table.

## Dedupe against existing packs

Checked against the harness-adjacent packs in this tree; the new
pack adds the ensemble layer only and defers to neighbours:

- **harness-discipline** — owns plan annotation/approval, loop
  budgets, typed tool adapters, money/identity approval per call.
  New pack allocates that budget across seats; it does not restate
  budget mechanics.
- **verification-proof** — owns evidence standards, builder≠checker,
  held-out cases, pinning/hashes/disclosure. New pack applies it
  between seats (checker seat, three-verdict form, deterministic
  checks first).
- **software-factory** — owns code-specific gates (spec-first, diff
  secret scan, no proof no merge). New pack is domain-general seat
  topology; for code, both apply.
- **worktree-discipline** — owns tree/branch isolation. New pack
  references it for the shared-files case instead of repeating it.
- **skill-safety** (+ `free_agent/skills.py` scanner) — owns pack
  audit and refusal rules. New pack adds disclosure discipline:
  catalogue → body → deep references, narrow triggers, per-seat
  pack sets. Loader already enforces trigger selection with a cap
  (`select_skills`, limit 3).
- **agent-architecture-patterns** — owns graph state/checkpoints and
  layered memory. New pack's seat ledger is run state, not a
  workflow graph; checkpoint/resume stays with taskstore.
- **ops-checking** — owns the error ledger and repair queue. New
  pack's escalation packet is the human-wall shape, distinct from
  error repair.
- **smallest-change-review** — owns fresh-context (goldfish) review
  and smallest-change ladder for code. New pack's pruning test is
  about seats, not code; the fresh-context idea is shared ancestry,
  applied to done-verification.
- **self-improvement-loop** — owns lesson recording and bounded
  harness edits. Pruning/cost lessons land there; this pack only
  says to record them.
- **universal-agent** — proficiency protocol; no overlap beyond
  "study before claiming", which governs this very adoption.

No existing pack covered orchestrator-worker topology, seat pruning,
per-seat sandbox limits, ensemble cost accounting or the
investigate/escalate packet — those are the genuinely new content.

## Design anchors in existing code (pattern → mechanism)

- Skills on demand → `free_agent/skills.py`: manifest catalogue,
  trigger-matched `select_skills` (cap 3), scanner-gated loading.
  Gap the pack closes by discipline, not code: narrow triggers,
  per-seat pack sets, unused-pack pruning evidence.
- Orchestrator-worker → `free_agent/loop.py` (plan→act→observe,
  step budget, finish accepted only when claimed files exist) and
  `free_agent/taskstore.py` (checkpoint after every step, resume
  without repeating completed steps). Seat ledger is the missing
  record; briefs stand alone so a seat can be re-run from its brief
  plus checkpoint.
- Second-model done-verification → loop.py's deterministic finish
  check is the floor; checker seat adds criteria-level judgement on
  a different route family where available (`free_agent/router.py`
  route chains make "different family" a routing choice, cooldowns
  permitting). Same-route fallback labelled weaker.
- Subagent pruning → necessity test before spawn, ledger read after;
  lessons via self-improvement-loop. No code change proposed until
  a seat ledger exists to read.
- Sandbox limits per seat → `free_agent/sandbox.py` already jails
  file tools to the task dir, scrubs secret env vars, caps output,
  and runs code network-isolated where `unshare` exists (reporting
  honestly where it does not). Per-seat = per-task-dir today;
  briefs name read/write boundaries and tool allowlists, with
  money/identity tools never in a worker allowlist.
- Cost accounting → router.py already records which route served
  (provider + category, never content) and manages cooldowns;
  routefacts.py bounds attempt deadlines. Ledger adds per-seat
  aggregation: calls by route, reported tokens (unreported labelled,
  never estimated), cooldowns burned/waited, wall time, bytes,
  steps. Dollars only for a user's own keyed route, labelled.
- Escalation → taskstore `parked_at_wall` (observed wall evidence,
  resume after the human step) is the mechanism; the pack adds the
  packet shape: findings with evidence, single human action, what
  happens next, escalated once and complete.

## Acceptance checks (for whoever wires this in)

1. Pack passes the loader scanner and is trigger-selected for an
   ensemble-shaped task without displacing harness-discipline or
   verification-proof on their own trigger phrases.
2. A two-seat drill (builder + checker on different route families,
   or labelled same-route) returns the three-verdict form, and a
   finish claim with a missing artefact is refused by the checker.
3. Cost ledger for the drill names calls/cooldowns/wall time per
   seat from records written during the run, with unreported tokens
   labelled unreported.
4. Pruning read: a seat spawned without a necessity answer is
   refused at brief time in the drill, and the refusal is recorded.

## Wiring note

This change adds new files only (`skills/ensemble-orchestration/`,
this spec). Registering the pack in the Android builtin list
(`BuiltinSkills.kt`) and any selffacts/selfimprove mention are
existing-file edits left to the committing parent, so this pattern
lands without colliding with in-flight work in the same tree.
