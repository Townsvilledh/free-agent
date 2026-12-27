"""Lille's Tra-ap producer engine (landed 1.0.84 from the boom-bap proof; host/external-compute render, Android carries the plan mirror): deterministic synthesis, planner-driven.

The producer skill's design: editable plan as source of truth, a
deterministic genre/arrangement engine compiles it. Lille chooses the
plan (tempo, key, chords, patterns, sections, seed); this engine
renders every sound from scratch — no samples, no third-party
generation, nothing licence-encumbered. Provenance is returned with
measured levels so a finish can claim only what was measured.
"""
import json
import math
import os
import subprocess

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter

SR = 44100


def _lp(x, cutoff, order=2):
    b, a = butter(order, cutoff / (SR / 2), btype="low")
    return lfilter(b, a, x)


def _hp(x, cutoff, order=2):
    b, a = butter(order, cutoff / (SR / 2), btype="high")
    return lfilter(b, a, x)


def _bp(x, lo, hi, order=2):
    b, a = butter(order, [lo / (SR / 2), hi / (SR / 2)], btype="band")
    return lfilter(b, a, x)


def _env(n, attack=0.002, decay=0.2):
    t = np.arange(n) / SR
    e = np.exp(-t / max(decay, 1e-4))
    a = min(n, int(attack * SR))
    if a > 1:
        e[:a] *= np.linspace(0, 1, a)
    return e


def _midi_freq(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _kick(rng):
    n = int(0.32 * SR)
    t = np.arange(n) / SR
    f = 45 + 115 * np.exp(-t / 0.012)
    phase = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(phase) * _env(n, 0.001, 0.09)
    click = _hp(rng.standard_normal(n), 1500) * _env(n, 0.0005, 0.004) * 0.5
    return _lp(body + click, 4000) * 1.0


def _snare(rng, ghost=False):
    n = int(0.22 * SR)
    noise = _bp(rng.standard_normal(n), 1200, 7500) * _env(n, 0.001, 0.055)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * 192 * t) * _env(n, 0.001, 0.045) * 0.7
    out = noise * 0.9 + body
    return out * (0.35 if ghost else 1.0)


def _hat(rng, open_hat=False):
    n = int((0.35 if open_hat else 0.05) * SR)
    noise = _hp(rng.standard_normal(n), 7500)
    return noise * _env(n, 0.0005, 0.12 if open_hat else 0.016) * 0.55


def _rhodes(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * freq * t)
            + 0.45 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.25)
            + 0.18 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t / 0.08))
    trem = 1 + 0.12 * np.sin(2 * np.pi * 4.5 * t)
    return _lp(tone * _env(n, 0.003, 0.55) * trem, 2800)


def _pluck(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 2 * t)
    return _lp(tone * _env(n, 0.002, 0.16), 3600)


def _bass(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * freq * t)
            + 0.35 * np.sin(2 * np.pi * freq * 2 * t)
            + 0.12 * np.sin(2 * np.pi * freq * 3 * t))
    tone = np.tanh(tone * 1.4)
    return _lp(tone * _env(n, 0.004, dur * 0.9), 700)


def _place(buf, sound, start, gain=1.0, pan=0.0):
    i = int(start * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sound))
    seg = sound[:j - i] * gain
    left = math.cos((pan + 1) * math.pi / 4)
    right = math.sin((pan + 1) * math.pi / 4)
    buf[i:j, 0] += seg * left
    buf[i:j, 1] += seg * right


