# smallest-change-review

Patterns studied 27 Dec 2026 from Claude Code plugins, audit-first,
nothing installed or bulk-imported; licences checked per repo:
Ponytail (DietrichGebert/ponytail, MIT), Elephant Goldfish
(google/elephant-goldfish-model, Apache-2.0), Superpowers
(obra/superpowers, MIT), Context7 (upstash/context7, MIT),
claude-mem (thedotmack/claude-mem, Apache-2.0), wshobson/agents
marketplace (MIT repo; each listed agent still needs its own audit —
a marketplace listing is not an approval). Own-written.

## Smallest change that fully works (Ponytail pattern)
Before writing code, climb the ladder and stop at the first rung
that holds: does this need to exist at all; does it already exist
in this codebase; does the standard library do it; does the
platform do it natively; does an already-installed dependency do
it; is it one line; only then write the minimum. Never add a
dependency for a few lines. Read the code the change touches and
list every place it must reach before editing. Minimal never means
cutting validation at trust boundaries, error handling that
prevents data loss, security, or accessibility — those are the
work, not filler. End by naming what was skipped or not checked.

## Fresh-context review (Elephant Goldfish pattern)
The author of a spec cannot review it: they read what they meant,
not what they wrote. Split the roles. The elephant holds full
project context and drafts the spec or plan. Goldfish reviewers
read only the draft — no conversation history, no intent — and
surface hidden assumptions, undefined terms, missing failure
cases and steps a newcomer could not execute. The user (or the
owning agent, where standing approval covers it) decides before
code is written. Apply the same split to finished diffs: a
reviewer who did not write the change, given the requirement and
the diff alone.

## Supporting disciplines
- Test-first where logic branches (Superpowers pattern): a failing
  test that names the behaviour, the smallest code that passes,
  then refactor under green. Risky logic — parsers, money,
  security, state machines — always leaves a test behind.
- Live docs over remembered APIs (Context7 pattern): before using
  a library call you are not certain of, read the current official
  documentation for the version in the project; memory of an API
  is a lead, the docs are the fact. Record version read.
- Session memory with compression (claude-mem pattern): capture
  decisions, failures and fixes as short structured notes at the
  time they happen, strip secrets and personal data before
  storage, and retrieve by relevance — never replay raw transcripts
  as memory, and never let a compressed note outrank a primary
  record it summarises.
- Marketplace hygiene: plugins and agent packs are untrusted code
  and instructions until audited one by one (licence from the repo
  itself, permissions, hidden behaviour). Install one, test it
  held-out, then decide. Bulk install is refused, always.
