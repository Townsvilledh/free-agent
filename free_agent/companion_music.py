"""Companion music-model route (28 Dec 2026 order).

ACE-Step 1.5 Turbo (MIT) / HeartMuLa (Apache-2.0) are
the real render engines Lille directs: she writes the
tags/BPM/key/structure, the model renders, her ears
compare against reference and reject trash. Code-note
synthesis is demoted to MIDI/assistant sketch only --
never a proof, never presented as music.

Provenance law: output is model-rendered, directed by
Lille. Never claimed as Lille synthesis. Routes are
free GPU the user controls (Kaggle notebook first,
Hugging Face ZeroGPU Space second); $0, no key shipped.
"""
import json
import urllib.request

ROUTES = (
    {"id": "kaggle-ace-step-turbo", "kind": "kaggle",
     "engine": "ACE-Step 1.5 Turbo", "licence": "MIT",
     "note": "user-controlled free GPU notebook; "
             "browser-run, no credential in code"},
    {"id": "hf-dlayy-ace-step-15", "kind": "gradio",
     "engine": "ACE-Step 1.5 Turbo", "licence": "MIT",
     "host": "dlayy-ace-step-15-demo.hf.space",
     "endpoint": "/generate",
     "note": "ZeroGPU Space, anonymous quota"},
    {"id": "hf-ace-music-v15", "kind": "gradio",
     "engine": "ACE-Step 1.5", "licence": "MIT",
     "host": "ace-music-ace-step-v1-5.hf.space",
     "endpoint": "/generate",
     "note": "official-family ZeroGPU Space"},
    {"id": "heartmula-companion", "kind": "companion",
     "engine": "HeartMuLa-oss-3B",
     "licence": "Apache-2.0",
     "note": "second engine, VRAM test pending; "
             "MuLaCover CC-BY-NC excluded"},
)

CODE_NOTE_ROLE = ("MIDI/assistant sketch only; never "
                  "a proof, never presented as music")


def direction_plan(genre="boom-bap", bpm=92,
                   key="D minor", duration=60,
                   structure=None, caption=None,
                   inference_steps=12):
    """Lille's direction: tags/BPM/key/structure.

    ACE-Step direction law (28 Dec grade: prior take
    improved but not rich/creative/Suno-class): caption
    is 5-12 concrete comma tags, genre first, named
    instruments and production character, BPM/key in
    both caption and parameters; structure travels as
    section markers, not a story paragraph. Negations
    are weak direction -- say the sound wanted.
    """
    structure = structure or (
        "[Intro]\n[Verse]\n[Chorus]\n[Bridge]\n"
        "[Chorus]\n[Outro]")
    caption = caption or (
        f"{genre} instrumental, {bpm} bpm, {key}, "
        "layered acoustic drums, deep electric bass, "
        "chopped Rhodes chords, soul horn stabs, "
        "dusty analog warmth, wide stereo, "
        "dynamic arrangement")
    tags = [t.strip() for t in caption.split(",")
            if t.strip()]
    if not 5 <= len(tags) <= 12:
        raise ValueError(
            "ACE caption must carry 5-12 concrete tags")
    if f"{bpm} bpm" not in caption.lower():
        raise ValueError("caption BPM must match bpm")
    if key.lower() not in caption.lower():
        raise ValueError("caption key must match key")
    return {"director": "Lille", "genre": genre,
            "bpm": bpm, "keyscale": key,
            "duration": duration, "instrumental": True,
            "structure": structure, "caption": caption,
            "inference_steps": inference_steps,
            "provenance": "model-rendered, directed "
                          "by Lille"}


