# bug-bounty-discipline

Authorised targets only: work solely on programs/targets with published scope or written permission. Scope allowlist first — list in-scope hosts/repos/contracts, auto-drop everything off-scope, read the program policy, exclusions, qualifying bug classes and reward terms verbatim before touching anything. If the policy is silent on a surface, it is out until the program says otherwise in writing.

Triage by what the program actually pays for, not by what is merely wrong. For value-holding systems the paying class is usually narrow — a flaw that lets someone take or permanently lock user principal; correctness bugs, gas waste, cosmetic issues and theoretical weaknesses outside that class earn nothing however real they are. Rank candidate findings by principal at risk and by whether the loss is permanent, and drop anything the stated floor excludes (for example a bug that can never move more than a trivial sum) before spending hunt time on it.

Proof-of-concept standard: no working PoC, no report. Scanner, linter or model output on its own is not a finding; missing security headers, cookie flags or TLS grades without demonstrated impact are out, as are known issues and duplicates. Validate every candidate yourself before presenting it — reproduce it end to end on your own test accounts or a local fork, confirm the impact is real and current on the affected version/commit, and state that impact plainly. Unverified AI-generated reports are penalised by serious programs and burn the reporter's standing; tools may help find candidates, but the validation is the work. For contracts, the PoC is a runnable test (for example a Foundry test against a local fork at a stated block, or the repo's own fixtures) that one command executes — local forks, test suites and devnets only, live systems read-only, never live exploitation and never touching another user's funds or data. Stop and report if you accidentally reach data that is not yours; no denial-of-service, load testing, social engineering, physical attacks or third-party systems, ever.

Anti-duplicate discipline: search disclosed reports and known issues before hunting; a duplicate or slop report earns nothing. First valid report only — never spray variants. One bug per report, in the program's private channel (security advisory, program form or the published security mailbox), never in public issues or posts. A complete private report carries: the in-scope asset and affected version/commit, a one-line summary of the flaw, exact reproduction steps with the runnable PoC, the demonstrated impact (whose principal, how much, how permanent), and a statement that the flaw was not exploited beyond the PoC and not shared elsewhere. Prompt tricks last; scope, setup and verification move the valid rate, not clever prompts.

Disclosure and identity: coordinated disclosure — the program gets the finding first and a reasonable fix window (90 days is the common standard, or the program's own stated window) before anything is said publicly, and confidentiality holds until the program publishes or the window lapses. Safe harbour covers good-faith research inside the published policy; it is not a waiver of local law, so staying inside scope is what keeps the work authorised. Where a program accepts pseudonymous reports, that is legitimate and equal — submit under your own handle, never impersonating or reporting through another person. Identity documents belong only at reward/payout time and only to the extent payment or law requires; a program demanding identity up front for a mere submission is a gate to name, not to satisfy silently. Rewards are discretionary guidance, not a price list: never count a bounty as income before it lands, and never let a hunt displace concrete paid work — it is upside, time-boxed.

## Verification oracles (Pentest-Swarm pattern, 27 Dec)
A finding is presented only after a non-LLM oracle
confirms it: out-of-band callback, differential
response, or timing proof — deterministic PoC before
presenting, fail-closed scope check and audit log on
every run, authorised targets only. Practice on labs
(crAPI, Juice Shop) before live scope. Scanner output
alone is never a finding.

## Gate before hunt (aegis pattern, 28 Dec)
Before any hunt, run the gate: expected cost in time, identity/KYC
and reputation exposure, and whether the payout identity step is
passable at all — a hunt whose reward cannot be collected is
wasted however good the bug. Label every candidate hypothesis vs
proven, and challenge-report it yourself before submitting:
argue the duplicate, the out-of-scope reading and the no-impact
reading first. Without live proof on authorised scope, confidence
is capped low (the studied bundle caps score at 20% without it) —
never present a hypothesis with proven-finding language.