DEFAULT_PLAN = {
    "title": "boom-bap-by-lille",
    "bpm": 90,
    "key": "A minor",
    "swing": 0.58,
    "seed": 27,
    # One chord per bar, MIDI notes (Rhodes voicing). Am7 Fmaj7 Cmaj7 G6.
    "chords": [[57, 60, 64, 67], [53, 57, 60, 64],
               [48, 55, 59, 64], [55, 59, 62, 64]],
    "bass_roots": [33, 29, 36, 31],
    "kick_steps": [0, 7, 10],
    "snare_steps": [4, 12],
    "ghost_steps": [15],
    "chop_steps": [0, 3, 6, 10, 12],
    "sections": [
        {"name": "intro", "bars": 4, "drums": 0, "bass": 0, "loop": 1, "extra": 0},
        {"name": "verse", "bars": 8, "drums": 1, "bass": 1, "loop": 1, "extra": 0},
        {"name": "hook", "bars": 8, "drums": 2, "bass": 1, "loop": 1, "extra": 1},
        {"name": "verse2", "bars": 8, "drums": 1, "bass": 1, "loop": 1, "extra": 0},
        {"name": "breakdown", "bars": 4, "drums": 0, "bass": 1, "loop": 1, "extra": 0},
        {"name": "hook2", "bars": 8, "drums": 2, "bass": 1, "loop": 1, "extra": 1},
        {"name": "outro", "bars": 4, "drums": 1, "bass": 0, "loop": 1, "extra": 0},
    ],
}


_NOTE = {"C":0,"C#":1,"Db":1,"D":2,"D#":3,"Eb":3,"E":4,"F":5,"F#":6,"Gb":6,
         "G":7,"G#":8,"Ab":8,"A":9,"A#":10,"Bb":10,"B":11}
_QUAL = {"": [0,4,7], "m": [0,3,7], "7": [0,4,7,10], "maj7": [0,4,7,11],
         "m7": [0,3,7,10], "6": [0,4,7,9], "m9": [0,3,7,10,14],
         "9": [0,4,7,10,14], "dim": [0,3,6], "sus4": [0,5,7]}

def _chord_notes(c):
    if isinstance(c, (list, tuple)):
        return [int(n) for n in c]
    name = str(c).strip()
    for root in sorted(_NOTE, key=len, reverse=True):
        if name.startswith(root):
            qual = name[len(root):] or ""
            iv = _QUAL.get(qual, _QUAL["m7"] if qual.startswith("m") else _QUAL["7"])
            base = 48 + _NOTE[root]
            if base < 53:
                base += 12
            return [base + i for i in iv]
    raise ValueError("unknown chord %r" % c)

def _steps(v, default):
    if not v:
        return default
    flat = []
    def walk(x):
        if isinstance(x, (list, tuple)):
            for y in x: walk(y)
        else:
            flat.append(float(x))
    walk(v)
    if flat and max(flat) <= 8 and any(f != int(f) for f in flat):
        flat = [f * 2 for f in flat]  # beat positions -> 16th steps
    out = sorted({int(round(f)) % 16 for f in flat})
    return out or default

def _normalise(plan):
    """Accept the planner dialects Lille actually writes: chord names,
    section type/duration, beat-position steps."""
    p = dict(plan or {})
    if p.get("chords"):
        p["chords"] = [_chord_notes(c) for c in p["chords"]]
    roots = p.get("bass_roots") or []
    if p.get("chords") and (len(roots) != len(p["chords"])
                            or any(int(r) < 12 for r in roots)):
        p["bass_roots"] = [c[0] - 24 for c in p["chords"]]
    for k in ("kick_steps", "snare_steps", "ghost_steps", "chop_steps"):
        if k in p:
            p[k] = _steps(p[k], DEFAULT_PLAN[k])
    if isinstance(p.get("swing"), (int, float)) and p["swing"] > 1:
        p["swing"] = p["swing"] / 100.0
    if isinstance(p.get("sections"), dict):
        p["sections"] = [{"name": k, "bars": (v.get("length") or v.get("bars") or 8)
                          if isinstance(v, dict) else v}
                         for k, v in p["sections"].items()]
    if p.get("sections"):
        secs = []
        for s in p["sections"]:
            if isinstance(s, str):
                s = {"name": s, "bars": 4 if s in ("intro", "outro", "breakdown") else 8}
            name = s.get("name") or s.get("type") or "verse"
            drums = s.get("drums")
            if drums is None:
                drums = 0 if name in ("intro", "breakdown") else (
                    2 if name in ("hook", "chorus") else 1)
            secs.append({"name": name,
                         "bars": int(s.get("bars") or s.get("duration") or s.get("length") or 8),
                         "drums": int(drums),
                         "bass": int(s.get("bass", 0 if name == "intro" else 1)),
                         "loop": int(s.get("loop", 1)),
                         "extra": int(s.get("extra", 1 if name in ("hook", "chorus") else 0))})
        p["sections"] = secs
    return p


