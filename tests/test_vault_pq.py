"""Vault format v2 (quantum-hardening build, 2026-12-09).

Pins:
- New writes are the AES-256-GCM envelope (format LILLEVAULT v2),
  never a Fernet token.
- A legacy v1 (Fernet / AES-128) vault file still reads with the
  SAME key material — no rotation, no user step — and migrates
  to v2 on its first write.
- Tampered v2 ciphertext fails loudly (GCM authentication),
  never returns garbage or plaintext.
- A vault written under one key does not open under another.
- The key file the vault creates itself still works across
  reopen (the key-compat path real installs take).

Skips cleanly when `cryptography` is not installed, matching the
existing TestVault discipline; CI installs requirements.txt and
runs the real path.
"""
import base64, json, os, tempfile, unittest

try:
    import cryptography  # noqa: F401
    from cryptography.fernet import Fernet
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False

from free_agent.vault import Vault, FORMAT, FORMAT_VERSION


@unittest.skipUnless(HAVE_CRYPTO, "cryptography not installed")
class TestVaultV2(unittest.TestCase):
    def setUp(self):
        self.key = Fernet.generate_key().decode()

    def _path(self, d):
        return os.path.join(d, "vault.bin")

    def test_new_writes_are_v2_envelope(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            v = Vault(path, key=self.key)
            v.set("GROQ_API_KEY", "test-value")
            raw = open(path, "rb").read()
            env = json.loads(raw.decode())
            self.assertEqual(env["format"], FORMAT)
            self.assertEqual(env["version"], FORMAT_VERSION)
            self.assertIn("nonce", env)
            self.assertIn("ciphertext", env)
            self.assertNotIn(b"test-value", raw)  # encrypted at rest
            self.assertEqual(Vault(path, key=self.key).get("GROQ_API_KEY"),
                             "test-value")

    def test_legacy_fernet_vault_reads_and_migrates_on_write(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            # Write a genuine v1 file the old way: a bare Fernet token.
            legacy = Fernet(self.key.encode()).encrypt(
                json.dumps({"OLD_KEY": "old-value"}).encode())
            with open(path, "wb") as fh:
                fh.write(legacy)
            v = Vault(path, key=self.key)
            self.assertEqual(v.get("OLD_KEY"), "old-value")
            # First mutation rewrites the whole file as v2...
            v.set("NEW_KEY", "new-value")
            env = json.loads(open(path, "rb").read().decode())
            self.assertEqual(env["format"], FORMAT)
            self.assertEqual(env["version"], FORMAT_VERSION)
            # ...and both values survive the migration.
            v2 = Vault(path, key=self.key)
            self.assertEqual(v2.get("OLD_KEY"), "old-value")
            self.assertEqual(v2.get("NEW_KEY"), "new-value")

    def test_tampered_v2_ciphertext_fails(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            Vault(path, key=self.key).set("K", "v")
            env = json.loads(open(path, "rb").read().decode())
            ct = bytearray(base64.b64decode(env["ciphertext"]))
            ct[0] ^= 0x01
            env["ciphertext"] = base64.b64encode(bytes(ct)).decode()
            with open(path, "w") as fh:
                fh.write(json.dumps(env))
            with self.assertRaises(Exception):
                Vault(path, key=self.key).get("K")

    def test_wrong_key_cannot_open_v2(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            Vault(path, key=self.key).set("K", "v")
            other = Fernet.generate_key().decode()
            with self.assertRaises(Exception):
                Vault(path, key=other).get("K")

    def test_self_created_keyfile_roundtrip(self):
        # No key passed, no env: the vault creates its key file
        # (0600) and the SAME file reopens the vault later —
        # the path a real fresh install takes.
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            Vault(path).set("K", "v")
            self.assertTrue(os.path.exists(path + ".key"))
            self.assertEqual(oct(os.stat(path + ".key").st_mode)[-3:], "600")
            self.assertEqual(Vault(path).get("K"), "v")
            env = json.loads(open(path, "rb").read().decode())
            self.assertEqual(env["format"], FORMAT)

    def test_names_and_delete_on_v2(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._path(d)
            v = Vault(path, key=self.key)
            v.set("B_KEY", "1"); v.set("A_KEY", "2")
            self.assertEqual(v.names(), ["A_KEY", "B_KEY"])
            v.delete("A_KEY")
            self.assertEqual(Vault(path, key=self.key).names(), ["B_KEY"])


if __name__ == "__main__":
    unittest.main()
