# bounty-report-writing

Methodology folded in 27 Dec 2026 from bug-bounty report practice
(scope, root cause, reproducible proof, expected vs observed,
pre-submission checklist, severity honesty). Own-written. This pack
governs how a validated finding is written; whether a target may be
hunted at all, and the proof standard before writing, live in
bug-bounty-discipline. Authorised targets only, always.

## The report, in order
1. Scope line first: program, in-scope asset, affected version or
   commit, and the policy clause that makes this class eligible.
   A triager who cannot place the report in scope in ten seconds
   will not rescue it later.
2. One-line summary naming the flaw and the impact, no adjectives
   doing the work of evidence.
3. Root cause, not just symptom: the exact code path or
   configuration that allows the flaw, why existing checks do not
   stop it, and the smallest change that would fix it. A report
   that only shows a surprising output leaves the fix — and the
   severity argument — to guesswork.
4. Reproduction a stranger can run: prerequisites, numbered steps,
   the runnable proof (test against a local fork, script against
   your own test accounts), and the exact output that proves it.
   One command where possible; state versions, block numbers,
   seeds and configuration so the result is deterministic.
5. Expected vs observed, side by side: what the system promises
   (documentation, invariant, policy) and what it actually does,
   with the gap stated in numbers — whose principal, how much,
   how permanent.
6. Severity argued honestly: map impact to the program's own
   severity table, name preconditions and limits plainly, and
   never inflate. An overstated severity that triage cuts down
   costs more standing than a correctly-stated medium earns.
   If a precondition is unrealistic, say so and let the class
   fall where it falls.
7. Boundaries respected: statement that the flaw was not exploited
   beyond the proof, no other user's funds or data touched, not
   shared elsewhere, and what you stopped at when you reached the
   edge of scope.

## Pre-submission checklist (all must pass)
- In scope verbatim, eligible class, not a known issue or
  disclosed duplicate (searched, with date).
- Proof reproduced end to end by you, on the current version,
  from a clean state — scanner or model output alone never ships.
- Root cause identified; fix suggestion is concrete and minimal.
- Expected vs observed quantified; severity matches the program
  table without inflation.
- One bug per report; private channel only; no public post,
  issue or hint before the program's disclosure window.
- Identity and payout steps named as gates where they exist,
  never satisfied silently or through another person.
- Time-box respected: the hunt was upside, and writing the report
  does not displace concrete paid work. A bounty is not income
  until it lands.

## Training loop
Audit competitions and public disclosed reports are the practice
ground: re-derive a disclosed finding from its root cause before
reading the write-up, then compare. Each closed report — paid,
duplicate or rejected — becomes a lesson entry: class, root-cause
shape, what triage said, what to check first next time.