def validate_plan(plan):
    p = dict(DEFAULT_PLAN)
    p.update(_normalise(plan))
    if not (60 <= float(p["bpm"]) <= 160):
        raise ValueError("bpm out of range 60-160")
    if not p["chords"] or any(len(c) < 2 for c in p["chords"]):
        raise ValueError("chords must be a list of note lists")
    if len(p["bass_roots"]) != len(p["chords"]):
        raise ValueError("bass_roots must match chords length")
    total_bars = sum(int(s["bars"]) for s in p["sections"])
    if not (8 <= total_bars <= 96):
        raise ValueError("total bars out of range 8-96")
    return p


def render(plan, out_wav):
    """Render the plan. Returns measured provenance dict."""
    p = validate_plan(plan)
    rng = np.random.default_rng(int(p["seed"]))
    bpm = float(p["bpm"])
    beat = 60.0 / bpm
    bar_dur = beat * 4
    step = beat / 4
    swing_delay = step * (float(p["swing"]) - 0.5) * 2
    total_bars = sum(int(s["bars"]) for s in p["sections"])
    dur = total_bars * bar_dur + 1.0
    buf = np.zeros((int(dur * SR), 2))

    kick, snare, ghost = _kick(rng), _snare(rng), _snare(rng, ghost=True)
    hat, ohat = _hat(rng), _hat(rng, open_hat=True)

    bar = 0
    section_map = []
    for sec in p["sections"]:
        section_map.append({"name": sec["name"], "start_bar": bar + 1,
                            "bars": int(sec["bars"])})
        for _ in range(int(sec["bars"])):
            t0 = bar * bar_dur
            ci = bar % len(p["chords"])
            chord = p["chords"][ci]
            if sec.get("loop"):
                for k, st in enumerate(p["chop_steps"]):
                    when = t0 + st * step + (swing_delay if st % 2 else 0)
                    for vi, note in enumerate(chord):
                        pan = -0.35 + 0.7 * vi / max(1, len(chord) - 1)
                        _place(buf, _rhodes(_midi_freq(note), step * 3.2),
                               when, gain=0.16, pan=pan)
            if sec.get("bass"):
                root = p["bass_roots"][ci]
                for st, semis in ((0, 0), (6, 0), (10, 7), (14, 12)):
                    when = t0 + st * step + (swing_delay if st % 2 else 0)
                    _place(buf, _bass(_midi_freq(root + semis), step * 3.4),
                           when, gain=0.5)
            if sec.get("drums"):
                for st in p["kick_steps"]:
                    _place(buf, kick, t0 + st * step, gain=0.95)
                if sec["drums"] >= 2:
                    _place(buf, kick, t0 + 14 * step, gain=0.7)
                for st in p["snare_steps"]:
                    _place(buf, snare, t0 + st * step, gain=0.8)
                for st in p["ghost_steps"]:
                    _place(buf, ghost, t0 + st * step + swing_delay, gain=0.8)
                for st in range(16):
                    when = t0 + st * step + (swing_delay if st % 2 else 0)
                    gain = 0.5 if st % 4 == 0 else 0.3
                    if sec["drums"] >= 2 and st in (2, 10):
                        _place(buf, ohat, when, gain=0.35, pan=0.25)
                    else:
                        _place(buf, hat, when, gain=gain, pan=0.2)
            if sec.get("extra"):
                scale = [0, 3, 5, 7, 10, 12, 15]
                base = chord[0] + 12
                for st in (2, 5, 9, 13):
                    note = base + scale[rng.integers(0, len(scale))]
                    when = t0 + st * step + swing_delay
                    _place(buf, _pluck(_midi_freq(int(note)), step * 2.4),
                           when, gain=0.14, pan=-0.3)
            bar += 1

    # Vinyl texture: filtered noise bed + crackle pops, whole track.
    noise = _lp(rng.standard_normal(len(buf)), 5200)
    noise = _hp(noise, 900)
    buf[:, 0] += noise * 0.012
    buf[:, 1] += _lp(rng.standard_normal(len(buf)), 5200) * 0.012
    pops = rng.random(len(buf)) < (2.2 / SR)
    idx = np.where(pops)[0]
    for i in idx:
        n = min(len(buf) - i, int(0.004 * SR))
        buf[i:i + n] += (rng.standard_normal((n, 2)) * 0.10
                         * _env(n, 0.0002, 0.0012)[:, None])

    # Outro fade over final 2 bars; gentle bus glue; master to -1 dBFS.
    fade_n = int(2 * bar_dur * SR)
    buf[-fade_n:] *= np.linspace(1, 0, fade_n)[:, None]
    buf = np.tanh(buf * 1.15) / np.tanh(1.15)
    peak = float(np.max(np.abs(buf))) or 1.0
    buf *= (10 ** (-1 / 20)) / peak
    peak = float(np.max(np.abs(buf)))
    rms = float(np.sqrt(np.mean(buf ** 2)))
    wavfile.write(out_wav, SR, (buf * 32767).astype(np.int16))
    return {
        "title": p["title"], "bpm": bpm, "key": p["key"],
        "swing": p["swing"], "seed": p["seed"],
        "chords_midi": p["chords"], "sections": section_map,
        "duration_s": round(len(buf) / SR, 2),
        "peak_dbfs": round(20 * math.log10(peak), 2),
        "rms_dbfs": round(20 * math.log10(rms), 2),
        "sample_rate": SR, "channels": 2,
        "sounds": ("kick/snare/hats/Rhodes/bass/pluck/vinyl all "
                   "synthesised from scratch by Lille's producer "
                   "engine; no samples, no third-party generation"),
        "master": "tanh bus glue, peak normalised to -1 dBFS, outro fade",
        "wav": os.path.basename(out_wav),
    }


