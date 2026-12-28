# security-self-audit

Audit your own product the way an attacker would, on systems you own or are authorised to test. Threat-model first: assets, trust boundaries, who can reach what. Probe the agent surface: prompt injection through pasted links/files, tool-call smuggling, credential leakage into logs/chat, approval-gate bypass, privacy routing downgrade. Every finding needs a reproduced case and a severity grounded in real impact, not scanner output. Fix, then re-run the same probe as a regression test. A clean scan is evidence about the probes you ran, never proof of safety — say which probes ran.

## Staged self-audit pipeline (Sapper/DeepZero study, 28 Dec)
For authorised self-audit of the user's own repos only (Fluid,
Lille, TALA class), shape the run as stages: cheap deterministic
filters first (static analysis, semgrep-class rules, dependency
and secret scans), survivors evaluated by the model, parallel
and resumable stages, one HTML/markdown report with reproduced
cases. A small swarm of roles (scope-keeper, hunter, verifier,
reporter) beats one generalist pass; the verifier never verifies
its own finding. Benchmark percentages in launch posts are
marketing until reproduced on your own fixtures — study the
architecture, adopt nothing unaudited, and never point any of it
at third-party targets without written authorisation.

## Reverse-engineering skill bound (28 Dec)
APK/frontend/firmware reverse-engineering method is authorised
self-audit only: own apps, own code, or written permission,
with the path/tool-choice discipline studied as craft. Never
third-party targets, never licence or paywall circumvention,
never credential extraction. Audit any such skill pack before
use; method in, unauthorised targets out.
