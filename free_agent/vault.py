"""Encrypted-at-rest vault for ALL secrets (API keys, OAuth tokens).

Format v2 (quantum-hardening build, 2026-12-09): AES-256-GCM
(`cryptography`'s AESGCM), one JSON envelope per file:

    {"format":"LILLEVAULT","version":2,"nonce":<b64>,"ciphertext":<b64>}

Why the move off Fernet (format v1): Fernet is AES-128-CBC.
Symmetric ciphers are only weakened, not broken, by Grover's
algorithm — but the weakening halves the effective key length,
so AES-128 degrades to roughly 64-bit post-quantum strength
while AES-256 keeps roughly 128-bit. CNSA 2.0 mandates AES-256
for exactly this reason. The vault holds long-lived secrets
(OAuth tokens, own API keys), which are precisely the material
a harvest-now-decrypt-later adversary profits from, so the
vault is the one place in the core where the symmetric
strength is worth raising TODAY rather than at migration time.

Key compatibility: a Fernet key IS 32 random bytes,
url-safe-base64-encoded. The v2 AES key is those same 32 bytes
decoded — so an existing FREEAGENT_VAULT_KEY value or key file
keeps working unchanged, no key rotation, no user step.

Reads accept BOTH formats: a v2 envelope decrypts with AESGCM;
anything else is tried as a legacy Fernet token. Writes are
always v2, and because every mutation rewrites the whole file,
a legacy vault migrates itself on its first write — no separate
migration command, no window where two formats are written.

- The vault key comes from FREEAGENT_VAULT_KEY or a key file
  next to the vault, created with 0600 perms. NEVER commit
  either file.
- If `cryptography` is missing, Vault refuses to store secrets
  rather than silently writing plaintext — except in an
  explicitly-named INSECURE stub mode used only by unit tests
  (flag is loud, file header says so).
"""
import base64, json, os

FORMAT = "LILLEVAULT"
FORMAT_VERSION = 2
_AAD = b"LILLEVAULTv2"  # binds ciphertext to this format/version


class VaultUnavailable(RuntimeError):
    pass


def _crypto():
    try:
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return Fernet, AESGCM
    except ImportError as e:
        raise VaultUnavailable(
            "cryptography not installed — run: pip install -r requirements.txt") from e


def _key_bytes(key):
    """The 32 raw key bytes behind a Fernet-shaped key value
    (url-safe base64 of 32 bytes). Accepts str or bytes."""
    raw = key.encode() if isinstance(key, str) else key
    return base64.urlsafe_b64decode(raw.strip())


class Vault:
    def __init__(self, path, key=None, insecure_stub=False):
        self.path = str(path)
        self.insecure_stub = insecure_stub
        if insecure_stub:
            self._f = None
            self._gcm = None
            return
        Fernet, AESGCM = _crypto()
        key = key or os.environ.get("FREEAGENT_VAULT_KEY")
        if not key:
            keyfile = self.path + ".key"
            if os.path.exists(keyfile):
                with open(keyfile, "rb") as fh:
                    key = fh.read().strip()
            else:
                key = Fernet.generate_key()
                fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(key)
        self._f = Fernet(key if isinstance(key, bytes) else key.encode())
        self._gcm = AESGCM(_key_bytes(key))

    # ---- format detection / decryption ----

    def _decrypt_any(self, raw):
        """Decrypt a vault file body of either format. The v2
        envelope is JSON with our format marker; a legacy Fernet
        token is not JSON, so detection cannot misfire."""
        try:
            env = json.loads(raw.decode())
        except (ValueError, UnicodeDecodeError):
            env = None
        if isinstance(env, dict) and env.get("format") == FORMAT:
            if env.get("version") != FORMAT_VERSION:
                raise VaultUnavailable(
                    f"unsupported vault format version: {env.get('version')!r}")
            nonce = base64.b64decode(env["nonce"])
            ct = base64.b64decode(env["ciphertext"])
            return self._gcm.decrypt(nonce, ct, _AAD)
        return self._f.decrypt(raw)  # legacy v1 (Fernet / AES-128)

    def _encrypt_v2(self, payload):
        nonce = os.urandom(12)
        ct = self._gcm.encrypt(nonce, payload, _AAD)
        env = {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ct).decode(),
        }
        return json.dumps(env).encode()

    # ---- storage ----

    def _load_raw(self):
        if not os.path.exists(self.path):
            return {}
        with open(self.path, "rb") as fh:
            raw = fh.read()
        if self.insecure_stub:
            return json.loads(raw.decode())
        return json.loads(self._decrypt_any(raw).decode())

    def _save_raw(self, data):
        payload = json.dumps(data).encode()
        blob = payload if self.insecure_stub else self._encrypt_v2(payload)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, self.path)
        os.chmod(self.path, 0o600)

    def set(self, name, value):
        d = self._load_raw(); d[name] = value; self._save_raw(d)

    def get(self, name, default=None):
        return self._load_raw().get(name, default)

    def delete(self, name):
        d = self._load_raw(); d.pop(name, None); self._save_raw(d)

    def names(self):
        """Names only — values are never listed/logged."""
        return sorted(self._load_raw().keys())
