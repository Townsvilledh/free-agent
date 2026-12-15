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
    "is now pinned by exact commit into that job "
    "(both MIT) and measured per ABI before any "
    "engine enters the APK — JNI glue and phone "
    "proof still stand between the measured .so and "
    "shipping. Private mode currently routes private "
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
            "source (MIT) building per ABI; vendored "
            ".so banned; engine not in APK yet.")
