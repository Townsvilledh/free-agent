"""Lille music producer (1.0.81) — the AI operating
inside Tra-ap, as the director operates inside TALA.

Two modes, locked: "Meet your AI producer" (Lille
produces/engineers/mixes/masters, the user grades
keep-or-discard) and "You are the producer" (Lille is
the assistant engineer: she prepares, measures and
suggests, the user decides). Nothing is kept without
the user's keep; a discard is recorded, never argued.

Craft coverage, own work only: composition,
arrangement, sound selection, vocal engineering,
editing, mixing, mastering — deterministic plans and
measurements from code-driven DSP (ffmpeg-class
filters, licence-clean), free keyless routes for
advice, no keys shipped, no third-party AI output
ever claimed as Lille's. Provenance is labelled on
every artefact: whose material, what Lille did, what
she did not do.
"""

MODES = {
    "meet-your-ai-producer": {
        "label": "Meet your AI producer",
        "lille_role": "producer/engineer/mixing/"
                      "mastering AI",
        "user_role": "artist and final grade: "
                     "keep or discard",
        "decides": "lille proposes the full record; "
                   "user keep-or-discard decides",
    },
    "you-are-the-producer": {
        "label": "You are the producer",
        "lille_role": "assistant engineer",
        "user_role": "producer",
        "decides": "user decides; lille prepares, "
                   "measures, suggests, never overrides",
    },
}

CRAFT = ("composition", "arrangement",
         "sound-selection", "vocal-engineering",
         "editing", "mixing", "mastering")

# Mastering targets per destination. Loudness is a
# measurement, never a vibe: every master reports
# integrated LUFS + true peak before it is graded.
MASTER_TARGETS = {
    "streaming": {"lufs": -14.0, "true_peak_db": -1.0},
    "club": {"lufs": -9.0, "true_peak_db": -0.5},
    "archive": {"lufs": -16.0, "true_peak_db": -1.5},
}

ARRANGEMENT_SECTIONS = (
    "intro", "verse", "pre-chorus", "chorus",
    "verse-2", "chorus-2", "bridge", "final-chorus",
    "outro")


def mode_plan(mode):
    if mode not in MODES:
        raise ValueError(
            "mode must be one of: " + ", ".join(MODES))
    plan = dict(MODES[mode])
    plan["mode"] = mode
    plan["craft"] = list(CRAFT)
    plan["keep_or_discard"] = (
        "every Lille artefact is presented for the "
        "user's keep-or-discard grade; nothing is "
        "kept, published or overwritten without keep")
    plan["provenance"] = (
        "labelled plainly on every artefact: source "
        "material, Lille's exact work, measurements; "
        "third-party AI output is never claimed as "
        "Lille's")
    return plan


def production_plan(mode, brief, key="A minor",
                    bpm=100, destination="streaming",
                    has_vocal=False):
    """Deterministic end-to-end plan across the craft:
    composition -> arrangement -> sound selection ->
    vocal engineering -> editing -> mixing ->
    mastering, each with its deliverable and check."""
    mode_plan(mode)  # validates
    if destination not in MASTER_TARGETS:
        raise ValueError("unknown destination: "
                         + destination)
    if not 50 <= bpm <= 220:
        raise ValueError("bpm out of range 50-220")
    target = MASTER_TARGETS[destination]
    steps = [
        {"craft": "composition",
         "do": f"melody/chord skeleton in {key} at "
               f"{bpm} BPM from the brief: {brief}",
         "check": "singable hook, one motif, no "
                  "borrowed melody"},
        {"craft": "arrangement",
         "do": "sections " + " -> ".join(
             ARRANGEMENT_SECTIONS)
             + "; energy by subtraction before addition",
         "check": "each section earns its place; "
                  "chorus lifts without only loudness"},
        {"craft": "sound-selection",
         "do": "original synthesised sounds only "
               "(Tra-ap rack: kick/snare/hat/clap/"
               "shaker/log drum/bass/piano/marimba/"
               "pad); no uncleared samples",
         "check": "every sound licence-clean and "
                  "named in the provenance label"},
        {"craft": "vocal-engineering",
         "do": ("comp, tune to key, de-ess, "
                "compress, sit in the mix with "
                "delay/reverb sends"
                if has_vocal else
                "no vocal in this brief; leave the "
                "vocal pocket empty in the mix"),
         "check": "words intelligible, tuning "
                  "transparent unless styled"},
        {"craft": "editing",
         "do": "trim heads/tails, fades on every cut, "
               "timing tightened to the grid only "
               "where it serves the groove",
         "check": "no clicks, no clipped attacks"},
        {"craft": "mixing",
         "do": "gain stage, EQ carve, compression, "
               "pan width, delay/reverb sends, "
               "master bus glue",
         "check": "mono-compatible, vocal/hook on "
                  "top, low end controlled"},
        {"craft": "mastering",
         "do": f"loudness to {target['lufs']} LUFS "
               f"integrated, true peak "
               f"{target['true_peak_db']} dBTP for "
               f"{destination}; measure, never guess",
         "check": "LUFS + true peak + spectrum "
                  "reported with the artefact"},
    ]
    return {"mode": mode, "brief": brief, "key": key,
            "bpm": bpm, "destination": destination,
            "target": target, "steps": steps,
            "grade": "keep-or-discard by the user"}