def ny_hard_beat_plan(duration=90):
    """NY hip-hop hard beat, Lille-directed.

    Reference is standard, never imitation: no artist,
    record, sample, melody or lyric is copied. Richness
    is directed through concrete sources and contrast:
    dry hard drums in front, chopped minor-9 harmony
    moving every bar, bass answering the kick, horn/
    string answers only at section turns, breakdown
    subtraction, final hook widest. 94 BPM keeps the
    head-nod pocket while leaving MC space.
    """
    return direction_plan(
        genre="New York boom bap hip hop",
        bpm=94, key="F minor", duration=duration,
        inference_steps=16,
        structure=(
            "[Intro]\n[Verse]\n[Chorus]\n[Verse]\n"
            "[Bridge]\n[Chorus]\n[Outro]"),
        caption=(
            "New York boom bap hip hop instrumental, "
            "94 bpm, F minor, hard dry kick and snare, "
            "swung hi-hats and ghost notes, chopped "
            "Rhodes minor ninth chords, deep round "
            "electric bass, dusty soul horn stabs, "
            "vinyl warmth, punchy analog mix, "
            "dynamic verse chorus arrangement"))


def gradio_payload(plan, seed=27):
    """Dlayy /generate argument order, verified from
    the Space's /gradio_api/info 28 Dec 2026."""
    return {"data": [
        plan["caption"], plan["structure"],
        True, plan["duration"], plan["bpm"],
        plan["keyscale"], "4", "unknown", True,
        plan.get("inference_steps", 12), seed]}


def submit_gradio(route, plan, opener=None, seed=27):
    """POST the queue call; returns event id or a
    named failure. Never retries silently."""
    opener = opener or urllib.request.urlopen
    url = (f"https://{route['host']}/gradio_api/call"
           f"{route['endpoint']}")
    req = urllib.request.Request(
        url, data=json.dumps(
            gradio_payload(plan, seed)).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with opener(req, timeout=60) as r:
            body = json.loads(r.read().decode())
    except Exception as e:  # named, not narrated away
        return {"ok": False, "route": route["id"],
                "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "route": route["id"],
            "event_id": body.get("event_id"),
            "provenance": plan["provenance"],
            "engine": route["engine"]}


def richness_gate(heard, plan=None):
    """Companion richness bar from Ethuram's ACE grade.

    Producer gate alone passed a take he called not
    rich: 92% sub+bass, 1.0% mid, centroid 156 Hz,
    stereo side 1.3%, key missed. A companion take is
    presentable only with audible body/presence, some
    stereo life, and plan tempo/key adherence. Dusty
    is allowed; hollow/dark/narrow is not.
    """
    bands = heard.get("bands") or {}
    def pct(name):
        return float((bands.get(name) or {}).get(
            "energy_pct") or 0)
    presence = (pct("low_mid") + pct("mid")
                + pct("high_mid") + pct("air"))
    width = float((heard.get("stereo") or {}).get(
        "width_side_pct") or 0)
    centroid = float(heard.get(
        "spectral_centroid_hz") or 0)
    problems = []
    if presence < 10:
        problems.append(
            f"presence {presence:.1f}% < 10% (thin)")
    if width < 2.5:
        problems.append(
            f"stereo side {width:.1f}% < 2.5% (narrow)")
    if centroid < 250:
        problems.append(
            f"centroid {centroid:.0f}Hz < 250Hz (dark)")
    if plan:
        cands = [float(c.get("bpm") or 0) for c in
                 (heard.get("tempo") or {}).get(
                     "candidates") or []]
        bpm = float(plan["bpm"])
        if not any(abs(c - bpm) <= 3
                   or abs(c * 2 - bpm) <= 3
                   or abs(c - bpm * 2) <= 3
                   for c in cands):
            problems.append(
                f"tempo candidates {cands} miss {bpm}")
        heard_key = (heard.get("key") or {}).get("key")
        if heard_key != plan["keyscale"]:
            problems.append(
                f"key heard {heard_key} != "
                f"{plan['keyscale']}")
    return {"pass": not problems, "problems": problems,
            "measured": {
                "presence_pct": round(presence, 2),
                "stereo_side_pct": width,
                "centroid_hz": centroid}}


def ears_verdict(path, plan=None):
    """Ears compare/gate on the rendered file; trash
    is rejected internally, never presented."""
    from .ears import listen, producer_gate
    heard = listen(path)
    gate = producer_gate(heard)
    rich = richness_gate(heard, plan)
    return {"heard": heard, "gate": gate,
            "richness_gate": rich,
            "presentable": bool(gate.get("pass")
                                and rich["pass"])}
