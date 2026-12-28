"""On-device mini-agent / Private mode (v1.0.52 spike)
— pure logic mirroring PrivateMode.kt.

Spike verdict (evidence in live-tests note): the model
fits the A12 on paper (Qwen2.5-0.5B Q4 ~400 MB download,
~700 MB resident with KV cache on a 4 GB phone), but no
native inference engine can ship in this build: neither
the Forgejo CI image nor the local SDK carries the NDK,
the 10-minute hosted job cap cannot absorb an NDK +
llama.cpp/whisper.cpp build for two ABIs, and vendoring
prebuilt .so files would break the pinned/no-remote-code
law. So 1.0.52 ships the plumbing — catalogue, RAM/
storage/metered gates, deletable download manager,
Private-mode routing (T0-only, escalation only with
exact-payload consent, never a gate on ordinary chat) —
and names the engine as the remainder. Nothing here
claims a local model answered when none did.
"""

# Model catalogue (v1.0.58): official HuggingFace
# GGUF files at pinned revisions; SHA-256 verified
# by streamed download hash on host 2026-12-15
# (all three matched the LFS oid exactly).
# Empty sha256 = not offered.
MODELS = [
    {"id": "smollm2-360m-q8", "label": "SmolLM2 360M",
     "bytes": 386404992, "ram_mb": 650,
     "min_ram_gb": 3,
     "url": "https://huggingface.co/HuggingFaceTB/"
            "SmolLM2-360M-Instruct-GGUF/resolve/"
            "593b5a2e04c8f3e4ee880263f93e0bd2901ad47f/"
            "smollm2-360m-instruct-q8_0.gguf",
     "sha256": "48ab3034d0dd401fbc721eb1df3217902"
               "fee7dab9078992d66431f09b7750201"},
    {"id": "qwen2.5-0.5b-q4", "label": "Qwen2.5 0.5B",
     "bytes": 491400032, "ram_mb": 800,
     "min_ram_gb": 4,
     "url": "https://huggingface.co/Qwen/"
            "Qwen2.5-0.5B-Instruct-GGUF/resolve/"
            "9217f5db79a29953eb74d5343926648285ec7e67/"
            "qwen2.5-0.5b-instruct-q4_k_m.gguf",
     "sha256": "74a4da8c9fdbcd15bd1f6d01d621410d31"
               "c6fc00986f5eb687824e7b93d7a9db"},
    {"id": "qwen2.5-1.5b-q4", "label": "Qwen2.5 1.5B",
     "bytes": 1117320736, "ram_mb": 1700,
     "min_ram_gb": 6,
     "url": "https://huggingface.co/Qwen/"
            "Qwen2.5-1.5B-Instruct-GGUF/resolve/"
            "91cad51170dc346986eccefdc2dd33a9da36ead9/"
            "qwen2.5-1.5b-instruct-q4_k_m.gguf",
     "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1"
               "af16c30d7a74ee38970e434e9407e"},
]

ENGINE_SHIPPED = False
# Pinned engine sources (both MIT, ggml-org), built
# from source in the dispatch-proven native lane.
LLAMA_COMMIT = "6db3c5787faacdde60a9701c62ee6f317bb6f673"
WHISPER_COMMIT = "c331e9ca30b539cb5104150cabd654b6d6cd011c"
ENGINE_NOTE = (
    "The on-device engine is not in this build yet. "
    "The native build lane is dispatch-proven (run "
    "9696023 green in the 10-minute cap, pinned NDK "
    "26.3.11579264, probe built arm64-v8a + "
    "armeabi-v7a); llama.cpp and whisper.cpp source "
    "is pinned by exact commit (both MIT), built "
    "green both ABIs (run 9701564) and measured "
    "stripped per ABI. The engine is a per-ABI "
    "download pack (arm64 first, consent/space/"
    "metered gated, SHA-256 verified, deletable), "
    "never in the APK; JNI inference glue loads "
    "llama/whisper "
    "from the pack by symbol, phone-unproven. "
    "Private mode currently routes private "
    "content only to zero-retention own-key routes or "
    "keeps it on the phone, and says so. No model is "
    "bundled; downloads are optional and deletable.")


def fit(model, ram_gb, free_bytes):
    """(fits, line) for one catalogue entry on a device."""
    if ram_gb < model["min_ram_gb"]:
        return False, (
            f"{model['label']} needs "
            f"{model['min_ram_gb']} GB RAM; this phone "
            f"has {ram_gb} GB — not offered.")
    need = int(model["bytes"] * 1.1)
    if free_bytes < need:
        return False, (
            f"{model['label']} needs "
            f"{need // (1024*1024)} MB free; this phone "
            f"has {free_bytes // (1024*1024)} MB.")
    return True, (
        f"{model['label']}: "
        f"{model['bytes'] // (1024*1024)} MB download, "
        f"~{model['ram_mb']} MB RAM while answering. "
        "Optional, deletable, never bundled.")


