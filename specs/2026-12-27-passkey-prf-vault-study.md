# Passkey PRF vault / signing — study spec (27 Dec 2026)

Source lead: X @BangDropID 27 Dec 2026 — mera by Category Labs
(github.com/category-labs/mera), a TypeScript library that derives
accounts on any chain from a passkey. Findings:
~/workspace/research_notes/x-leads-2026-12-27-eeakkzdtv2-bangdrop.md.
This spec is a **study** for Lille's companion wallet and Fluid
onboarding research. Nothing is installed, vendored or wired to
funds by this note.

## What mera is (as verified 27 Dec 2026)

- WebAuthn PRF extension: a passkey ceremony returns 32 secret
  bytes, deterministically, from the passkey plus a salt, scoped
  to the relying-party domain. Those bytes seed standard account
  keys (secp256k1 / Ed25519) — ordinary accounts, no smart-account
  contract, no custodian or MPC service in the signing path.
- The same passkey reproduces the same accounts on any device it
  syncs to; an account can also be exported as a standard recovery
  phrase. Primitives include signing sessions, address helpers and
  an encrypted vault format (for secrets that predate the passkey).
- Surfaces: web, Chrome extension, React Native (Android 9+).
  Requires HTTPS (or localhost) and a PRF-capable passkey provider
  (e.g. iCloud Keychain, 1Password, Google Password Manager).
- Status: **preview — API may change before 1.0; internal security
  review only.** That is not production custody material yet, and
  no external audit is claimed.

## Bounds that do not move

- **Fluid is seed-phrase-only, unchanged.** A passkey-derived
  account is a product decision for Ethuram, never autonomous
  adoption. This study does not alter Fluid's creation, recovery
  or naming flows, and no Fluid surface may imply passkey accounts
  exist until he decides otherwise.
- **Dummy keys only.** Any hands-on study uses throwaway passkeys
  and accounts holding nothing, on testnets or unfunded addresses.
  Never main funds, never Ethuram's keys, never a real seed phrase
  into a vault experiment. Companion-wallet caps ($5/tx, $20/day,
  never main funds) are not loosened by anything here.
- **Audit before any use.** Code read end to end (it is small,
  ~1.6k LOC by the project's own account), derivation scheme
  pinned in writing (salt choice, domain scoping, BIP-39 /
  SLIP-0010 paths), and an external-audit or 1.0 status change
  re-checked live before any real-value proposal is even drafted.

## Study questions Lille owes answers to (own words, primary sources)

1. **PRF mechanics:** how the extension derives its 32 bytes, what
   the salt and RP ID each bind, and what breaks if either changes
   (domain migration = different accounts; plan for it or rule it
   out).
2. **Recovery truth table:** passkey lost / provider account lost /
   device lost / phrase exported — who can still move funds in
   each case, and where the single points of failure sit. Compare
   honestly against seed-phrase-only: synced passkeys trade
   "write down twelve words" for trust in the platform account.
3. **Vault format:** how pre-existing secrets are encrypted at
   rest, what unlocks them, and what an attacker with the vault
   file but no passkey can and cannot do.
4. **Signing sessions:** how long derived key material lives in
   app memory, how sessions expire, and the exposure if the host
   app is compromised mid-ceremony (the project's own docs warn
   developers to think critically about app-memory access).
5. **Provider reality:** PRF support across the authenticators
   real users hold, including low-end Android — a route that only
   works on flagship phones is not an onboarding route.
6. **Authority map:** key-authority-audit applied — who can do
   what if the passkey, the provider, or the app is compromised;
   no new authority without a map entry.

## Exit criteria

Study is done when the six answers exist as a graded note with
sources, a dummy-key derivation was reproduced on a test account
and matched across two ceremonies, and the failure table is
written. Only then may a proposal go to Ethuram — as a decision
for him, with preview/internal-review status stated plainly.
Until then: research material, nothing shipped.