def mix_chain(has_vocal=False):
    """Code-driven DSP chain (ffmpeg-class filters,
    licence-clean). Order is the craft: clean, carve,
    control, colour, glue."""
    chain = [
        "highpass 25 Hz (rumble out, kick kept)",
        "EQ carve: mud cut 250-400 Hz, presence "
        "shelf only where the hook lives",
        "bus compression 2:1, slow attack, "
        "auto-release (glue, not squash)",
    ]
    if has_vocal:
        chain[1:1] = [
            "vocal: de-ess 5-8 kHz, compress 3:1, "
            "tune to key, delay/reverb sends behind "
            "the dry voice"]
    chain += [
        "stereo width checked in mono",
        "limiter to true-peak ceiling, loudness "
        "measured after, never before",
    ]
    return chain


def grade_artefact(measurements, destination="streaming"):
    """Deterministic master grade from measurements:
    {lufs, true_peak_db}. Within tolerance = ready
    for the user's keep-or-discard; outside = named
    repair, never shipped as finished."""
    target = MASTER_TARGETS[destination]
    lufs = measurements.get("lufs")
    tp = measurements.get("true_peak_db")
    problems = []
    if lufs is None or tp is None:
        problems.append("measurements missing: LUFS "
                        "and true peak required")
    else:
        if abs(lufs - target["lufs"]) > 1.0:
            problems.append(
                f"loudness {lufs} LUFS vs target "
                f"{target['lufs']} (±1)")
        if tp > target["true_peak_db"]:
            problems.append(
                f"true peak {tp} dBTP over ceiling "
                f"{target['true_peak_db']}")
    return {
        "ready_for_grade": not problems,
        "problems": problems,
        "target": target,
        "line": ("ready for keep-or-discard"
                 if not problems else
                 "repair first: " + "; ".join(problems)),
    }


def keep_or_discard(artefact, decision, note=""):
    """The user's grade is final and recorded. A
    discard is never argued, re-presented as kept, or
    published: Ethuram's grade outranks every rubric,
    so a discard overrides a presentation-gate pass.
    The asymmetry is deliberate -- a keep is recorded
    here, but it never rescues a take below the
    presentation bar; produce() refuses those before
    any grade is asked for."""
    if decision not in ("keep", "discard"):
        raise ValueError("decision is keep or discard")
    return {"artefact": artefact, "decision": decision,
            "note": note,
            "kept": decision == "keep",
            "publishable": decision == "keep",
            "grade_outranks_rubric": True,
            "discard_overrides_gate_pass":
                decision == "discard",
            "keep_rescues_below_bar": False}


