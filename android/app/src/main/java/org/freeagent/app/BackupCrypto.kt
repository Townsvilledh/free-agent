package org.freeagent.app

import org.json.JSONObject
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

/**
 * Backup encryption (v0.11, BACKUP.md) — the pure crypto
 * component: no Android, no I/O, pinned by JVM tests. The glue
 * (BackupManager) collects the payload and stores the blob;
 * every format and key decision lives here.
 *
 * THE KEY IS THE FLUID WALLET. In signature mode the AES-256
 * key is SHA-256 over the wallet's `personal_sign` signature
 * of one fixed, versioned message ([SIGN_MESSAGE]), requested
 * over the existing WalletConnect session. The signature and
 * the derived key are never logged and never persisted — the
 * key lives in memory only while backup work runs, and the
 * encrypted blob is the only thing ever stored.
 *
 * Signature mode is only enabled after a determinism check:
 * the wallet signs the same message twice and the derived
 * keys must be identical ([sameKey]). Fluid's signing is
 * deterministic; if a wallet ever fails the check, backup
 * falls back to passphrase mode (PBKDF2-HMAC-SHA256, random
 * salt carried in the envelope) with the same payload format.
 *
 * Blob format — one JSON envelope:
 * {"format":"LILLEBAK","version":1|2,"mode":"signature"|"passphrase",
 *  "salt":<b64, passphrase mode only>,"iv":<b64>,
 *  "ciphertext":<b64>,"createdAt":<ms>,"username":"<fluid name>"}
 * Encryption is AES-256-GCM (authenticated): a wrong key or a
 * tampered blob fails decryption outright — there is no
 * partial or silent restore. The username sits in the clear
 * header on purpose: a Fluid name is public registry data,
 * and it lets the restore screen say whose backup a file is
 * before asking for a signature.
 *
 * Version 2 (quantum-hardening build, 2026-12-09) binds the
 * clear header INTO the authentication: mode, username,
 * createdAt and salt are fed to GCM as additional
 * authenticated data, so a header field can no longer be
 * swapped between blobs (or a blob's mode flipped) without
 * decryption failing. AES-256 was already the cipher — Grover
 * only halves symmetric strength, so 256-bit keys keep
 * ~128-bit post-quantum strength; what v2 adds is integrity
 * of the metadata an attacker CAN see and carry away with a
 * harvested blob. Version 1 blobs stay readable forever;
 * writes are always v2.
 */
object BackupCrypto {

    const val FORMAT = "LILLEBAK"
    /** Legacy envelope version: header NOT authenticated. Read-only. */
    const val FORMAT_VERSION = 1
    /** Current envelope version: header bound as GCM AAD. All writes. */
    const val CURRENT_VERSION = 2
    const val MODE_SIGNATURE = "signature"
    const val MODE_PASSPHRASE = "passphrase"

    /** The exact message the wallet signs for backup. Fixed
     *  forever for format v1: changing a single character
     *  changes the key and orphans every existing backup. */
    const val SIGN_MESSAGE =
        "Lille backup key v1\n\n" +
            "Sign this message to create the key that locks your Lille backup. " +
            "This signature never moves funds and is never shared — Lille uses " +
            "it only to encrypt and decrypt your own backup on this device."

    const val PASSPHRASE_ITERATIONS = 210_000
    private const val SALT_BYTES = 16
    private const val IV_BYTES = 12
    private const val KEY_BITS = 256
    private const val GCM_TAG_BITS = 128

    // ---- key derivation ----

    /** SHA-256 over the UTF-8 bytes of the signature string
     *  exactly as the wallet returned it (hex, "0x…"). */
    fun keyFromSignature(signature: String): ByteArray =
        MessageDigest.getInstance("SHA-256")
            .digest(signature.trim().toByteArray(Charsets.UTF_8))

    /** The determinism check: two signatures of the same
     *  message must derive the same key. Constant-time
     *  comparison — this is a key, treat it like one. */
    fun sameKey(signatureA: String, signatureB: String): Boolean =
        MessageDigest.isEqual(keyFromSignature(signatureA), keyFromSignature(signatureB))

    fun newSalt(): ByteArray = ByteArray(SALT_BYTES).also { SecureRandom().nextBytes(it) }

    /** PBKDF2-HMAC-SHA256 — the passphrase-mode KDF. */
    fun keyFromPassphrase(passphrase: String, salt: ByteArray): ByteArray {
        val spec = PBEKeySpec(
            passphrase.toCharArray(), salt, PASSPHRASE_ITERATIONS, KEY_BITS
        )
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
            .generateSecret(spec).encoded
    }

