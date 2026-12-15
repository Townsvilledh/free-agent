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

MODELS = [
    {"id": "smollm2-360m-q4", "label": "SmolLM2 360M",
     "bytes": 270 * 1024 * 1024, "ram_mb": 520,
     "min_ram_gb": 3},
    {"id": "qwen2.5-0.5b-q4", "label": "Qwen2.5 0.5B",
     "bytes": 400 * 1024 * 1024, "ram_mb": 700,
     "min_ram_gb": 4},
    {"id": "qwen2.5-1.5b-q4", "label": "Qwen2.5 1.5B",
     "bytes": 1100 * 1024 * 1024, "ram_mb": 1700,
     "min_ram_gb": 6},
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
    "never in the APK; JNI probe glue rides in the "
    "pack and loading it on the phone is unproven. "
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
        f"{m['label']} ({m['bytes'] // (1024*1024)} MB)"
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
ENGINE_PACK_VERSION = "1.0.56"
ENGINE_PACK_FILES = (
    "libggml-base.so", "libggml-cpu.so", "libggml.so",
    "libllama.so", "libwhisper.so",
    "liblille_engine_probe.so")
ENGINE_PACKS = [
    {"abi": "arm64-v8a", "bytes": 3265056,
     "url": "https://bitcoin-or-nothing.pages.dev"
            "/lille/engine/lille-engine-arm64-v8a-"
            "1.0.56.zip",
     "sha256": "5ecb5bbd935661538a97526423e6bb55203a0bbc769792d4a2524f5b802fb519"},
    {"abi": "armeabi-v7a", "bytes": 2958134,
     "url": "https://bitcoin-or-nothing.pages.dev"
            "/lille/engine/lille-engine-armeabi-v7a-"
            "1.0.56.zip",
     "sha256": "593146798b9612cb71fa35055614245077234193b9c2d29dbb10f1336279c7c9"},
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
    if not download_consent:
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
    if metered and not metered_consent:
        return False, (
            "This connection is metered; downloading "
            f"the {pack['bytes'] // (1024*1024)} MB "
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
        "JNI probe glue (version/self-test only) rides "
        "in the pack; loading it on the Galaxy A12 is "
        "phone-unproven and no local model answer is "
        "claimed.")