def offered(ram_gb, free_bytes):
    return [m for m in MODELS if fit(m, ram_gb,
                                     free_bytes)[0]]


def model_gate(model, ram_gb, free_bytes, metered,
               download_consent, metered_consent=False):
    """(allowed, line) for a model download: fit, pinned
    URL+SHA-256, explicit consent, space, metered."""
    fits, line = fit(model, ram_gb, free_bytes)
    if not fits:
        return False, line
    if not model.get("url") or len(
            model.get("sha256") or "") != 64:
        return False, (
            f"{model['label']} checksum is not pinned "
            "yet, so the download is not offered — "
            "unverified model files never install.")
    if download_consent is not True:
        return False, (
            f"{model['label']} "
            f"({model['bytes'] // (1024*1024)} MB) needs "
            "your explicit consent before downloading. "
            "Optional and deletable; never bundled.")
    if metered is not False and \
            metered_consent is not True:
        return False, (
            ("This connection is metered; "
             if metered is True else
             "Metered state unknown, treated as "
             "metered; ")
            + f"downloading {model['label']} needs "
            "your metered-data consent first.")
    return True, (
        f"{model['label']} may download; its SHA-256 "
        "is verified before install and it can be "
        "deleted any time.")


def model_verify(model, sha256_hex):
    return bool(model) and len(
        model.get("sha256") or "") == 64 and \
        (sha256_hex or "").lower() == model["sha256"]


# Inference glue symbol surface (v1.0.57): resolved by
# dlsym from the pack libraries at load time; a missing
# symbol is honest unavailable, never a fake answer.
LLAMA_SYMBOLS = ("llama_model_load_from_file",
                 "llama_load_model_from_file",
                 "llama_init_from_model",
                 "llama_new_context_with_model",
                 "llama_tokenize", "llama_decode")
WHISPER_SYMBOLS = ("whisper_init_from_file",
                   "whisper_full",
                   "whisper_full_get_segment_text")


def inference_status(pack_installed, model_installed,
                     llama_symbols=(), whisper_symbols=()):
    """Honest inference availability. Claims a local
    answer only after Galaxy A12 proof — never here."""
    if not pack_installed:
        return ("ENGINE_UNAVAILABLE: engine pack not "
                "installed; no local model answer claimed.")
    llama = [s for s in LLAMA_SYMBOLS
             if s in (llama_symbols or ())]
    whisper = [s for s in WHISPER_SYMBOLS
               if s in (whisper_symbols or ())]
    if not llama and not whisper:
        return ("ENGINE_UNAVAILABLE: pack libraries "
                "loaded no llama/whisper symbols; no "
                "local model answer claimed.")
    if not model_installed:
        return ("ENGINE_UNAVAILABLE: inference glue "
                f"resolved llama symbols {llama} and "
                f"whisper symbols {whisper}, but no "
                "checksum-verified model is installed; "
                "no local model answer claimed.")
    return ("ENGINE_UNPROVEN: inference glue resolved "
            f"llama symbols {llama} and whisper symbols "
            f"{whisper} with a model installed, but "
            "inference on the Galaxy A12 is phone-"
            "unproven; no local model answer claimed "
            "until that proof.")


def private_route(has_t0_route, escalation_consent,
                  engine_ready=ENGINE_SHIPPED):
    """Private-mode routing decision. Never a gate on
    ordinary chat: only private-classified content is
    held to T0/on-device; escalation needs consent on
    the exact payload."""
    if engine_ready:
        return "on-device", "Answered on this phone."
    if has_t0_route:
        return "t0-own-key", (
            "Answered via your zero-retention own-key "
            "route.")
    if escalation_consent:
        return "escalated-consented", (
            "Sent to a public route only after you "
            "approved the exact text.")
    return "held-on-phone", (
        "Kept on this phone: no on-device model or "
        "zero-retention route is set up, and nothing "
        "was sent. Add an own key in Settings or "
        "approve the exact text to escalate.")


def native_lane_evaluation():
    """Native-engine lane evaluation (v1.0.55): the
    dispatch lane is proven green (run 9696023);
    pinned llama.cpp/whisper.cpp source now builds in
    it per ABI with size/time measured. No engine
    ships in the APK until that build is green in cap,
    size is acceptable, JNI glue exists and the phone
    proves it."""
    return {
        "engine_shipped": ENGINE_SHIPPED,
        "options": [
            {"lane": "separate pinned-NDK Forgejo job",
             "shape": "workflow_dispatch/split job: "
                      "sdkmanager ndk;26.3.11579264 "
                      "(pinned), cmake build of pinned "
                      "llama.cpp/whisper.cpp commits for "
                      "arm64-v8a+armeabi-v7a, .so as CI "
                      "artifact, android job consumes it",
             "risk": "NDK download ~1-2 GB + two-ABI "
                     "native compile vs 10-min hosted "
                     "cap; cache may not persist",
             "verdict": "dispatch-proven green (run "
                        "9696023, artifact 8484 bytes); "
                        "pinned source llama.cpp "
                        "6db3c5787faa / whisper.cpp "
                        "c331e9ca30b5 (MIT) building "
                        "per ABI, size/time measured; "
                        "engine not in APK yet"},
            {"lane": "vendored prebuilt .so in repo",
             "verdict": "banned: breaks pinned/"
                        "no-remote-code law, provenance "
                        "unverifiable"},
            {"lane": "pinned Maven AAR (ONNX Runtime / "
                     "MediaPipe GenAI)",
             "verdict": "rejected this build: ships "
                        "native libs for all ABIs "
                        "(APK bloat on 4 GB phones), "
                        "covers only one of Whisper/"
                        "mini-agent, engine glue still "
                        "unproven on A12"},
            {"lane": "own-key cloud (Groq Whisper / "
                     "vision) + Private T0 routing",
             "verdict": "shipped alternative meanwhile; "
                        "honest, opt-in, no bundled "
                        "models"},
        ],
        "next_step": "pinned-source engine build "
                     "green in cap with size/ABI "
                     "measured, then JNI glue + phone "
                     "proof before any .so enters "
                     "the APK",
    }

