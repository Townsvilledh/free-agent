"""File-type classifier (1.0.76, extended 1.0.83, inventory R15) — own-written
magic-byte identification, mirroring FileTypeSense.kt.

Never trust an extension: type comes from content. A mismatch
between claimed extension and sniffed content quarantines the
file (named plainly, never opened/routed as the claimed type).
Archives are scanned before extraction; path-traversal and
absolute entries are refused. Classification is local only —
no file content leaves the device to be identified.
"""
import zipfile, io

# (prefix bytes, type, family) — longest/most specific first.
_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png", "image"),
    (b"\xff\xd8\xff", "jpeg", "image"),
    (b"GIF87a", "gif", "image"), (b"GIF89a", "gif", "image"),
    (b"RIFF", "riff", "media"),  # refined below (webp/wav)
    (b"%PDF-", "pdf", "document"),
    (b"PK\x03\x04", "zip", "archive"),
    (b"PK\x05\x06", "zip", "archive"),
    (b"\x1f\x8b", "gzip", "archive"),
    (b"BZh", "bzip2", "archive"),
    (b"\xfd7zXZ\x00", "xz", "archive"),
    (b"7z\xbc\xaf\x27\x1c", "7z", "archive"),
    (b"Rar!\x1a\x07", "rar", "archive"),
    (b"\x7fELF", "elf", "executable"),
    (b"MZ", "pe-executable", "executable"),
    (b"\xfe\xed\xfa\xce", "mach-o", "executable"),
    (b"\xfe\xed\xfa\xcf", "mach-o", "executable"),
    (b"\xcf\xfa\xed\xfe", "mach-o", "executable"),
    (b"ID3", "mp3", "audio"), (b"\xff\xfb", "mp3", "audio"),
    (b"OggS", "ogg", "audio"),
    (b"fLaC", "flac", "audio"),
    (b"\x00\x00\x00", "mp4-family", "video"),  # ftyp refined below
    (b"SQLite format 3\x00", "sqlite", "database"),
    (b"\x00asm", "wasm", "executable"),
    (b"dex\n", "dex", "executable"),
    (b"\xca\xfe\xba\xbe", "java-class", "executable"),
    (b"\x28\xb5\x2f\xfd", "zstd", "archive"),
]
_EXT_TYPE = {
    "png": "png", "jpg": "jpeg", "jpeg": "jpeg", "gif": "gif",
    "webp": "webp", "pdf": "pdf", "zip": "zip", "apk": "zip",
    "jar": "zip", "docx": "zip", "xlsx": "zip", "pptx": "zip",
    "epub": "zip", "gz": "gzip", "tgz": "gzip", "bz2": "bzip2",
    "xz": "xz", "7z": "7z", "rar": "rar", "mp3": "mp3",
    "ogg": "ogg", "flac": "flac", "wav": "wav", "mp4": "mp4-family",
    "mov": "mp4-family", "m4a": "mp4-family", "db": "sqlite",
    "sqlite": "sqlite", "exe": "pe-executable", "dll": "pe-executable",
    "so": "elf", "bin": "elf", "wasm": "wasm",
    "dex": "dex", "class": "java-class", "zst": "zstd",
    "tar": "tar", "avif": "avif", "heic": "heic",
    "heif": "heic",
}
_TEXT_EXTS = {"txt", "md", "csv", "json", "xml", "yaml", "yml",
              "log", "py", "kt", "js", "html", "css", "sh"}

def sniff(data: bytes):
    """(type, family) from content alone; ('text','text') for
    decodable NUL-free UTF-8, ('unknown','unknown') otherwise."""
    if not data:
        return ("empty", "empty")
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"avif", b"avis"):
            return ("avif", "image")
        if brand in (b"heic", b"heix", b"mif1", b"msf1"):
            return ("heic", "image")
        return ("mp4-family", "video")
    if len(data) > 262 and data[257:262] == b"ustar":
        return ("tar", "archive")
    if data[:4] == b"RIFF" and len(data) >= 12:
        tag = data[8:12]
        if tag == b"WEBP":
            return ("webp", "image")
        if tag == b"WAVE":
            return ("wav", "audio")
        return ("riff", "media")
    for magic, typ, fam in _MAGIC:
        if data.startswith(magic):
            return (typ, fam)
    sample = data[:8192]
    if b"\x00" not in sample:
        try:
            sample.decode("utf-8")
            return ("text", "text")
        except UnicodeDecodeError:
            pass
    return ("unknown", "unknown")

def classify(name: str, data: bytes) -> dict:
    """Verdict: sniffed type, claimed type, mismatch quarantine.
    Executables are always quarantined whatever the name."""
    typ, fam = sniff(data)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    claimed = _EXT_TYPE.get(ext, "text" if ext in _TEXT_EXTS else None)
    mismatch = bool(claimed and typ not in ("unknown", "empty")
                    and claimed != typ)
    polyglot = (fam not in ("archive", "executable", "unknown",
                            "empty")
                and (b"PK\x03\x04" in data[8:]
                     or b"\x7fELF" in data[8:]))
    quarantine = mismatch or fam == "executable" or polyglot
    if fam == "executable":
        reason = f"content is an executable ({typ}); quarantined, never opened as {ext or 'a document'}"
    elif polyglot:
        reason = (f"content is {typ} with an embedded archive/"
                  "executable signature (polyglot); quarantined")
    elif mismatch:
        reason = f"extension claims {claimed} but content is {typ}; quarantined"
    elif typ == "unknown":
        reason = "content type not recognised; treat as untrusted binary"
    else:
        reason = f"content verified as {typ}"
    return {"name": name, "type": typ, "family": fam,
            "claimed": claimed, "mismatch": mismatch,
            "polyglot": polyglot,
            "quarantine": quarantine, "reason": reason}

def scan_archive(data: bytes) -> dict:
    """Zip-family scan before any extraction: refuse traversal,
    absolute paths, drive letters and symlink entries."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        return {"ok": False, "reason": "not a readable zip archive",
                "entries": [], "refused": []}
    refused, entries = [], []
    for info in zf.infolist():
        n = info.filename
        entries.append(n)
        mode = (info.external_attr >> 16) & 0o170000
        if (n.startswith("/") or n.startswith("\\")
                or ".." in n.replace("\\", "/").split("/")
                or (len(n) > 1 and n[1] == ":")
                or mode == 0o120000):
            refused.append(n)
    return {"ok": not refused, "entries": entries,
            "refused": refused,
            "reason": ("refused unsafe entries: " + ", ".join(refused))
                      if refused else "archive entries safe to extract"}
