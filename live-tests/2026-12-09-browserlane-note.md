# Browser-lane load patience — 2026-12-09

Born of Ethuram's two tasks the same morning: the Fluid Lightning
walkthrough video died because every `browser_open` of Fluid's own
domains timed out, and the X test-account task never saw a signup
form. Diagnosis was evidence-first, reproduced outside the engine
(curl timing) and inside it (her browse.mjs driver driven directly):

- The egress path is slow per connection: TLS handshake through
  the proxy measured 3.6–14.2s (curl), TTFB 8.6–20.5s, ~31s via
  her relay on one sample. The sites are up (all 200s); a cold
  page load simply takes tens of seconds.
- Her driver's `Page.navigate` rode the CDP default 30s timeout —
  shorter than a normal cold load here — so the open died at the
  driver level before Chrome committed (reproduced exactly:
  "CDP timeout: Page.navigate" at 30006ms). The Python retry hit
  the same cap.
- Chrome itself lands on chrome-error (ERR_TIMED_OUT) at ~60s on
  a cold main-frame load, and the open returned that error page
  immediately (it carries elements/text, so the shell-wait did
  not apply); the only retry was the http→https special case.
  Measured: a paced re-open lands the page (dpdns.org 28s after a
  first attempt, 5s warm).
- X signup is a different wall, named not fixed: across two
  profiles and repeated warm opens, X's app bundles
  (abs.twimg.com) ERR_TIMED_OUT and the Cloudflare
  challenge-platform script aborts (ERR_ABORTED); the form never
  renders. That is the known x.com edge wall from this VM's
  egress compounded by the slow path — not a machinery defect
  this fix can remove. Signup from this host lane is a named
  limit until the egress or the lane changes.

Fix (structural, no version bump — rides the next build, row-63
precedent):
- browse.mjs `open`: navigate budget 120s; a chrome-error landing
  is re-navigated with pacing (8s, 16s), 3 attempts total, before
  the error state is returned to the caller's honest reporting.
- capture.mjs `goto`: same 120s navigate budget (identical cap on
  the sibling capture path).
- browsertools.py `_rpc`: the open action's Python-side budget is
  480s so it no longer kills a legitimate long open; other
  actions keep 120s.

Verified live with the fixed driver on a fresh profile:
fluidwallet.dpdns.org opened in 55.3s — first attempt
ERR_TIMED_OUT, paced retry landed the real page (title, 914
chars, 8 elements). Previously this exact open died at 30s.

Pinned: tests/test_browsertools.py OpenTimeoutTests (3: open gets
480, others keep 120, explicit timeout wins). The JS behaviour is
pinned by the live verification above and the re-run tasks.