def status_line(ram_gb, free_bytes):
    off = offered(ram_gb, free_bytes)
    names = ", ".join(
        f"{m['label']} ({m['bytes'] // (1024*1024)} MB"
        + (", checksum-pinned download, consent/"
           "metered gated, deletable)"
           if len(m.get("sha256") or "") == 64
           else ", checksum not pinned, not offered)")
        for m in off) or "none fit this phone yet"
    return (f"Private mode: {ENGINE_NOTE} Models that "
            f"fit this phone when the engine lands: "
            f"{names}. Native lane: separate pinned-NDK "
            "Forgejo job, dispatch-proven green (run "
            "9696023); pinned llama.cpp/whisper.cpp "
            "source (MIT) built per ABI (run 9701564 "
            "green both ABIs, stripped measured); "
            "vendored .so banned; engine not in APK. "
            + engine_pack_line())


# --- Engine download pack (v1.0.56) -------------------
# Size strategy PROVEN by measurement (run 9701564):
# stripped engine totals arm64-v8a 8,604,320 B and
# armeabi-v7a 6,156,196 B; shipping both in the APK
# adds 14,760,516 B to every download for a feature
# most installs never enable. So the engine is a
# per-ABI DOWNLOAD PACK, arm64 first: only the pack
# matching the phone's ABI is offered, only after
# explicit consent (space + metered), only when its
# SHA-256 is pinned in this catalogue, verified before
# install, deletable in one tap. No .so in the APK, no
# bundled model. JNI glue is the probe library inside
# the pack (version/self-test only); loading it and
# any local-model answer remain phone-unproven until
# the Galaxy A12 run — nothing here claims otherwise.
ENGINE_PACK_VERSION = "1.0.57"
ENGINE_PACK_FILES = (
    "libggml-base.so", "libggml-cpu.so", "libggml.so",
    "libllama.so", "libwhisper.so",
    "liblille_engine_probe.so",
    "liblille_engine_inference.so")
ENGINE_PACKS = [
    {"abi": "arm64-v8a", "bytes": 3283849,
     "url": "https://bitcoin-or-nothing.pages.dev"
            "/lille/engine/lille-engine-arm64-v8a-"
            "1.0.57.zip",
     "sha256": "10e6dd96a548c98b88132ccd0ae9ebde8a16b94fc3a4b389117c44128491303e"},
    {"abi": "armeabi-v7a", "bytes": 2963849,
     "url": "https://bitcoin-or-nothing.pages.dev"
            "/lille/engine/lille-engine-armeabi-v7a-"
            "1.0.57.zip",
     "sha256": "462e4fc390b8c7fe6605efbd93dde05f5a5f3fb578312db99ee40b2460a95c95"},
]


def engine_pack_for(device_abis):
    """The pack for this phone, arm64 first, or None."""
    for pack in ENGINE_PACKS:
        if pack["abi"] in (device_abis or []):
            return pack
    return None


def engine_pack_gate(device_abis, free_bytes, metered,
                     download_consent,
                     metered_consent=False):
    """(allowed, line). Every gate must pass: matching
    ABI, pinned checksum, explicit download consent,
    free space for pack + install headroom, and
    separate consent on a metered connection."""
    pack = engine_pack_for(device_abis)
    if pack is None:
        return False, (
            "No engine pack matches this phone's ABI "
            f"({', '.join(device_abis or []) or 'unknown'}"
            "); packs exist for arm64-v8a and "
            "armeabi-v7a only.")
    if len(pack["sha256"]) != 64:
        return False, (
            f"The {pack['abi']} engine pack checksum is "
            "not pinned yet, so the download is not "
            "offered — unverified native code never "
            "installs.")
    if download_consent is not True:
        return False, (
            f"Engine pack ({pack['abi']}, "
            f"{pack['bytes'] // (1024*1024)} MB) needs "
            "your explicit consent before downloading. "
            "Optional and deletable; no model is "
            "bundled and no local answer is claimed "
            "until the phone proves the engine loads.")
    need = int(pack["bytes"] * 3)  # download + installed .so
    if free_bytes < need:
        return False, (
            f"Engine pack needs {need // (1024*1024)} MB "
            f"free; this phone has "
            f"{free_bytes // (1024*1024)} MB.")
    if metered is not False and \
            metered_consent is not True:
        return False, (
            ("This connection is metered; "
             if metered is True else
             "Metered state unknown, treated as "
             "metered; ")
            + f"downloading the "
            f"{pack['bytes'] // (1024*1024)} MB "
            "engine pack needs your metered-data "
            "consent first.")
    return True, (
        f"Engine pack {pack['abi']} "
        f"({pack['bytes'] // (1024*1024)} MB) may "
        "download; its SHA-256 is verified before "
        "install and it can be deleted any time.")


