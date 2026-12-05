# Lille 1.0.20 amendment — App Link host + registry source on Cloudflare (2026-12-05)

Follows the 1.0.20 Cloudflare move (commit 83acc4ab). Same versionCode 43 —
no version bump; this rides the next build at the tip.

## What changed

1. **Verified App Link host moves to the hub.** `AndroidManifest.xml`:
   `townsvilledh.github.io` → `bitcoin-or-nothing.pages.dev`,
   pathPrefix `/free-agent/invite` → `/invite`. The `assetlinks.json`
   backing it is already live on the hub
   (`https://bitcoin-or-nothing.pages.dev/.well-known/assetlinks.json`,
   verified 200, application/json, stable cert
   `8C:8E:07:6C…AF:DA:FF:E9`). The repo's `docs/.well-known/assetlinks.json`
   stays in place as the reinstatement fallback — when GitHub Pages
   revives, the old host still verifies.
2. **Registry gains a Cloudflare source.** `FluidGate`:
   `REGISTRY_MIRROR_CLOUDFLARE_PAGES =
   https://fluid-wallet.pages.dev/names.json`, second in
   `REGISTRY_SOURCES` (canonical first, per the pinned invariant).
   The copy was verified live 2026-12-05: byte-identical to the local
   `names.json` (63 names). It refreshes only on Fluid releases while
   the processor publishes to gh-pages every 5 minutes — ordering
   is safe either way: `resolveAcrossSources` never lets a valid body
   lacking a name settle the lookup, so a just-published name is
   still found in a later, fresher source. Mirrored in
   `SelfFacts` (`NAMES_REGISTRY_MIRROR_CLOUDFLARE_PAGES`, in
   `canonicalHosts()`/`canonicalUrls()`) and `free_agent/selffacts.py`
   (`NAMES_REGISTRY_MIRRORS`, first among mirrors).
3. **Test pin:** `FluidGateTest.registrySourcesAreCanonicalThenLiveMirrors`
   now also asserts a `fluid-wallet.pages.dev` source exists.

## Verification

- Python suite in the worktree: **374 tests, OK (skipped=3)**.
- kotlinc half-compile of the changed pure files + closure
  (FluidGate, SelfFacts, WalletGate, Evm, Btc, Sol, Base58, RpcChain,
  Referrals, UpdateCheck + FluidGateTest): **0 errors, FluidGateTest
  31 tests OK**. The manifest change is XML, not compiled here;
  full JVM suite is CI's arbiter once reinstated.
- Grep: no `townsvilledh.github.io` host remains in the manifest or
  the app's distribution/registry URLs (repo docs/.well-known copy
  and live-tests history notes excepted).

## Honest state

- CI cannot run while Actions is disabled (account flag, ticket
  #5103474). No APK built or staged; the round-7 battery cannot run
  against this tip.
- The Fluid app's own registry read is a separate codebase (Fluid
  repo) — its URL still points at the GitHub-backed canonical domain;
  that move belongs to the Fluid build, not this commit.
