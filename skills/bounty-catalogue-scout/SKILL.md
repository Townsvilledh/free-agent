# bounty-catalogue-scout

Catalogue intake for bug-bounty and audit-contest listings, folded
in 27 Dec 2026 from a 20-programme catalogue lead (Immunefi,
HackenProof, CertiK, Guardian, Sherlock and direct programmes).
Own-written. This pack governs how listings are deduped, gated and
ranked before any hunt; whether a target may be touched lives in
bug-bounty-discipline, and how a validated finding is written lives
in bounty-report-writing. Authorised scope only, always.

## A catalogue is not income
Every listing is lottery-track: proof-of-concept or nothing, private
report, discretionary payout. Headline "up to" figures are the
maximum-severity ceiling, not expected pay — a $6M ceiling on a
heavily audited protocol is worth less, in expected terms, than a
$2k ceiling on a fresh small scope. Never present catalogue totals
as pipeline, never let catalogue browsing displace concrete paid
work, and time-box any hunt before it starts.

## Intake record (one row per programme, deduped)
Canonical key: platform + programme + in-scope asset set. The same
protocol listed on two platforms, or reposted in a later catalogue,
is one row with both sources noted — never two opportunities.
Each row carries, verified from the programme's own page (a social
post is a lead, never the record):
- Scope verbatim: contracts/repos/hosts in, exclusions, eligible
  bug classes, affected versions, safe-harbour terms.
- Payout terms: ceiling per severity, currency (stable/fiat vs
  project token — token-denominated rewards need a liquidity check
  before they count for anything), payout rail, minimum qualifying
  impact, known-issue and duplicate policy.
- Identity gate: KYC/KYB requirement and at what stage (submission
  vs payout), document type, jurisdiction exclusions. Verify per
  programme before hunting — major platforms commonly gate payout
  on KYC even when submission is pseudonymous. A gate the user
  cannot pass (passport-only, excluded jurisdiction, card) kills
  the row before any time is spent, and is recorded as the reason.
- Deadline and freshness: contest end date if any, programme start
  or last scope change, audit history (how many firms, how recent).
- Date verified. Terms change; a row older than its verification
  date is a lead to re-check, not a fact.

## Ranking: freshness against audit depth
Rank by expected value, not ceiling: small/newer scopes with recent
code changes and thin audit coverage outrank famous, repeatedly
audited giants where the easy classes are long gone. Prefer scopes
matching proven proficiency (contract class, language, invariant
shape already practised in labs). Deprioritise token-denominated
rewards with unverified liquidity, programmes whose identity gate
fails, and contests whose deadline cannot fit the time-box.
Re-rank when a scope changes; a fresh deployment or upgrade resets
freshness.

## Hard bounds
No unauthorised testing, ever — catalogue presence is not
permission; only the programme's published scope is. No public
hint, post or issue before the disclosure window. Identity and
payout steps are the user's own, named as gates, never satisfied
through another person or a borrowed identity. A bounty counts
only when it lands.