def engine_pack_verify(pack, sha256_hex):
    """Checksum gate: exact pinned match or refusal."""
    return bool(pack) and len(pack.get("sha256", "")) == 64 \
        and (sha256_hex or "").lower() == pack["sha256"]


def engine_pack_line():
    packs = "; ".join(
        f"{p['abi']} {p['bytes'] // (1024*1024)} MB"
        + (" checksum pinned" if len(p["sha256"]) == 64
           else " checksum not yet pinned")
        for p in ENGINE_PACKS)
    return (
        "Engine download pack (per-ABI, arm64 first, "
        f"consent + space + metered gated, deletable, "
        f"SHA-256 verified before install): {packs}. "
        "Measured stripped (run 9701564); both ABIs in "
        "the APK would add 14,760,516 bytes to every "
        "download, so no engine .so ships in the APK. "
        "JNI probe + inference glue (dlopen/dlsym "
        "llama/whisper from the pack) ride in the "
        "pack; loading/inference on the Galaxy A12 is "
        "phone-unproven and no local model answer is "
        "claimed.")


def engine_pack_install_plan(entries, pack=None):
    """Validate a downloaded pack's entry list BEFORE
    anything extracts. entries: [(name, size), ...].
    Only the allowlisted .so basenames, exactly once
    each, no directories, no traversal, no absolute
    paths, no symlinks-by-name tricks, total size
    bounded by the catalogue. A checksum match alone
    never authorises a surprise file: native code
    installs only as the exact declared set, or the
    whole pack is refused and deleted."""
    reasons = []
    seen = {}
    total = 0
    for name, size in entries or []:
        base = str(name).replace("\\", "/")
        if base != base.split("/")[-1] or ".." in base \
                or base.startswith("/") or not base:
            reasons.append(
                f"entry escapes the pack dir: {name!r}")
            continue
        if base not in ENGINE_PACK_FILES:
            reasons.append(
                f"undeclared file in engine pack: "
                f"{base} — refused, whole pack deleted")
            continue
        if base in seen:
            reasons.append(f"duplicate entry: {base}")
            continue
        if not isinstance(size, int) or size <= 0:
            reasons.append(f"bad size for {base}")
            continue
        seen[base] = size
        total += size
    missing = [f for f in ENGINE_PACK_FILES
               if f not in seen]
    if missing:
        reasons.append(
            "pack incomplete, missing: "
            + ", ".join(missing))
    cap = int((pack or {}).get("bytes", 0)) * 4
    if cap and total > cap:
        reasons.append(
            f"unpacked size {total} exceeds 4x the "
            f"catalogue pack size — refused")
    return (not reasons), reasons, {
        "files": sorted(seen), "total_bytes": total,
        "install_dir": "filesDir/engine/<abi>",
        "on_refusal": "delete the downloaded pack, "
                      "install nothing, name the reason"}


def engine_pack_delete_plan(abi, installed_files):
    """One-tap delete removes exactly the allowlisted
    files for that ABI and nothing else; unknown
    files are named, never silently swept."""
    known = [f for f in installed_files or []
             if f in ENGINE_PACK_FILES]
    unknown = [f for f in installed_files or []
               if f not in ENGINE_PACK_FILES]
    return {
        "abi": abi, "delete": sorted(known),
        "leave_and_name": sorted(unknown),
        "line": (f"Engine pack {abi}: deleting "
                 f"{len(known)} allowlisted files; "
                 + (f"{len(unknown)} unknown files "
                    "left in place and named: "
                    + ", ".join(sorted(unknown))
                    if unknown else
                    "no unknown files present")
                 + ". Models are separate downloads "
                   "and are not touched.")}


# --- Phone proof path (1.0.80) -----------------------
# Make the on-device private-mode path provable on the
# phone verdict: deterministic preflight from device
# facts (tier/file/consent checks below), a
# download-on-first-use plan (nothing bundled, nothing
# downloaded without consent), deterministic fallback
# honesty (never claim private/on-device when routing
# elsewhere), and a proof checklist whose steps pass
# only on observed evidence.