def produce(task_dir, args):
    plan = args.get("plan") or {}
    if isinstance(plan, str):
        plan = json.loads(plan) if plan.strip().startswith("{") else {}
    if args.get("plan_file"):
        pf = args["plan_file"]
        if os.path.isabs(pf) or ".." in pf:
            return "error: plan_file must be sandbox-relative"
        with open(os.path.join(task_dir, pf)) as f:
            text = f.read()
        try:
            plan = json.loads(text)
        except ValueError:
            import ast
            plan = ast.literal_eval(text)
    out = args.get("out") or "boom-bap-by-lille.wav"
    if os.path.isabs(out) or ".." in out:
        return "error: out must be a sandbox-relative path"
    out_wav = os.path.join(task_dir, out)
    prov = render(plan, out_wav)
    mp3 = None
    ffmpeg = subprocess.run(["which", "ffmpeg"], capture_output=True,
                            text=True).stdout.strip()
    if ffmpeg:
        mp3_path = os.path.splitext(out_wav)[0] + ".mp3"
        r = subprocess.run(
            [ffmpeg, "-y", "-i", out_wav, "-codec:a", "libmp3lame",
             "-b:a", "192k", mp3_path], capture_output=True, text=True,
            timeout=120)
        if r.returncode == 0 and os.path.exists(mp3_path):
            mp3 = os.path.basename(mp3_path)
            prov["mp3"] = mp3
            prov["mp3_note"] = "ffmpeg encode of Lille's WAV master only"
    with open(os.path.join(task_dir, "PROVENANCE.json"), "w") as f:
        json.dump(prov, f, indent=2)
    return "PRODUCE_OK " + json.dumps(prov)
