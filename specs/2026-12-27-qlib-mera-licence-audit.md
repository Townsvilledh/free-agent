# Qlib + mera into Lille — licence audit (27 Dec 2026)

Findings: ~/workspace/research_notes/x-leads-2026-12-27-eeakkzdtv2-bangdrop.md
(X @EeAkkzdtv on Microsoft Qlib; X @BangDropID on mera).
Rule applied: audit-first, licence read per repo, no bulk install,
own-written packs, patterns only. Re-verified by search 27 Dec 2026.

## Microsoft Qlib — github.com/microsoft/qlib

- Licence: **MIT** (repo LICENSE / SPDX). Compatible with Lille's
  AGPL-3.0-or-later code if code were ever taken, with MIT notice
  retained. **No code, data or dependency taken** — the slice is
  the research discipline pattern only, own words.
- Caveats recorded: research platform, no live trading/broker;
  official dataset disabled, bundled data stale (2020 vintage in
  findings) — data is the researcher's problem, and any dataset's
  own terms (e.g. Yahoo Finance bars) are separate from the MIT
  code licence. PyPI name is `pyqlib`; the `qlib` PyPI package is
  an unrelated abandoned project — a supply-chain trap if anyone
  ever installs by name.
- Landed: skills/quant-research-discipline (walk-forward,
  leakage checks, never live trade, backtest never a profit
  promise). RD-Agent factor-mining noted inside as a
  multiple-testing risk, not adopted.

## mera — github.com/category-labs/mera

- Licence: **Apache-2.0 OR MIT, at the licensee's option**
  (LICENSE-APACHE + LICENSE-MIT in repo). Either arm is compatible
  with AGPL-3.0-or-later (Apache-2.0 is one-way compatible into
  GPLv3/AGPLv3; MIT likewise), notices retained if code were ever
  taken. **No code taken, nothing installed.**
- Caveats recorded: preview, API may change before 1.0; internal
  security review only, no external audit claimed. Licence
  cleanliness does not make it production custody material.
- Landed: specs/2026-12-27-passkey-prf-vault-study.md — study
  only, dummy keys, companion wallet / onboarding research;
  Fluid seed-phrase-only unchanged, passkey accounts remain
  Ethuram's product decision.

## Left to parent

New files only; no existing pack, test or Android mirror touched.
Pack count, BuiltinSkills.kt mirror, SelfFacts and any count
strings are the parent's to reconcile at commit. Not committed
by this slice.