# --- Deterministic preflight checks ------------------
# Device tier, model-file state, metered/consent state
# and engine-pack file state are pure functions of
# observed facts, mirrored in PrivateMode.kt /
# EnginePack.kt. Unknown facts fail closed: unknown
# RAM fits nothing, unknown metered is treated as
# metered, an unhashed model file is not verified,
# and consent counts only when it is exactly True.

RAM_TIERS_GB = (2, 3, 4, 6, 8, 12, 16, 24, 32)


def _valid_bytes(value):
    return isinstance(value, (int, float)) and \
        not isinstance(value, bool) and \
        value == value and value not in (
            float("inf"), float("-inf")) and value > 0


def ram_tier_gb(total_ram_bytes):
    """Nominal RAM tier from ActivityManager.totalMem.
    totalMem understates marketed RAM (reserved
    regions), so a tier is credited from half a GiB
    below it: a 4 GB phone reporting ~3.7 GiB is the
    4 GB tier, not 3. Unknown/invalid = 0, fits
    nothing."""
    if not _valid_bytes(total_ram_bytes):
        return 0
    gib = 1024 ** 3
    tier = 1
    for nominal in RAM_TIERS_GB:
        if total_ram_bytes >= (nominal - 0.5) * gib:
            tier = nominal
    return tier


def device_tier(ram_gb=None, free_bytes=0,
                ram_bytes=None):
    """RAM/storage tier + the model this tier should
    download: the largest catalogue model fitting
    both, so storage pressure downgrades the pick
    deterministically instead of blocking outright."""
    if _valid_bytes(ram_bytes):
        tier_gb = ram_tier_gb(ram_bytes)
    elif _valid_bytes(ram_gb):
        tier_gb = int(ram_gb)
    else:
        tier_gb = 0
    free = int(free_bytes) if _valid_bytes(
        free_bytes) else 0
    needs = sorted(int(m["bytes"] * 1.1)
                   for m in MODELS)
    if free < needs[0]:
        storage_tier = "insufficient"
    elif free < needs[1]:
        storage_tier = "entry"
    elif free < needs[-1]:
        storage_tier = "standard"
    else:
        storage_tier = "ample"
    if tier_gb <= 0:
        ram_class = "unknown"
    elif tier_gb < 3:
        ram_class = "below_minimum"
    elif tier_gb == 3:
        ram_class = "entry"
    elif tier_gb < 6:
        ram_class = "standard"
    else:
        ram_class = "high"
    fits = offered(tier_gb, free)
    recommended = max(fits, key=lambda m: m["bytes"],
                      default=None)
    return {
        "ram_tier_gb": tier_gb,
        "ram_class": ram_class,
        "storage_free_bytes": free,
        "storage_tier": storage_tier,
        "fits_model_ids": [m["id"] for m in fits],
        "recommended_model_id": (
            recommended["id"] if recommended else None),
    }


def model_by_id(model_id):
    return next((m for m in MODELS
                 if m["id"] == model_id), None)


def model_file_state(model, present, size_bytes=None,
                     sha256_hex=None):
    """Presence/hash state of an installed model file.
    model: catalogue dict or id. Only exact catalogue
    size + exact pinned SHA-256 is 'verified'; a
    present-but-unhashed file is never upgraded on a
    caller's say-so when file facts are supplied."""
    entry = model if isinstance(model, dict) else \
        model_by_id(model)
    if not present:
        state = "absent"
    elif entry is None:
        state = "unknown_model"
    elif size_bytes is None:
        state = "present_size_unknown"
    elif not _valid_bytes(size_bytes) or \
            int(size_bytes) != entry["bytes"]:
        state = "size_mismatch"
    elif not sha256_hex:
        state = "hash_unverified"
    elif not model_verify(entry, sha256_hex):
        state = "hash_mismatch"
    else:
        state = "verified"
    return {
        "state": state,
        "verified": state == "verified",
        "model_id": entry["id"] if entry else None,
        "expected_bytes": entry["bytes"] if entry
        else None,
        "actual_bytes": (int(size_bytes)
                         if _valid_bytes(size_bytes)
                         else None),
    }


def consent_state(download_bytes, metered,
                  download_consent,
                  metered_consent=False):
    """Metered-download consent state. metered is
    tri-state: True / False / None (unknown, treated
    as metered). No download = no consent needed;
    otherwise each missing consent is named."""
    metered_state = ("metered" if metered is True
                     else "unmetered"
                     if metered is False else "unknown")
    missing = []
    if _valid_bytes(download_bytes):
        if download_consent is not True:
            missing.append("download_consent")
        if metered_state != "unmetered" and \
                metered_consent is not True:
            missing.append("metered_consent")
    if not _valid_bytes(download_bytes):
        state = "not_needed"
    elif "download_consent" in missing:
        state = "download_consent_needed"
    elif "metered_consent" in missing:
        state = ("metered_unknown_consent_needed"
                 if metered_state == "unknown"
                 else "metered_consent_needed")
    else:
        state = "granted"
    return {"state": state,
            "metered_state": metered_state,
            "missing": missing,
            "download_bytes": (
                int(download_bytes)
                if _valid_bytes(download_bytes) else 0)}