def provenance_label(source_material, lille_did,
                     measurements=None):
    """Plain provenance on every artefact. Companion
    audio (ACE-Step/HeartMuLa/any companion or
    third-party engine named in the source) is
    labelled companion rendering, never Lille
    synthesis -- the label must not claim code-driven
    DSP for audio Lille did not synthesise."""
    from .producer_engine import classify_source
    source = classify_source(
        f"{source_material} {lille_did}")
    if source["kind"] == "companion_rendering":
        label = (f"Source material: {source_material}. "
                 f"Lille did: {lille_did}. "
                 + source["label"] + ".")
    elif source["kind"] == "unknown":
        # Named source material (e.g. the artist's own
        # record) edited by Lille: plain label, no
        # synthesis claim either way.
        label = (f"Source material: {source_material}. "
                 f"Lille did: {lille_did}. "
                 "No third-party AI output is claimed as "
                 "Lille's.")
    else:
        label = (f"Source material: {source_material}. "
                 f"Lille did: {lille_did}. "
                 "No third-party AI output is claimed as "
                 "Lille's; code-driven DSP only.")
    if measurements:
        label += (" Measurements: "
                  + ", ".join(
                      f"{k}={v}" for k, v in
                      sorted(measurements.items()))
                  + ".")
    return label


# ---------- presentation bar (27 Dec 2026) ----------
# Ethuram graded boom-bap v1/v2/v3 trash. Locked: no
# proof reaches him (or any listener) until it is musical
# at Suno/reference standard, judged blind dimension by
# dimension (ears.REFERENCE_DIMENSIONS) against human
# reference productions -- never a copied reference,
# never third-party AI output claimed as Lille's.
# Enforced in code, not by intention: produce() runs
# blind calibration (v1/v2/v3 must still reject, human
# references must pass), the quality gate, and the ears
# producer gate on the actual file; any failure --
# including unmeasured/unavailable ears -- returns
# PRODUCE_GATE_FAIL with named problems, no presentable
# file path, and no artefact left behind. Internal
# iteration stays internal until every gate passes.
PRESENTATION_BAR = {
    "standard": "musical at Suno/reference standard, "
                "measured blind against human reference "
                "productions, dimension by dimension",
    "dimensions": [
        "groove_pocket", "drum_weight", "bass_lock",
        "harmonic_movement_audible",
        "arrangement_dynamics", "humanisation",
        "mix_bands"],
    "dimension_detail": "ears.REFERENCE_DIMENSIONS "
                        "(compare + producer_gate + "
                        "quality_gate lines feeding "
                        "producer_engine."
                        "presentation_gate)",
    "calibration": "ears.blind_calibration(): rejected "
                   "v1/v2/v3 must fail, Townsville Treep "
                   "and Fire references must pass, "
                   "labels withheld from the gate",
    "ethuram_grade": "discard/trash outranks every "
                     "rubric pass and refuses before "
                     "render; a keep never rescues a "
                     "below-bar take",
    "companion": "ACE-Step/HeartMuLa audio is labelled "
                 "companion rendering, never Lille "
                 "synthesis; produce() refuses it as "
                 "Lille synthesis and it travels under "
                 "its companion label beside the "
                 "editable plan",
    "on_fail": "PRODUCE_GATE_FAIL, presentable=False, "
               "file=None, failed_dimensions named, "
               "rendered WAV/MP3/provenance removed; "
               "repair internally, never present a "
               "failed take",
    "fail_closed": "unmeasured dimension, unavailable "
                   "ears, unknown source, or broken "
                   "calibration present nothing",
}

# ---------- producer engine v2 (27 Dec 2026) ----------
# Landed from the boom-bap proof after Ethuram's discard
# of v1. Render/gate implementation lives in
# producer_engine.py; re-exported here so the plan API
# and the engine share one module surface.
from .ears import (  # noqa: E402,F401
    REFERENCE_DIMENSIONS, blind_calibration,
    producer_gate)
from .producer_engine import (  # noqa: E402,F401
    DEFAULT_PLAN, GENRE_BARS, PRESENTATION_DIMENSIONS,
    genre_bar,
    classify_source, presentation_gate, produce,
    quality_gate, render, validate_plan)
