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
                   structure=None, caption=None):
    """Lille's direction: tags/BPM/key/structure."""
    structure = structure or (
        "intro, verse, hook, breakdown, outro; "
        "arrangement dynamics, subtraction before "
        "addition")
    caption = caption or (
        f"{genre} instrumental, {bpm} BPM, {key}, "
        "human groove imperfections, layered drums, "
        "deep bass locked to kick, melodic hook with "
        "variation, no vocals, no generic preset sound")
    return {"director": "Lille", "genre": genre,
            "bpm": bpm, "keyscale": key,
            "duration": duration, "instrumental": True,
            "structure": structure, "caption": caption,
            "provenance": "model-rendered, directed "
                          "by Lille"}


def gradio_payload(plan, seed=27):
    """Dlayy /generate argument order, verified from
    the Space's /gradio_api/info 28 Dec 2026."""
    return {"data": [
        plan["caption"] + ". Structure: "
        + plan["structure"],
        "", True, plan["duration"], plan["bpm"],
        plan["keyscale"], "4", "unknown", True, 8, seed]}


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


def ears_verdict(path):
    """Ears compare/gate on the rendered file; trash
    is rejected internally, never presented."""
    from .ears import listen, producer_gate
    heard = listen(path)
    gate = producer_gate(heard)
    return {"heard": heard, "gate": gate,
            "presentable": bool(gate.get("pass"))}