def engine_pack_installed_state(installed_files):
    """Exact-file state of filesDir/engine/<abi>:
    complete only as the exact allowlisted set.
    Missing libraries and unknown extras are named;
    neither is silently treated as installed."""
    files = [str(f) for f in installed_files or []]
    missing = [f for f in ENGINE_PACK_FILES
               if f not in files]
    unknown = sorted({f for f in files
                      if f not in ENGINE_PACK_FILES})
    if not files:
        state = "absent"
    elif missing:
        state = "incomplete"
    elif unknown:
        state = "unknown_files_present"
    else:
        state = "complete"
    return {"state": state,
            "complete": state == "complete",
            "missing": missing, "unknown": unknown}


def preflight(ram_gb=None, free_bytes=0, device_abis=(),
              metered=False, download_consent=False,
              metered_consent=False,
              engine_pack_installed=False,
              model_installed_id="",
              model_sha256_verified=False,
              ram_bytes=None, model_file_present=None,
              model_file_bytes=None,
              model_file_sha256=None,
              engine_pack_files=None):
    """Model-fit preflight from device facts alone.
    Verdicts: READY_PHONE_UNPROVEN only when a pack
    matches the ABI, the exact engine files are
    installed, and a catalogue model that fits the
    RAM tier is present at exact size with its
    pinned SHA-256 verified (legacy verified flag
    honoured only when no file facts are supplied);
    DOWNLOAD_PLAN_READY when the tier's model fits
    and consent/storage gates pass; BLOCKED naming
    every missing gate. Never claims a local answer."""
    tier = device_tier(ram_gb, free_bytes, ram_bytes)
    tier_gb = tier["ram_tier_gb"]
    free = tier["storage_free_bytes"]
    pack = engine_pack_for(device_abis)
    chosen = model_by_id(tier["recommended_model_id"])
    gates = []
    if tier_gb <= 0:
        gates.append("device RAM unknown — no model "
                     "tier can be credited")
    if pack is None:
        gates.append("no engine pack for this phone's ABI")
    elif len(pack["sha256"]) != 64:
        gates.append("engine pack checksum not pinned")
    if chosen is None and tier_gb > 0:
        gates.append(
            f"no catalogue model fits {tier_gb} GB RAM "
            f"tier / {free // (1024*1024)} MB free "
            f"(storage tier {tier['storage_tier']})")
    if chosen is not None and \
            len(chosen["sha256"]) != 64:
        gates.append(
            f"{chosen['label']} checksum not pinned")

    pack_state = None
    if engine_pack_files is not None:
        pack_state = engine_pack_installed_state(
            engine_pack_files)
        engine_installed = pack_state["complete"]
        if engine_pack_installed and \
                not engine_installed:
            gates.append(
                "engine pack files "
                f"{pack_state['state']}"
                + (": missing " + ", ".join(
                    pack_state["missing"])
                   if pack_state["missing"] else "")
                + (": unknown " + ", ".join(
                    pack_state["unknown"])
                   if pack_state["unknown"] else ""))
    else:
        engine_installed = engine_pack_installed is True

    installed = model_by_id(model_installed_id) \
        if model_installed_id else None
    file_facts = model_file_present is not None or \
        model_file_bytes is not None or \
        model_file_sha256 is not None
    if file_facts:
        present = model_file_present is True or (
            model_file_present is None
            and bool(model_installed_id))
        fstate = model_file_state(
            installed or model_installed_id, present,
            model_file_bytes, model_file_sha256)
    elif model_installed_id:
        fstate = {
            "state": ("verified"
                      if model_sha256_verified is True
                      and installed else
                      "hash_unverified"),
            "verified": model_sha256_verified is True
            and installed is not None,
            "model_id": installed["id"] if installed
            else None,
            "expected_bytes": installed["bytes"]
            if installed else None,
            "actual_bytes": None}
    else:
        fstate = model_file_state(None, False)
    model_ready = bool(
        installed and fstate["verified"]
        and installed["min_ram_gb"] <= tier_gb)
    if model_installed_id and installed is None:
        gates.append(
            f"installed model {model_installed_id!r} "
            "is not in the catalogue — treated as absent")
    elif installed and \
            installed["min_ram_gb"] > tier_gb:
        gates.append(
            f"installed model {installed['label']} "
            f"needs {installed['min_ram_gb']} GB RAM "
            f"tier; this phone is {tier_gb} GB tier")
    elif model_installed_id and not fstate["verified"]:
        gates.append(
            "installed model file "
            f"{fstate['state']} — treated as absent "
            "until exact size + pinned SHA-256 verify")

    total = 0
    need_free = 0
    if pack and not engine_installed:
        total += pack["bytes"]
        need_free += pack["bytes"] * 3
    if chosen and not model_ready:
        total += chosen["bytes"]
        need_free += int(chosen["bytes"] * 1.1)
    if total and free < need_free:
        gates.append(
            "insufficient free storage for download + "
            f"install headroom: need "
            f"{need_free // (1024*1024)} MB free, "
            f"have {free // (1024*1024)} MB")
    consent = consent_state(total, metered,
                            download_consent,
                            metered_consent)
    if "download_consent" in consent["missing"]:
        gates.append("download consent not given "
                     f"({total // (1024*1024)} MB total, "
                     "optional and deletable)")
    if "metered_consent" in consent["missing"]:
        gates.append(
            "metered connection: metered-data "
            "consent not given"
            if consent["metered_state"] == "metered"
            else "metered state unknown, treated as "
                 "metered: metered-data consent "
                 "not given")
    ready = bool(pack and engine_installed
                 and model_ready and not gates)
    if ready:
        verdict = "READY_PHONE_UNPROVEN"
    elif gates:
        verdict = "BLOCKED"
    else:
        verdict = "DOWNLOAD_PLAN_READY"
    return {
        "verdict": verdict,
        "device_tier": tier,
        "ram_tier_gb": tier_gb,
        "storage_tier": tier["storage_tier"],
        "engine_pack": pack["abi"] if pack else None,
        "engine_pack_installed": engine_installed,
        "engine_pack_state": pack_state,
        "model": chosen["id"] if chosen else None,
        "model_label": chosen["label"] if chosen else None,
        "installed_model": installed["id"]
        if installed else None,
        "model_file_state": fstate,
        "download_bytes": total,
        "download_mb": total // (1024 * 1024),
        "metered": consent["metered_state"] != "unmetered",
        "metered_state": consent["metered_state"],
        "consent_state": consent["state"],
        "gates_missing": gates,
        "bundled_in_apk": False,
        "claim": ("no local model answer is claimed "
                  "until the phone proof checklist "
                  "passes on the device"),
    }


