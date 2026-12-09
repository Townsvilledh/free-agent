# Quantum-hardening build — vault AES-256-GCM + backup envelope v2 (2026-12-09)

**Status: BUILT on the Codeberg line; Forgejo CI is the arbiter. No
version bump (the row-63 precedent: an amendment between battery
builds rides the next build at the tip — the round-10 chain is
armed against 1.0.24 / run 9418610 and this build must not take
its slot or its number). NOT staged, NOT published.**

## Why

Ethuram's task of 2026-12-09: thorough research on the quantum
threat as it applies to Lille (Bitcoin Design quantum-ready
wallet guide, PRs #1255/#1256; the wider threat — NSA/CISA/ONCD
migration guidance, CNSA 2.0, harvest-now-decrypt-later), then
harden what is real today and design the rest. Full research +
exposure map + design:
`~/workspace/goals/free-agent-open-source-muse-like-autonomous-agent/files/`
(quantum research report + hardening design note).

The audit's one sub-256-bit symmetric primitive was the host
core vault: Fernet = AES-128-CBC. Grover's algorithm only
weakens symmetric ciphers, but it halves effective strength —
AES-128 → ~64-bit post-quantum, AES-256 → ~128-bit. CNSA 2.0
mandates AES-256 for this reason. The vault holds long-lived
secrets (OAuth tokens, the user's own API keys): exactly the
harvest-now-decrypt-later target class. Everything else
symmetric in the app was already AES-256 (device vault,
backup envelope) — the core vault was the outlier.

## What shipped

1. **Vault format v2 — AES-256-GCM** (`free_agent/vault.py`).
   Envelope `{"format":"LILLEVAULT","version":2,"nonce":…,
   "ciphertext":…}`, GCM AAD binds the format/version string.
   Key compatibility is structural: a Fernet key IS 32 random
   bytes url-safe-b64-encoded; v2 uses those same bytes as the
   AES-256 key, so existing `FREEAGENT_VAULT_KEY` values and
   key files work unchanged — no rotation, no user step.
   Reads accept v2 AND legacy Fernet; writes are always v2;
   every mutation rewrites the whole file, so a legacy vault
   migrates itself on first write. Refuse-without-`cryptography`
   and the loud test-only stub are unchanged.
2. **Backup envelope v2 — header authenticated**
   (`BackupCrypto.kt`). LILLEBAK was already AES-256-GCM; v2
   feeds the clear header (mode, username, createdAt, salt) to
   GCM as additional authenticated data, so a harvested blob's
   header can no longer be edited or swapped between blobs
   without decryption failing. v1 blobs stay readable; writes
   are always v2.

## Tests

- New `tests/test_vault_pq.py` — 6 tests: v2 envelope shape +
  round-trip, legacy Fernet file reads with the same key and
  migrates on write (both values survive), tampered v2
  ciphertext fails, wrong key fails, self-created key file
  (0600) round-trips, names/delete on v2. Skips without
  `cryptography`, matching the existing TestVault discipline;
  verified locally in a venv with cryptography 51.0.1.
- `BackupCryptoTest` +2: v2 header tamper (username / mode /
  createdAt) fails completely; a hand-built genuine v1 blob
  still decrypts. JVM suite is CI's arbiter (local Gradle
  cannot download dependencies in this sandbox).

## Honest limits — designed, not built (see the design note)

- **PQ key exchange for route traffic** (X25519MLKEM768):
  the host lane's TLS is Python/OpenSSL 3.0.13 — no ML-KEM
  groups exist to enable; the Android lane inherits whatever
  the OS Conscrypt offers. Nothing to switch on in this code
  today; the design note records the trigger (OpenSSL ≥ 3.5 /
  platform support) and the HNDL reasoning for preferring
  trusted routes for private content (already the privacy law).
- **Companion-wallet key exposure** (SOL pubkey = address;
  EVM/BTC pubkeys revealed at first spend; single static
  addresses): no chain Lille touches supports PQ signatures
  on mainnet today — this is exposure minimisation and
  migration readiness, not a build. The design note specifies
  the per-key exposure inventory (the guide's core transfer)
  and the HD/fresh-address step as future work.
- **Backup key from an ECDSA signature**: signature-mode
  backup confidentiality ultimately rests on the Fluid key's
  secrecy — the same trust as the wallet itself. Passphrase
  mode (PBKDF2 → AES-256) is the PQ-independent path and
  already exists.
