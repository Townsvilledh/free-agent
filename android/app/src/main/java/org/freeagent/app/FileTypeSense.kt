package org.freeagent.app

/**
 * FILE-TYPE CLASSIFIER (1.0.76, extended 1.0.83, R15) — pure logic
 * mirroring free_agent/filetype.py. Type comes from content
 * (magic bytes), never the extension. Mismatch or executable
 * content quarantines; archive entries are scanned for path
 * traversal before extraction. Local only: no file content
 * leaves the phone to be identified.
 */
object FileTypeSense {
    data class Verdict(val type: String, val family: String,
        val claimed: String?, val mismatch: Boolean,
        val quarantine: Boolean, val reason: String,
        val polyglot: Boolean = false)

    private val EXT_TYPE = mapOf(
        "png" to "png", "jpg" to "jpeg", "jpeg" to "jpeg",
        "gif" to "gif", "webp" to "webp", "pdf" to "pdf",
        "zip" to "zip", "apk" to "zip", "jar" to "zip",
        "docx" to "zip", "xlsx" to "zip", "pptx" to "zip",
        "epub" to "zip", "gz" to "gzip", "tgz" to "gzip",
        "bz2" to "bzip2", "xz" to "xz", "7z" to "7z",
        "rar" to "rar", "mp3" to "mp3", "ogg" to "ogg",
        "flac" to "flac", "wav" to "wav", "mp4" to "mp4-family",
        "mov" to "mp4-family", "m4a" to "mp4-family",
        "db" to "sqlite", "sqlite" to "sqlite",
        "exe" to "pe-executable", "dll" to "pe-executable",
        "so" to "elf", "bin" to "elf", "wasm" to "wasm",
        "dex" to "dex", "class" to "java-class",
        "zst" to "zstd", "tar" to "tar", "avif" to "avif",
        "heic" to "heic", "heif" to "heic")
    private val TEXT_EXTS = setOf("txt", "md", "csv", "json",
        "xml", "yaml", "yml", "log", "py", "kt", "js", "html",
        "css", "sh")

    private fun starts(d: ByteArray, vararg m: Int): Boolean =
        d.size >= m.size && m.indices.all { d[it] == m[it].toByte() }
    private fun ascii(d: ByteArray, s: String): Boolean =
        starts(d, *s.map { it.code }.toIntArray())

    fun sniff(d: ByteArray): Pair<String, String> {
        if (d.isEmpty()) return "empty" to "empty"
        if (d.size >= 12 && String(d, 4, 4, Charsets.US_ASCII) == "ftyp") {
            return when (String(d, 8, 4, Charsets.US_ASCII)) {
                "avif", "avis" -> "avif" to "image"
                "heic", "heix", "mif1", "msf1" -> "heic" to "image"
                else -> "mp4-family" to "video"
            }
        }
        if (d.size > 262 && String(d, 257, 5, Charsets.US_ASCII) == "ustar")
            return "tar" to "archive"
        if (ascii(d, "RIFF") && d.size >= 12) {
            return when (String(d, 8, 4, Charsets.US_ASCII)) {
                "WEBP" -> "webp" to "image"
                "WAVE" -> "wav" to "audio"
                else -> "riff" to "media"
            }
        }
        return when {
            starts(d, 0x89, 0x50, 0x4E, 0x47) -> "png" to "image"
            starts(d, 0xFF, 0xD8, 0xFF) -> "jpeg" to "image"
            ascii(d, "GIF8") -> "gif" to "image"
            ascii(d, "%PDF-") -> "pdf" to "document"
            starts(d, 0x50, 0x4B, 0x03, 0x04) ||
                starts(d, 0x50, 0x4B, 0x05, 0x06) -> "zip" to "archive"
            starts(d, 0x1F, 0x8B) -> "gzip" to "archive"
            ascii(d, "BZh") -> "bzip2" to "archive"
            starts(d, 0xFD, 0x37, 0x7A, 0x58, 0x5A, 0x00) -> "xz" to "archive"
            starts(d, 0x37, 0x7A, 0xBC, 0xAF, 0x27, 0x1C) -> "7z" to "archive"
            ascii(d, "Rar!") -> "rar" to "archive"
            starts(d, 0x7F, 0x45, 0x4C, 0x46) -> "elf" to "executable"
            ascii(d, "MZ") -> "pe-executable" to "executable"
            ascii(d, "ID3") || starts(d, 0xFF, 0xFB) -> "mp3" to "audio"
            ascii(d, "OggS") -> "ogg" to "audio"
            ascii(d, "fLaC") -> "flac" to "audio"
            ascii(d, "SQLite format 3") -> "sqlite" to "database"
            starts(d, 0x00, 0x61, 0x73, 0x6D) -> "wasm" to "executable"
            ascii(d, "dex\n") -> "dex" to "executable"
            starts(d, 0xCA, 0xFE, 0xBA, 0xBE) ->
                "java-class" to "executable"
            starts(d, 0x28, 0xB5, 0x2F, 0xFD) -> "zstd" to "archive"
            else -> {
                val sample = d.take(8192).toByteArray()
                if (sample.none { it == 0.toByte() }) {
                    try {
                        Charsets.UTF_8.newDecoder()
                            .decode(java.nio.ByteBuffer.wrap(sample))
                        "text" to "text"
                    } catch (e: Exception) { "unknown" to "unknown" }
                } else "unknown" to "unknown"
            }
        }
    }

    fun classify(name: String, d: ByteArray): Verdict {
        val (type, family) = sniff(d)
        val ext = name.substringAfterLast('.', "").lowercase()
        val claimed = EXT_TYPE[ext]
            ?: if (ext in TEXT_EXTS) "text" else null
        val mismatch = claimed != null && type != "unknown" &&
            type != "empty" && claimed != type
        val tail = if (d.size > 8) d.copyOfRange(8, d.size)
            else ByteArray(0)
        fun contains(hay: ByteArray, needle: ByteArray): Boolean {
            if (needle.isEmpty() || hay.size < needle.size)
                return false
            outer@ for (i in 0..hay.size - needle.size) {
                for (j in needle.indices)
                    if (hay[i + j] != needle[j]) continue@outer
                return true
            }
            return false
        }
        val polyglot = family !in setOf("archive", "executable",
            "unknown", "empty") &&
            (contains(tail, byteArrayOf(0x50, 0x4B, 0x03, 0x04)) ||
             contains(tail, byteArrayOf(0x7F, 0x45, 0x4C, 0x46)))
        val quarantine = mismatch || family == "executable" ||
            polyglot
        val reason = when {
            family == "executable" ->
                "content is an executable ($type); quarantined"
            polyglot ->
                "content is $type with an embedded archive/" +
                "executable signature (polyglot); quarantined"
            mismatch ->
                "extension claims $claimed but content is $type; quarantined"
            type == "unknown" ->
                "content type not recognised; treat as untrusted binary"
            else -> "content verified as $type"
        }
        return Verdict(type, family, claimed, mismatch,
            quarantine, reason, polyglot)
    }

    /** Archive entry names refused before extraction. */
    fun refusedEntries(names: List<String>): List<String> =
        names.filter { n ->
            n.startsWith("/") || n.startsWith("\\") ||
                n.replace('\\', '/').split('/').contains("..") ||
                (n.length > 1 && n[1] == ':')
        }
}