def download_on_first_use_plan(ram_gb=None,
                               free_bytes=0,
                               device_abis=(),
                               metered=False,
                               ram_bytes=None):
    """Ordered first-use plan: consent -> engine pack
    (checksum) -> tier model (checksum) -> proof
    checklist. Each step names its size and its
    refusal state; nothing downloads in the
    background, ever. Unknown metered is named and
    gated as metered."""
    pf = preflight(ram_gb, free_bytes, device_abis,
                   metered=metered, ram_bytes=ram_bytes)
    pack = engine_pack_for(device_abis)
    model = model_by_id(pf["model"])
    metered_gate = (
        " + metered consent"
        if pf["metered_state"] == "metered" else
        " + metered consent (metered state unknown, "
        "treated as metered)"
        if pf["metered_state"] == "unknown" else "")
    steps = []
    if pack:
        steps.append({
            "step": "engine_pack", "abi": pack["abi"],
            "bytes": pack["bytes"],
            "sha256_pinned": len(pack["sha256"]) == 64,
            "gate": "explicit consent + space"
                    + metered_gate,
            "on_refusal": "stay on held/T0 routing, "
                          "named plainly"})
    if model:
        steps.append({
            "step": "model", "id": model["id"],
            "bytes": model["bytes"],
            "sha256_pinned": len(model["sha256"]) == 64,
            "gate": "explicit consent + space"
                    + metered_gate,
            "on_refusal": "no model installed; private "
                          "content held or T0 only"})
    steps.append({
        "step": "proof_checklist", "bytes": 0,
        "gate": "run on the phone, evidence observed",
        "on_refusal": "on-device claim stays unproven"})
    return {"steps": steps,
            "total_bytes": sum(s["bytes"] for s in steps),
            "device_tier": pf["device_tier"],
            "metered_state": pf["metered_state"],
            "background_download": False,
            "bundled_in_apk": False}


def fallback_honesty(claimed_route, actual_route,
                     engine_ready=False,
                     model_installed=False):
    """Deterministic claim check: 'private'/'on-device'
    wording is honest only when the answer really ran
    on-device with engine+model present. Anything else
    returns the corrected label to show instead."""
    claim = str(claimed_route or "").lower()
    actual = str(actual_route or "").lower()
    claims_local = any(w in claim for w in
                       ("on-device", "on device", "private",
                        "local model", "never left"))
    really_local = (actual == "on-device"
                    and engine_ready and model_installed)
    if claims_local and not really_local:
        label = {
            "t0-own-key": "Answered via your "
                          "zero-retention own-key route "
                          "(not on-device).",
            "escalated-consented": "Sent to a public "
                                   "route after you "
                                   "approved the exact "
                                   "text (not private, "
                                   "not on-device).",
            "held-on-phone": "Kept on this phone; "
                             "nothing was sent and no "
                             "local model answered.",
        }.get(actual,
              "Not answered on-device; route was "
              + (actual or "unknown") + ".")
        return {"honest": False, "corrected_label": label,
                "reason": "claimed local/private but "
                          f"actual route={actual or '?'} "
                          f"engine_ready={engine_ready} "
                          f"model_installed={model_installed}"}
    return {"honest": True,
            "corrected_label": claimed_route,
            "reason": "claim matches the actual route"}