    // ---- envelope ----

    fun isBackupBlob(text: String?): Boolean = parseEnvelope(text) != null

    /** The parsed envelope header, or null when the text is
     *  not a Lille backup blob. Does NOT decrypt anything. */
    fun parseEnvelope(text: String?): JSONObject? {
        if (text.isNullOrBlank()) return null
        return try {
            val root = JSONObject(text)
            if (root.optString("format") != FORMAT) return null
            val version = root.optInt("version")
            if (version != FORMAT_VERSION && version != CURRENT_VERSION) return null
            val mode = root.optString("mode")
            if (mode != MODE_SIGNATURE && mode != MODE_PASSPHRASE) return null
            if (root.optString("iv").isEmpty()) return null
            if (root.optString("ciphertext").isEmpty()) return null
            if (mode == MODE_PASSPHRASE && root.optString("salt").isEmpty()) return null
            root
        } catch (e: Exception) {
            null
        }
    }

    /** The v2 authenticated header: every cleartext field that
     *  steers interpretation of the blob, in a fixed order.
     *  Built from exactly the strings/values the envelope
     *  carries, so decrypt rebuilds it from the parsed blob
     *  and any edit breaks the GCM tag. */
    private fun headerAad(
        mode: String,
        username: String,
        createdAt: Long,
        saltB64: String
    ): ByteArray =
        "LILLEBAK/2\n$mode\n$username\n$createdAt\n$saltB64"
            .toByteArray(Charsets.UTF_8)

    fun encrypt(
        key: ByteArray,
        plaintext: ByteArray,
        mode: String,
        username: String,
        salt: ByteArray?,
        createdAt: Long
    ): String {
        val enc = Base64.getEncoder()
        val saltB64 = salt?.let { enc.encodeToString(it) } ?: ""
        val iv = ByteArray(IV_BYTES).also { SecureRandom().nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(
            Cipher.ENCRYPT_MODE,
            SecretKeySpec(key, "AES"),
            GCMParameterSpec(GCM_TAG_BITS, iv)
        )
        cipher.updateAAD(headerAad(mode, username, createdAt, saltB64))
        val ct = cipher.doFinal(plaintext)
        val root = JSONObject()
            .put("format", FORMAT)
            .put("version", CURRENT_VERSION)
            .put("mode", mode)
            .put("iv", enc.encodeToString(iv))
            .put("ciphertext", enc.encodeToString(ct))
            .put("createdAt", createdAt)
            .put("username", username)
        if (salt != null) root.put("salt", saltB64)
        return root.toString()
    }

    /** Decrypt a blob with an already-derived key. Null on
     *  ANY failure — wrong key, tampered bytes, bad format —
     *  by design: GCM authentication makes failure total. */
    fun decrypt(key: ByteArray, blobText: String): ByteArray? {
        val root = parseEnvelope(blobText) ?: return null
        return try {
            val dec = Base64.getDecoder()
            val iv = dec.decode(root.getString("iv"))
            val ct = dec.decode(root.getString("ciphertext"))
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(
                Cipher.DECRYPT_MODE,
                SecretKeySpec(key, "AES"),
                GCMParameterSpec(GCM_TAG_BITS, iv)
            )
            if (root.optInt("version") == CURRENT_VERSION) {
                cipher.updateAAD(
                    headerAad(
                        root.getString("mode"),
                        root.optString("username"),
                        root.optLong("createdAt"),
                        root.optString("salt")
                    )
                )
            }
            cipher.doFinal(ct)
        } catch (e: Exception) {
            null
        }
    }

    /** Passphrase-mode convenience: pull the salt out of the
     *  envelope and derive. Null when the blob is not a
     *  passphrase blob or decryption fails. */
    fun decryptWithPassphrase(passphrase: String, blobText: String): ByteArray? {
        val root = parseEnvelope(blobText) ?: return null
        if (root.optString("mode") != MODE_PASSPHRASE) return null
        val salt = try {
            Base64.getDecoder().decode(root.getString("salt"))
        } catch (e: Exception) {
            return null
        }
        return decrypt(keyFromPassphrase(passphrase, salt), blobText)
    }

    fun modeOf(blobText: String): String? =
        parseEnvelope(blobText)?.optString("mode")?.takeIf { it.isNotEmpty() }

    fun usernameOf(blobText: String): String? =
        parseEnvelope(blobText)?.optString("username")?.takeIf { it.isNotEmpty() }
}