PROOF_STEPS = (
    ("pack_checksum", "engine pack SHA-256 verified "
     "before install", "install receipt names the ABI"),
    ("model_checksum", "model SHA-256 verified before "
     "install", "model id + verified flag"),
    ("airplane_answer", "airplane mode on: a private "
     "question is answered with no network",
     "answer + route label 'on-device'"),
    ("route_label", "the answer is labelled on-device "
     "and nothing left the phone",
     "label screenshot / record"),
    ("held_when_removed", "delete model: the same "
     "private question is held on phone or T0-only, "
     "never silently public",
     "held/T0 label, no public route"),
    ("delete_clean", "delete engine pack + model: "
     "storage reclaimed, app still answers ordinary "
     "chat", "free-space delta + normal reply"),
    ("ram_headroom", "answering does not kill the app "
     "on the 4 GB phone", "completed answer, no OOM"),
)


# 1.0.85: a phone observation expires. A pass
# observed over 30 days ago (or undated when a
# timestamp was supplied) is stale evidence, not
# current proof — same dated-figure law as scout.
# A future-dated (beyond clock skew) or NaN/inf
# timestamp is not evidence either: it would stay
# "fresh" for as long as it points ahead.
PROOF_FRESH_S = 30 * 24 * 3600
PROOF_SKEW_S = 300


def proof_checklist(observations=None, now=None,
                    observed_at=None):
    """The phone-verdict checklist. observations:
    {step_id: True/False} as observed on the device.
    Unobserved = not_run, never pass. The on-device
    claim is proven only when every step passes."""
    obs = observations or {}
    rows = []
    for step_id, what, evidence in PROOF_STEPS:
        state = ("pass" if obs.get(step_id) is True
                 else "fail" if obs.get(step_id) is False
                 else "not_run")
        if state == "pass" and observed_at is not None:
            import math as _math
            import time as _time
            at = observed_at.get(step_id)
            age = ((now if now is not None
                    else _time.time()) - at
                   if isinstance(at, (int, float))
                   and not isinstance(at, bool)
                   and _math.isfinite(at) else None)
            if age is None or age > PROOF_FRESH_S or \
                    age < -PROOF_SKEW_S:
                state = "stale"
        rows.append({"step": step_id, "check": what,
                     "evidence_needed": evidence,
                     "state": state})
    passed = sum(1 for r in rows if r["state"] == "pass")
    stale = sum(1 for r in rows if r["state"] == "stale")
    failed = sum(1 for r in rows if r["state"] == "fail")
    nxt = next((r for r in rows
                if r["state"] != "pass"), None)
    # 1.0.89 depth: the board names stale/fail counts
    # and the exact next phone step, never a bare
    # fraction that hides expired evidence.
    detail = f"{passed}/{len(rows)} steps observed passing"
    if stale:
        detail += f", {stale} stale (re-observe)"
    if failed:
        detail += f", {failed} failing"
    return {
        "steps": rows, "passed": passed,
        "stale": stale, "failed": failed,
        "total": len(rows),
        "proven": passed == len(rows),
        "next_step": (None if nxt is None else
                      f"{nxt['step']}: {nxt['check']} "
                      f"({nxt['state']}) — evidence: "
                      f"{nxt['evidence_needed']}"),
        "claim": ("on-device private mode proven on "
                  "this phone" if passed == len(rows)
                  else "on-device private mode NOT "
                       "proven yet — " + detail),
    }


def settings_surface(pf, board):
    """Settings surface mirror (1.0.92): preflight
    verdict + proof board in plain words. Never
    claims on-device answers before phone proof."""
    verdict = pf.get("verdict", "BLOCKED")
    if verdict == "READY_PHONE_UNPROVEN":
        head = ("Mini-agent: ready to prove on this "
                "phone — no local answer is claimed "
                "until the proof checklist passes here.")
    elif verdict == "DOWNLOAD_PLAN_READY":
        mb = pf.get("download_bytes", 0) // (1024 * 1024)
        head = (f"Mini-agent: download plan ready "
                f"({mb} MB, optional and deletable).")
    else:
        head = "Mini-agent: blocked on this phone for now."
    gates = pf.get("gates") or pf.get("gates_missing") or []
    gate_line = ("\nGates: " + "; ".join(gates) + "."
                 if gates else "")
    total = board.get("total", len(PROOF_STEPS))
    if board.get("proven"):
        proof = (f"\nPhone proof: {board['passed']}/"
                 f"{total} passed, fresh.")
    else:
        proof = (f"\nPhone proof: {board.get('passed', 0)}"
                 f"/{total} passed")
        if board.get("stale"):
            proof += f", {board['stale']} stale"
        if board.get("failed"):
            proof += f", {board['failed']} failed"
        if board.get("next_step"):
            proof += f"; next step {board['next_step']}"
        proof += "."
    return head + gate_line + proof
