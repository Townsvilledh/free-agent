"""Lille producer engine v2 (27 Dec 2026, after Ethuram's
discard of v1: "This is trash").

Diagnosis of v1, measured: 86% of energy below 250 Hz,
mids hollow (500 Hz-2 kHz = 2%), snare programmed off
beats 2 and 4, kick colliding with snare, identical
synth hits every bar (machine-gun), sine-only Rhodes
with no attack or body, bass not locked to the kick,
no layering, no room, no dynamics. Generic.

v2 craft, from boom-bap production research (MPC swing
54-62%, kick weight 100-150 Hz short, layered snare
crack+body, chops rearranged with choke groups, bass
locked to kick, dust bandpass, drum-bus saturation):
- Layered drums with per-hit variation pools (pitch,
  filter, gain jitter) — no two hits identical.
- Lille composes her own 2-bar "record" (Karplus-Strong
  piano strings + tine Rhodes + top line), slices it
  into 16 chops and replays them rearranged with choke
  groups, pitched down 2 semitones, dust-filtered.
  No samples, nothing licence-encumbered.
- Bass locked to kick steps, root-led, rests.
- Groove: swing on hats/ghosts/chops, snare laid back,
  kick humanised, velocity accents and ghost notes.
- Arrangement dynamics: filtered intro, drops, fills,
  breakdown, hook lift by addition.
- Mix: drum-bus saturation/compression, sidechain
  ducking, generated room reverb sends, mono low end.
- Judgement gate: measured against reference ranges
  dimension by dimension; generic = internal reject,
  produce() returns PRODUCE_GATE_FAIL and no track is
  presented.
"""
import json
import math
import os
import subprocess

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter, fftconvolve

SR = 44100


def _lp(x, c, o=2):
    b, a = butter(o, min(c, SR / 2 - 100) / (SR / 2), btype="low")
    return lfilter(b, a, x)


def _hp(x, c, o=2):
    b, a = butter(o, c / (SR / 2), btype="high")
    return lfilter(b, a, x)


def _bp(x, lo, hi, o=2):
    b, a = butter(o, [lo / (SR / 2), hi / (SR / 2)], btype="band")
    return lfilter(b, a, x)


def _env(n, attack=0.002, decay=0.2):
    t = np.arange(n) / SR
    e = np.exp(-t / max(decay, 1e-4))
    a = min(n, int(attack * SR))
    if a > 1:
        e[:a] *= np.linspace(0, 1, a)
    return e


def _mf(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _resample(x, ratio):
    """ratio>1 = pitch up/shorter (resample-style, MPC feel)."""
    n = max(16, int(len(x) / ratio))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)


# ---------- layered drum synthesis ----------
def _kick(rng):
    n = int(0.34 * SR)
    t = np.arange(n) / SR
    f = 47 + 128 * np.exp(-t / 0.011)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.0008, 0.105)
    knock = _bp(rng.standard_normal(n), 700, 2600) * _env(n, 0.0005, 0.018) * 0.55
    sub = np.sin(2 * np.pi * 53 * t) * _env(n, 0.002, 0.17) * 0.5
    click = _hp(rng.standard_normal(n), 3200) * _env(n, 0.0003, 0.003) * 0.35
    out = body + knock + sub + click
    return np.tanh(out * 1.5) / 1.5


def _snare(rng, ghost=False):
    n = int(0.26 * SR)
    t = np.arange(n) / SR
    snap = _bp(rng.standard_normal(n), 1600, 8200) * _env(n, 0.0006, 0.075)
    crack = _hp(rng.standard_normal(n), 5200) * _env(n, 0.0004, 0.02) * 0.5
    body = (np.sin(2 * np.pi * 191 * t) * 0.75
            + np.sin(2 * np.pi * 337 * t) * 0.4) * _env(n, 0.0008, 0.055)
    dust = _bp(rng.standard_normal(n), 900, 4200) * _env(n, 0.001, 0.13) * 0.22
    out = snap + crack + body + dust
    out = np.tanh(out * 1.35) / 1.35
    return out * (0.32 if ghost else 1.0)


def _hat(rng, open_hat=False):
    n = int((0.4 if open_hat else 0.07) * SR)
    t = np.arange(n) / SR
    metal = sum(np.sin(2 * np.pi * f * t) for f in
                (5873, 8451, 10231, 13417, 16203))
    metal = _hp(metal, 6800) * _env(n, 0.0004, 0.16 if open_hat else 0.02)
    noise = _hp(rng.standard_normal(n), 7600) * _env(
        n, 0.0004, 0.13 if open_hat else 0.018)
    return (metal * 0.32 + noise * 0.6)


def _shaker(rng):
    n = int(0.11 * SR)
    x = _bp(rng.standard_normal(n), 4200, 10500)
    e = np.sin(np.pi * np.arange(n) / n) ** 2
    return x * e * 0.5


def _pool(rng, maker, count=8, **kw):
    """Variation pool: no two hits identical."""
    out = []
    for _ in range(count):
        s = maker(rng, **kw)
        s = _resample(s, float(rng.uniform(0.985, 1.02)))
        s = _lp(s, float(rng.uniform(7500, 14000)))
        out.append(s * float(rng.uniform(0.9, 1.05)))
    return out


# ---------- Lille's own "record" for chopping ----------
def _ks_string(freq, dur, rng, bright=0.5):
    """Karplus-Strong plucked string: piano/guitar body."""
    n = int(dur * SR)
    period = max(2, int(SR / freq))
    buf = rng.standard_normal(period)
    buf = _lp(buf, 2500 + 4500 * bright)
    out = np.zeros(n)
    damp = 0.996 - 0.0015 * (220 / max(freq, 55))
    for i in range(n):
        out[i] = buf[i % period]
        nxt = buf[(i + 1) % period]
        buf[i % period] = damp * 0.5 * (buf[i % period] + nxt)
    return out * _env(n, 0.001, dur * 0.85)


def _rhodes(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tine = np.sin(2 * np.pi * freq * 3.98 * t) * np.exp(-t / 0.045) * 0.5
    body = (np.sin(2 * np.pi * freq * t)
            + 0.42 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.3)
            + 0.16 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t / 0.1))
    trem = 1 + 0.1 * np.sin(2 * np.pi * 4.3 * t)
    return _lp((body + tine) * _env(n, 0.002, 0.7) * trem, 3400)


def _bass_note(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * freq * t)
            + 0.45 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.12)
            + 0.18 * np.sin(2 * np.pi * freq * 3 * t) * np.exp(-t / 0.05))
    finger = _bp(np.random.default_rng(int(freq * 10)).standard_normal(n),
                 300, 1400) * _env(n, 0.001, 0.015) * 0.18
    return _lp(np.tanh((tone + finger) * 1.25) * _env(n, 0.003, dur * 0.75), 620)


def _place(buf, sound, start, gain=1.0, pan=0.0):
    i = int(start * SR)
    if i < 0 or i >= len(buf):
        return
    j = min(len(buf), i + len(sound))
    seg = sound[:j - i] * gain
    buf[i:j, 0] += seg * math.cos((pan + 1) * math.pi / 4)
    buf[i:j, 1] += seg * math.sin((pan + 1) * math.pi / 4)


DEFAULT_PLAN = {
    "title": "boom-bap-by-lille-v2", "bpm": 91, "key": "D minor",
    "swing": 0.58, "seed": 27,
    # Dm9-Gm9-Bbmaj7-A7b9 turnaround (deep-scout
    # progression B): rootless voicings, bass carries
    # roots D-G-Bb-A, voice-led in the record render.
    "chords": [[65, 69, 72, 76], [58, 62, 65, 69],
               [62, 65, 69, 72], [61, 64, 67, 70]],
    "bass_roots": [38, 43, 46, 45],
    "kick_steps": [0, 7, 10], "snare_steps": [4, 12],
    "ghost_steps": [14, 15], "chop_steps": list(range(16)),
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

_NOTE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
         "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
         "A#": 10, "Bb": 10, "B": 11}
_QUAL = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10],
         "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10], "6": [0, 4, 7, 9],
         "m9": [0, 3, 7, 10, 14], "9": [0, 4, 7, 10, 14],
         "dim": [0, 3, 6], "sus4": [0, 5, 7]}


def _chord_notes(c):
    if isinstance(c, (list, tuple)):
        return [int(n) for n in c]
    name = str(c).strip()
    for root in sorted(_NOTE, key=len, reverse=True):
        if name.startswith(root):
            qual = name[len(root):] or ""
            iv = _QUAL.get(qual, _QUAL["m7"] if qual.startswith("m")
                           else _QUAL["7"])
            base = 57 + _NOTE[root]
            return [base + i for i in iv]
    raise ValueError("unknown chord %r" % c)


def _steps(v, default):
    if not v:
        return default
    flat = []

    def walk(x):
        if isinstance(x, (list, tuple)):
            for y in x:
                walk(y)
        else:
            flat.append(float(x))
    walk(v)
    if flat and max(flat) <= 8 and any(f != int(f) for f in flat):
        flat = [f * 2 for f in flat]
    return sorted({int(round(f)) % 16 for f in flat}) or default


def _normalise(plan):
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
                         "bars": int(s.get("bars") or s.get("duration")
                                     or s.get("length") or 8),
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
    total = sum(int(s["bars"]) for s in p["sections"])
    if not (8 <= total <= 96):
        raise ValueError("total bars out of range 8-96")
    return p


def _voice_lead(prev, chord):
    """Keep common tones, move each voice the shortest
    distance (scout law: moves <=2 semitones where the
    harmony allows, top note sings a line)."""
    if not prev:
        return list(chord)
    # Common tones stay exactly; other voices take the
    # octave nearest the previous voicing's centre so
    # register never climbs bar over bar.
    centre = sum(prev) / len(prev)
    out = []
    for note in chord:
        if note in prev:
            out.append(note)
            continue
        cands = [note - 12, note, note + 12]
        out.append(min(cands,
                       key=lambda c: abs(c - centre)))
    return sorted(out)


def _render_record(p, rng, step):
    """Lille's own record: the FULL progression, one bar
    per chord, voice-led, with a melody line over the
    changes. Sliced per bar by the chop stage so
    rearrangement never scrambles harmony."""
    bar = step * 16
    chords = p["chords"]
    rec = np.zeros((int(bar * len(chords) * SR), 2))
    stab_patterns = ([0, 6, 10], [0, 3, 8, 11],
                     [0, 6, 11, 14], [0, 8, 14])
    prev = None
    for b, chord in enumerate(chords):
        voicing = _voice_lead(prev, chord)
        prev = voicing
        stabs = stab_patterns[b % len(stab_patterns)]
        for st in stabs:
            when = b * bar + st * step
            for vi, note in enumerate(voicing):
                pan = -0.4 + 0.8 * vi / max(1, len(voicing) - 1)
                _place(rec, _ks_string(_mf(note), step * 6, rng),
                       when + vi * 0.006, gain=0.34, pan=pan)
                _place(rec, _rhodes(_mf(note - 12), step * 7),
                       when, gain=0.22, pan=-pan * 0.6)
        # Melody: chord-tone line with contour — top
        # voice extended, rests, a passing tone into the
        # next bar. Not a fixed arp.
        top = voicing[-1] + 12
        line = [(2, top), (5, voicing[-2] + 12),
                (8, top + (3 if b % 2 else -2)),
                (11, voicing[-1] + 12),
                (14, voicing[0] + 19)]
        for st, note in line:
            _place(rec, _ks_string(_mf(note), step * 5, rng,
                                   bright=0.85),
                   b * bar + st * step, gain=0.26, pan=0.25)
    for c in range(2):
        x = _hp(rec[:, c], 130)
        x = _lp(x, 6800)
        rec[:, c] = np.tanh(x * 1.6) / 1.6
    tt = np.arange(len(rec)) / SR
    warp = tt + 0.0012 * np.sin(2 * np.pi * 0.6 * tt)
    for c in range(2):
        rec[:, c] = np.interp(warp * SR, np.arange(len(rec)), rec[:, c])
    return rec


# Chop rearrangements per 4-bar group: phrase replayed as
# new melody, never straight-looped (v1's monotony fault).
_CHOP_PATTERNS = [
    [0, 1, 2, 3, 6, 5, 4, 7, 8, 9, 10, 11, 14, 13, 12, 15],
    [0, 0, 2, 3, 4, 5, 6, 7, 8, 8, 10, 11, 12, 13, 14, 7],
    [8, 9, 10, 11, 14, 13, 12, 15, 0, 1, 2, 3, 6, 5, 4, 7],
    [0, 1, 2, 2, 4, 5, 6, 6, 8, 9, 10, 10, 12, 13, 14, 15],
]


# --- Humanisation (27 Dec v2 grade: zeros-and-ones).
# Structured deviation, never white noise: per-voice
# truncated-normal jitter, bar phrase drift shared by
# the kit, velocity accents. Spec:
# specs/2026-12-27-producer-humanisation.md
_JITTER_MS = {"kick": 4, "snare": 5, "ghost": 7,
              "hat": 5, "hat16": 7, "ohat": 6,
              "shaker": 8, "chop": 6, "fill": 7}


def _human(rng, voice):
    sigma = _JITTER_MS.get(voice, 5) / 1000.0
    return float(np.clip(rng.normal(0, sigma),
                         -2.5 * sigma, 2.5 * sigma))


_SAMPLE_KIT = os.path.expanduser(
    "~/workspace/tra-ap/lille-sounds/drums/big-rusty")


def _load_kit(rng):
    """CC0 Big Rusty Drums velocity layers x round
    robins, if the library is present. Returns
    {voice: [(layer, [sounds])]} or {} — synth pools
    remain the fallback, provenance names which."""
    import glob
    kit = {}
    voices = {"kick": "kick/kick_vl*_rr*.wav",
              "snare": "snare/snare_center_vl*_rr*.wav",
              "hat": "hat-closed/hat_closed_vl*_rr*.wav",
              "ohat": "hat-open/*.wav"}
    for voice, pat in voices.items():
        layers = {}
        for path in sorted(glob.glob(
                os.path.join(_SAMPLE_KIT, pat))):
            import re as _re
            m = _re.search(r"_vl(\d+)_", path)
            layer = int(m.group(1)) if m else 5
            try:
                rate, data = wavfile.read(path)
            except Exception:
                continue
            x = data.astype(float) / 32768.0
            if x.ndim > 1:
                x = x.mean(axis=1)
            layers.setdefault(layer, []).append(x)
        if layers:
            kit[voice] = sorted(layers.items())
    return kit


def _kit_pick(rng, kit, voice, velocity):
    """Velocity 0..1 -> nearest layer, random round
    robin. Layer levels are as recorded; caller
    gain-stages, never normalises layers flat."""
    layers = kit.get(voice)
    if not layers:
        return None
    top = layers[-1][0]
    want = max(layers[0][0], velocity * top)
    layer = min(layers, key=lambda kv: abs(kv[0] - want))
    sounds = layer[1]
    return sounds[int(rng.integers(0, len(sounds)))]


def render(plan, out_wav):
    p = validate_plan(plan)
    seed = p["seed"]
    if not isinstance(seed, (int, float)):
        seed = abs(hash(str(seed))) % 100000
    p["seed"] = int(seed)
    rng = np.random.default_rng(int(seed))
    bpm = float(p["bpm"])
    beat = 60.0 / bpm
    bar_dur = beat * 4
    step = beat / 4
    swing_delay = step * (float(p["swing"]) - 0.5) * 2
    total_bars = sum(int(s["bars"]) for s in p["sections"])
    dur = total_bars * bar_dur + 1.2
    n = int(dur * SR)
    drums = np.zeros((n, 2))
    music = np.zeros((n, 2))
    kick_env = np.zeros(n)

    kicks = _pool(rng, _kick)
    snares = _pool(rng, _snare)
    ghosts = _pool(rng, _snare, ghost=True)
    hats = _pool(rng, _hat)
    ohats = _pool(rng, _hat, open_hat=True)
    shakers = _pool(rng, _shaker)
    pick = lambda pool: pool[int(rng.integers(0, len(pool)))]
    kit = _load_kit(rng) if p.get("use_samples", True) else {}
    drift = 0.0  # phrase drift, seconds, kit-wide

    record = _render_record(p, rng, step)
    chop_len = int(step * SR)
    # Per-bar chop sets: rearrangement stays inside the
    # bar's own chord, so the progression is heard bar
    # by bar exactly as the bass walks it.
    chops_by_bar = []
    for b in range(len(p["chords"])):
        bar_chops = []
        for i in range(16):
            start = (b * 16 + i) * chop_len
            seg = record[start:start + 2 * chop_len].copy()
            if len(seg) < 2 * chop_len:
                seg = np.pad(seg, ((0, 2 * chop_len - len(seg)), (0, 0)))
            bar_chops.append(seg)
        chops_by_bar.append(bar_chops)

    hat_vels = []
    bar = 0
    section_map = []
    for sec in p["sections"]:
        section_map.append({"name": sec["name"], "start_bar": bar + 1,
                            "bars": int(sec["bars"]),
                            "energy": {"intro": 3, "verse": 6,
                                       "verse2": 6, "hook": 9,
                                       "hook2": 10, "chorus": 9,
                                       "breakdown": 4,
                                       "outro": 3}.get(
                                           sec["name"], 6),
                            "drums": sec.get("drums"),
                            "bass": sec.get("bass"),
                            "extra": sec.get("extra")})
        drift *= 0.5  # section boundary reset
        for sb in range(int(sec["bars"])):
            drift = float(np.clip(
                drift + rng.normal(0, 0.0015),
                -0.006, 0.006))
            t0 = bar * bar_dur + drift
            ci = bar % len(p["chords"])
            chord = p["chords"][ci]
            last_bar = sb == int(sec["bars"]) - 1
            fill = last_bar and sec.get("drums") and sec["name"] != "outro"
            pattern = _CHOP_PATTERNS[(bar // 2) % len(_CHOP_PATTERNS)]
            sec_gain = {"intro": 0.55, "verse": 0.85,
                        "verse2": 0.9, "hook": 1.05,
                        "hook2": 1.1, "chorus": 1.05,
                        "breakdown": 0.45,
                        "outro": 0.6}.get(sec["name"], 0.9)
            if sec.get("loop"):
                gain = 0.95 * sec_gain
                prev_end = None
                for st in range(16):
                    if fill and st >= 12:
                        continue  # drop before the fill/next section
                    when = (t0 + st * step + (swing_delay if st % 2 else 0)
                            + _human(rng, "chop"))
                    seg = chops_by_bar[ci][pattern[st]] * gain
                    i = max(0, int(when * SR))
                    if i >= n:
                        continue
                    if prev_end is not None and i < prev_end:
                        fade = min(prev_end - i, int(0.012 * SR))
                        music[i - fade:i] *= np.linspace(1, 0, fade)[:, None]
                    j = min(n, i + len(seg))
                    music[i:j] += seg[:j - i]
                    prev_end = j
            kick_jitter = {st: _human(rng, "kick")
                           for st in p["kick_steps"]}
            if sec.get("bass"):
                root = p["bass_roots"][ci]
                notes = [(p["kick_steps"][0], 0)]
                for st in p["kick_steps"][1:]:
                    notes.append((st, 0))
                nxt = p["bass_roots"][(ci + 1) % len(p["chords"])]
                approach = ((nxt - root + 6) % 12) - 6
                notes.append((14, approach if approach
                              else (7 if bar % 2 else 12)))
                for st, semis in notes:
                    if st in p["snare_steps"]:
                        continue
                    when = t0 + st * step + kick_jitter.get(st, 0)
                    _place(music, _bass_note(_mf(root + semis), step * 3.2),
                           when, gain=0.27 * sec_gain)
            if sec.get("drums"):
                for st in p["kick_steps"]:
                    if st in p["snare_steps"]:
                        continue
                    when = t0 + st * step + kick_jitter.get(st, 0)
                    kvel = float(np.clip(
                        rng.normal(0.92, 0.07), 0.7, 1.0))
                    ksnd = _kit_pick(rng, kit, "kick", kvel)
                    _place(drums, ksnd if ksnd is not None
                           else pick(kicks), when,
                           gain=sec_gain * (0.82 * kvel
                           if ksnd is None else 1.15 * kvel))
                    # Human jitter can push the first
                    # kick before sample 0; clamp or the
                    # envelope slice shape breaks.
                    i = max(0, int(when * SR))
                    m = min(n, i + int(0.22 * SR))
                    kick_env[i:m] = np.maximum(
                        kick_env[i:m],
                        np.exp(-np.arange(m - i) / (0.05 * SR)))
                if sec["drums"] >= 2:
                    _place(drums, pick(kicks),
                           t0 + 14 * step + _human(rng, "kick"),
                           gain=0.75)
                for st in p["snare_steps"]:
                    svel = float(np.clip(
                        rng.normal(0.95, 0.06), 0.78, 1.0))
                    ssnd = _kit_pick(rng, kit, "snare", svel)
                    _place(drums, ssnd if ssnd is not None
                           else pick(snares),
                           t0 + st * step + 0.008
                           + _human(rng, "snare"),
                           gain=sec_gain * (1.05 * svel
                           if ssnd is None else 1.5 * svel))
                for st in p["ghost_steps"]:
                    gsnd = _kit_pick(rng, kit, "snare", 0.18)
                    _place(drums, gsnd if gsnd is not None
                           else pick(ghosts),
                           t0 + st * step + swing_delay
                           + _human(rng, "ghost"),
                           gain=0.8 if gsnd is None else 1.6)
                for st in range(16):
                    when = (t0 + st * step
                            + (swing_delay if st % 2 else 0)
                            + _human(rng, "hat16" if st % 2
                                     else "hat"))
                    vel = (0.95 if st % 4 == 0 else
                           0.62 if st % 2 == 0 else 0.42)
                    vel *= float(rng.uniform(0.85, 1.1))
                    hat_vels.append(vel)
                    if sec["drums"] >= 2 and st in (2, 10):
                        osnd = _kit_pick(rng, kit, "ohat", vel)
                        _place(drums, osnd if osnd is not None
                               else pick(ohats), when,
                               gain=vel * (0.5 if osnd is None
                                           else 0.8), pan=0.25)
                    else:
                        hsnd = _kit_pick(rng, kit, "hat", vel)
                        _place(drums, hsnd if hsnd is not None
                               else pick(hats), when,
                               gain=vel * (0.55 if hsnd is None
                                           else 0.9), pan=0.18)
                    if sec.get("extra"):
                        _place(drums, pick(shakers),
                               when + step / 2
                               + _human(rng, "shaker"),
                               gain=0.22, pan=-0.25)
                if fill:
                    for k, st in enumerate((12, 13, 14, 15)):
                        _place(drums, pick(ghosts),
                               t0 + st * step + swing_delay
                               + _human(rng, "fill"),
                               gain=0.5 + 0.18 * k)
            if sec.get("extra"):
                for vi, note in enumerate(chord):
                    _place(music, _rhodes(_mf(note + 12), step * 8),
                           t0 + vi * 0.008, gain=0.10,
                           pan=-0.3 + 0.2 * vi)
            bar += 1

    # Mix stage: carve mud 200-500Hz from the music so
    # kick/bass own the low end and the vocal band
    # stays open; lows mono (kick+bass centre law).
    for c in range(2):
        mud = _bp(music[:, c], 200, 500)
        music[:, c] -= mud * 0.45
    low = _lp((music[:, 0] + music[:, 1]) / 2, 140)
    for c in range(2):
        music[:, c] = _hp(music[:, c], 140) + low
    # Sidechain: music ducks under the kick.
    duck = 1 - 0.38 * kick_env
    music *= duck[:, None]
    # Drum bus: saturation + glue compression.
    drums = np.tanh(drums * 1.45) / 1.45
    env_f = _lp(np.abs(drums).max(axis=1), 24)
    gain_red = 1 / (1 + 2.2 * np.maximum(env_f - 0.55, 0))
    drums *= gain_red[:, None]
    # Parallel crush blended under dry drums (punch
    # without flattening transients).
    crush = np.tanh(drums * 3.2) / 3.2
    drums = drums * 0.82 + crush * 0.35
    music[:,0]+= _hp(music[:,0],1800)*0.55; music[:,1]+= _hp(music[:,1],1800)*0.55
    buf = drums * 0.88 + music
    # Room: generated stereo impulse, snare/chop send level.
    ir_len = int(0.32 * SR)
    ir = rng.standard_normal((ir_len, 2)) * np.exp(
        -np.arange(ir_len) / (0.09 * SR))[:, None]
    ir = _bp(ir[:, 0], 500, 5200), _bp(ir[:, 1], 500, 5200)
    wet = np.stack([fftconvolve(buf[:, 0], ir[0])[:n],
                    fftconvolve(buf[:, 1], ir[1])[:n]], axis=1)
    wet /= (np.abs(wet).max() or 1)
    for c in range(2):  # reverb return HP/LP law
        wet[:, c] = _lp(_hp(wet[:, c], 220), 7500)
    buf += wet * 0.05
    # Vinyl bed, quieter than v1.
    noise = _hp(_lp(rng.standard_normal(n), 9000), 300)
    buf[:, 0] += noise * 0.0035
    buf[:, 1] += _hp(_lp(rng.standard_normal(n), 9000), 300) * 0.0035
    # Intro filter sweep + outro fade.
    intro_n = int(2 * bar_dur * SR)
    sweep = _lp(buf[:intro_n, 0], 900), _lp(buf[:intro_n, 1], 900)
    mix = np.linspace(0.25, 1, intro_n)[:, None]
    buf[:intro_n] = buf[:intro_n] * mix + np.stack(sweep, axis=1) * (1 - mix)
    fade_n = int(2 * bar_dur * SR)
    buf[-fade_n:] *= np.linspace(1, 0, fade_n)[:, None]
    # Master: RMS -18.6 dBFS (ears-measured ~-14 LUFS), ceiling -1.
    rms = float(np.sqrt(np.mean(buf ** 2))) or 1
    buf *= (10 ** (-18.6 / 20)) / rms
    buf = np.tanh(buf * 1.12) / np.tanh(1.12)
    peak = float(np.max(np.abs(buf))) or 1
    if peak > 10 ** (-1 / 20):
        buf *= (10 ** (-1 / 20)) / peak
    peak = float(np.max(np.abs(buf)))
    rms = float(np.sqrt(np.mean(buf ** 2)))
    wavfile.write(out_wav, SR, (buf * 32767).astype(np.int16))
    gate = quality_gate(buf, p, hat_vels, bar_dur)
    return {
        "title": p["title"], "bpm": bpm, "key": p["key"],
        "swing": p["swing"], "seed": p["seed"],
        "chords_midi": p["chords"], "sections": section_map,
        "duration_s": round(len(buf) / SR, 2),
        "peak_dbfs": round(20 * math.log10(peak), 2),
        "rms_dbfs": round(20 * math.log10(rms), 2),
        "sample_rate": SR, "channels": 2,
        "sounds": (("CC0 Big Rusty Drums velocity-layer/round-robin "
                    "kit + " if kit else "layered synth drums + ")
                   + "structured humanisation (per-voice jitter, "
                   "phrase drift, velocity accents), Lille's own "
                   "full-progression record chopped per bar and "
                   "groups, kick-locked bass; music synthesised from "
                   "scratch, drums CC0 kit or synth pools as named, "
                   "no third-party generation"),
        "master": "drum-bus saturation/compression, sidechain duck, "
                  "room send, soft ceiling -1 dBFS",
        "gate": gate,
        "provenance": classify_source(None),
        # render() is internal: a file existing is not a
        # presentable track, and the quality gate alone
        # does not judge harmonic movement or
        # arrangement dynamics on the actual file. Only
        # produce() may present, after the full
        # presentation gate; a render is never
        # presentable on its own.
        "presentable": False,
        "presentation_status": (
            "internal render only; produce() must pass "
            "presentation_gate on every dimension "
            "before anything is presented"),
        "wav": os.path.basename(out_wav),
    }


# ---------- genre bars (1.0.92, internal only) ----------
# Per-genre pocket bars judged before presentation.
# A plan naming a genre is judged by that genre's
# tempo/swing/backbeat grammar, not boom bap's; an
# unknown genre fails closed (no bar = no present).
# These bars never lower the presentation standard:
# ears + blind calibration + Ethuram grade still
# decide, and no proof is presented until musical.
GENRE_BARS = {
    "boom-bap": {"bpm": (84, 98), "swing": (0.54, 0.65),
                 "snare_steps": (4, 12),
                 "label": "MPC pocket"},
    "hip-hop": {"bpm": (80, 105), "swing": (0.50, 0.65),
                "snare_steps": (4, 12),
                "label": "hip-hop pocket"},
    "trap": {"bpm": (130, 160), "swing": (0.50, 0.54),
             "snare_steps": (8,),
             "label": "trap half-time pocket"},
    "afrobeats": {"bpm": (95, 115), "swing": (0.52, 0.60),
                  "snare_steps": (4, 12),
                  "label": "afrobeats pocket"},
    "amapiano": {"bpm": (108, 115), "swing": (0.50, 0.56),
                 "snare_steps": (4, 12),
                 "label": "amapiano pocket"},
    "reggae": {"bpm": (65, 85), "swing": (0.52, 0.60),
               "snare_steps": (8,),
               "label": "one-drop pocket"},
    "dancehall": {"bpm": (90, 110), "swing": (0.50, 0.56),
                  "snare_steps": (4, 12),
                  "label": "dancehall pocket"},
    "rnb": {"bpm": (60, 90), "swing": (0.55, 0.65),
            "snare_steps": (4, 12),
            "label": "R&B pocket"},
    "pop": {"bpm": (90, 130), "swing": (0.50, 0.58),
            "snare_steps": (4, 12),
            "label": "pop pocket"},
    "gospel": {"bpm": (70, 110), "swing": (0.52, 0.62),
               "snare_steps": (4, 12),
               "label": "gospel pocket"},
    "electronic": {"bpm": (118, 130), "swing": (0.50, 0.56),
                   "snare_steps": (4, 12),
                   "label": "four-floor pocket"},
}
_GENRE_ALIASES = {"boom bap": "boom-bap", "hip hop": "hip-hop",
                  "rap": "hip-hop", "r&b": "rnb",
                  "afrobeat": "afrobeats"}


def genre_bar(plan):
    """(genre, bar or None). Default boom-bap (the
    engine's proven grammar); unknown = None so
    gates fail closed by name."""
    raw = str((plan or {}).get("genre")
              or "boom-bap").strip().lower()
    genre = _GENRE_ALIASES.get(raw, raw)
    return genre, GENRE_BARS.get(genre)


def _genre_problems(p, add):
    genre, bar = genre_bar(p)
    if bar is None:
        add("groove_pocket",
            f"unknown genre '{genre}': no internal "
            "genre bar, presentation refused until "
            "a bar is researched and encoded")
        return genre
    lo, hi = bar["bpm"]
    if not (lo <= float(p["bpm"]) <= hi):
        add("groove_pocket",
            f"{genre} tempo outside {lo}-{hi} BPM "
            f"{bar['label']}")
    slo, shi = bar["swing"]
    if not (slo <= float(p["swing"]) <= shi):
        add("groove_pocket",
            f"swing outside {genre} {bar['label']} "
            f"{int(slo*100)}-{int(shi*100)}%")
        add("humanisation",
            f"swing outside {genre} {bar['label']}: "
            "grid feel, zeros-and-ones risk")
    need = set(bar["snare_steps"])
    if not need <= set(p["snare_steps"]):
        add("groove_pocket",
            f"{genre} snare must land on steps "
            f"{sorted(need)}"
            + (" (beats 2 and 4)"
               if need == {4, 12} else ""))
        add("drum_weight",
            f"snare off the {genre} backbeat steps "
            f"{sorted(need)}: weight missing")
    return genre

def quality_gate(buf, p, hat_vels, bar_dur):
    """Producer judgement gate vs reference ranges, dimension
    by dimension. Generic = reject; reasons named under the
    canonical presentation dimensions (groove_pocket,
    drum_weight, bass_lock, humanisation, mix_bands).
    Harmonic movement and arrangement dynamics are judged
    by ears.producer_gate on the rendered file and merged
    in presentation_gate() -- plan numbers alone never
    prove a progression was audible."""
    mono = buf.mean(axis=1)
    seg = mono[int(20 * SR):int(80 * SR)] if len(mono) > 80 * SR else mono
    f = np.fft.rfftfreq(len(seg), 1 / SR)
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
    tot = spec[(f >= 20) & (f < 16000)].sum() or 1
    bands = {}
    for name, lo, hi in (("sub_kick", 20, 120), ("low_mid", 120, 500),
                         ("mids", 500, 2000), ("presence", 2000, 8000),
                         ("air", 8000, 16000)):
        bands[name] = round(100 * spec[(f >= lo) & (f < hi)].sum() / tot, 1)
    peak = float(np.abs(buf).max()) or 1
    # 1.0.89 internal iteration: crest measured on the
    # active section (seg), not whole file — intro
    # sweep + outro fade drag whole-file RMS down and
    # failed musical takes at 17.0-17.1dB on fade
    # maths, not dynamics. Ceiling still whole-file.
    seg_peak = float(np.abs(seg).max()) or 1
    seg_rms = float(np.sqrt(np.mean(seg ** 2))) or 1
    crest = 20 * math.log10(seg_peak / seg_rms)
    bar_n = int(bar_dur * SR)
    corrs = []
    start = int(16 * SR)
    bars = [mono[start + i * bar_n:start + (i + 1) * bar_n]
            for i in range(8)]
    for a, b in zip(bars, bars[1:]):
        if len(a) == len(b) == bar_n and a.std() and b.std():
            corrs.append(float(np.corrcoef(a, b)[0, 1]))
    hat_cv = (float(np.std(hat_vels) / np.mean(hat_vels))
              if hat_vels else 0.0)
    dim_problems = {}

    def add(dimension, problem):
        dim_problems.setdefault(dimension, []).append(problem)

    _genre_problems(p, add)
    kick_anchor = 0 in p["kick_steps"]
    collision = bool(set(p["kick_steps"]) & set(p["snare_steps"]))
    if not kick_anchor:
        add("groove_pocket",
            "kick must anchor the downbeat (step 0)")
        add("bass_lock",
            "no kick on the downbeat for the bass to "
            "lock to")
    if collision:
        add("groove_pocket", "kick collides with snare")
        add("bass_lock",
            "kick collides with snare: bass notes on "
            "colliding steps are skipped, bass unglued "
            "from the kick (v1 fault)")
    # Bass lock, plan side: the engine places bass on
    # kick steps, so the plan must give it roots in
    # bass register and sections where bass plays.
    roots = [int(r) for r in (p.get("bass_roots") or [])]
    if len(roots) != len(p.get("chords") or []):
        add("bass_lock",
            "bass_roots do not match the chord count: "
            "bass cannot walk the progression")
    if roots and not all(24 <= r <= 55 for r in roots):
        add("bass_lock",
            f"bass roots {roots} outside bass register "
            f"(MIDI 24-55): no low-end lock")
    if not any(int(s.get("bass") or 0)
               for s in (p.get("sections") or [])):
        add("bass_lock",
            "no section has bass enabled: nothing locks "
            "to the kick")
    if bands["sub_kick"] > 58:
        add("mix_bands",
            f"low end swamps mix: {bands['sub_kick']}% <120Hz")
        add("drum_weight",
            f"low end swamps the drums: "
            f"{bands['sub_kick']}% <120Hz, kick weight "
            f"buried in sub (v1 fault)")
    if bands["mids"] < 6:
        add("mix_bands",
            f"hollow mids: {bands['mids']}% 500Hz-2kHz (v1 fault)")
    if bands["presence"] < 4:
        add("mix_bands",
            f"no presence/crack: {bands['presence']}% 2-8kHz")
        add("drum_weight",
            f"no snare crack: presence "
            f"{bands['presence']}% 2-8kHz (<4)")
    if not (8 <= crest <= 17):
        add("drum_weight",
            f"crest factor {crest:.1f}dB outside 8-17: "
            f"transients crushed or weightless")
    if not corrs:
        # Fail closed: monotony never measured is
        # monotony unproven (short/silent buffers used
        # to skip this line entirely).
        add("humanisation",
            "bar-to-bar variation unmeasured: no "
            "comparable bars, loop monotony unproven")
    elif float(np.mean(corrs)) > 0.82:
        add("humanisation", "loop monotony: bars near-identical")
    if hat_cv < 0.15:
        add("humanisation",
            "hat velocity flat: machine-gun groove")
    if peak > 10 ** (-0.8 / 20):
        add("mix_bands", "peak over -0.8 dBFS ceiling")
    measured = {
        "bands_pct": bands, "crest_db": round(crest, 1),
        "bar_corr_mean": (round(float(np.mean(corrs)), 3)
                          if corrs else None),
        "hat_velocity_cv": round(hat_cv, 3),
        "bpm": float(p["bpm"]), "swing": float(p["swing"]),
        "kick_steps": list(p["kick_steps"]),
        "snare_steps": list(p["snare_steps"]),
        "bass_roots": roots}
    dimensions = {}
    for name in ("groove_pocket", "drum_weight",
                 "bass_lock", "humanisation", "mix_bands"):
        probs = dim_problems.get(name, [])
        dimensions[name] = {
            "status": "fail" if probs else "pass",
            "pass": not probs, "problems": probs,
            "measured": measured}
    problems = []
    for probs in dim_problems.values():
        for pr in probs:
            if pr not in problems:
                problems.append(pr)
    return {"pass": not problems, "problems": problems,
            "dimensions": dimensions,
            "failed_dimensions": [
                name for name, dim in dimensions.items()
                if not dim["pass"]],
            "bands_pct": bands, "crest_db": round(crest, 1),
            "bar_corr_mean": measured["bar_corr_mean"],
            "hat_velocity_cv": round(hat_cv, 3)}


# ---------- Suno/reference presentation gate ----------
# Canonical dimensions Ethuram's bar is judged on, by
# name, fail-closed. A take below bar on ANY dimension
# is internal iteration, never a proof presented to
# him. His discard outranks a rubric pass; companion
# (ACE-Step/HeartMuLa) audio is labelled companion
# rendering and is never Lille synthesis.
PRESENTATION_DIMENSIONS = (
    "groove_pocket", "drum_weight", "bass_lock",
    "harmonic_movement_audible", "arrangement_dynamics",
    "humanisation", "mix_bands")

_COMPANION_ENGINES = (
    ("ace-step", "ACE-Step"), ("acestep", "ACE-Step"),
    ("ace step", "ACE-Step"),
    ("heartmula", "HeartMuLa"),
    ("heartlib", "HeartMuLa"),
    ("heart mula", "HeartMuLa"))
_THIRD_PARTY_MARKERS = (
    "suno", "udio", "musicgen", "yue", "third-party",
    "third party", "external ai", "companion")
_LILLE_MARKERS = (
    "lille", "own synthesis", "own-synthesis",
    "code-driven dsp", "cc0", "big rusty",
    "synth pool", "symbolic")


def classify_source(source=None):
    """Provenance classification, fail-closed.

    Returns {kind, engine, lille_synthesis, label}.
    kind is lille_synthesis only for Lille's own
    engine (or no source stated, which is this
    engine's invariant); ACE-Step/HeartMuLa and any
    companion/third-party source is companion
    rendering, labelled as such, never Lille
    synthesis; an unrecognised stated source is
    unknown and unpresentable until labelled."""
    text = ""
    if isinstance(source, dict):
        text = " ".join(
            str(source.get(k) or "") for k in
            ("engine", "source", "render_engine",
             "provenance", "sounds", "kind", "label"))
    elif source:
        text = str(source)
    low = text.lower()
    for marker, engine in _COMPANION_ENGINES:
        if marker in low:
            return {
                "kind": "companion_rendering",
                "engine": engine,
                "lille_synthesis": False,
                "label": (
                    f"Companion rendering ({engine}) — "
                    f"generated audio, never Lille "
                    f"synthesis, never presented as "
                    f"Lille's own production")}
    if any(m in low for m in _THIRD_PARTY_MARKERS):
        return {
            "kind": "companion_rendering",
            "engine": "companion/third-party",
            "lille_synthesis": False,
            "label": (
                "Companion/third-party rendering — "
                "generated audio, never Lille synthesis, "
                "never presented as Lille's own "
                "production")}
    if not low.strip() or any(
            m in low for m in _LILLE_MARKERS):
        return {
            "kind": "lille_synthesis",
            "engine": "Lille producer engine",
            "lille_synthesis": True,
            "label": (
                "Lille synthesis: own composition, "
                "synth/CC0-kit sounds as named in "
                "provenance, no third-party generation")}
    return {
        "kind": "unknown", "engine": text.strip(),
        "lille_synthesis": False,
        "label": (
            f"Unknown source {text.strip()!r}: "
            f"provenance unproven, not presentable as "
            f"Lille synthesis until labelled")}


def _normalise_grade(grade):
    """Ethuram/user grade -> keep/discard/None.
    Trash/reject/fail are discards. Unknown grade
    text is not silently read as a keep."""
    if grade is None:
        return None
    if isinstance(grade, dict):
        grade = (grade.get("decision") or grade.get("grade")
                 or grade.get("verdict") or "")
    text = str(grade).strip().lower()
    if text in ("discard", "trash", "reject", "rejected",
                "fail", "failed", "no"):
        return "discard"
    if text in ("keep", "pass", "passed", "yes"):
        return "keep"
    return None


def _plan_dimension_problems(p):
    """Plan-side dimension faults, by name. Audible
    proof still comes from the ears; this catches a
    v1-style plan before/without a render."""
    out = {}

    def add(dimension, problem):
        out.setdefault(dimension, []).append(problem)

    _genre_problems(p, add)
    if 0 not in p["kick_steps"]:
        add("groove_pocket",
            "kick must anchor the downbeat (step 0)")
        add("bass_lock",
            "no kick on the downbeat for the bass to "
            "lock to")
    if set(p["kick_steps"]) & set(p["snare_steps"]):
        add("groove_pocket", "kick collides with snare")
        add("bass_lock",
            "kick collides with snare: bass unglued "
            "from the kick (v1 fault)")
    roots = [int(r) for r in (p.get("bass_roots") or [])]
    if len(roots) != len(p.get("chords") or []):
        add("bass_lock",
            "bass_roots do not match the chord count")
    if roots and not all(24 <= r <= 55 for r in roots):
        add("bass_lock",
            f"bass roots {roots} outside bass register "
            f"(MIDI 24-55): no low-end lock")
    if not any(int(s.get("bass") or 0)
               for s in (p.get("sections") or [])):
        add("bass_lock",
            "no section has bass enabled: nothing locks "
            "to the kick")
    # Harmonic movement is deliberately NOT judged
    # here: a written progression nobody can hear is
    # the v1 fault, and a sparse plan the ears hear
    # moving is musical. ears.producer_gate on the
    # actual file is the harmonic authority.
    return out


def presentation_gate(plan=None, quality=None,
                      ears_gate=None, grade=None,
                      source=None,
                      extra_dimension_problems=None,
                      measured_required=True):
    """Suno/reference-standard presentation gate.

    Judges every canonical dimension by name from the
    plan, quality_gate() measurements and the ears
    producer_gate() on the actual file. Fail-closed:
    a dimension with no measurement is unmeasured and
    unpresentable (measured_required=False is the
    preflight form: unjudged dimensions are named
    not_judged, never passed). Ethuram's discard
    outranks a rubric pass; his keep never rescues a
    below-bar take. Companion source fails
    provenance_label for presentation as Lille
    synthesis and carries its companion label."""
    p = validate_plan(plan or {})
    dims = {name: {"status": "not_judged", "pass": False,
                   "problems": [], "measured": {}}
            for name in PRESENTATION_DIMENSIONS}
    dims["provenance_label"] = {
        "status": "not_judged", "pass": False,
        "problems": [], "measured": {}}

    def add(dimension, problem):
        dim = dims.setdefault(dimension, {
            "status": "not_judged", "pass": False,
            "problems": [], "measured": {}})
        if problem not in dim["problems"]:
            dim["problems"].append(problem)

    def merge(gate, names):
        if not gate:
            return False
        gate_dims = gate.get("dimensions") or {}
        for name in names:
            dim = gate_dims.get(name)
            if not dim:
                continue
            dims.setdefault(name, {
                "status": "not_judged", "pass": False,
                "problems": [], "measured": {}})
            for pr in dim.get("problems") or []:
                add(name, pr)
            if dim.get("measured"):
                dims[name]["measured"].update(
                    dim["measured"])
            if dim.get("pass") and not dims[name]["problems"]:
                dims[name]["status"] = "pass"
        return bool(gate_dims)

    for name, probs in _plan_dimension_problems(p).items():
        for pr in probs:
            add(name, pr)
    _genre, _bar = genre_bar(p)
    if _bar is not None and _genre != "boom-bap":
        # Internal bars only until a per-genre
        # reference bank + blind calibration lock
        # exists (audit 28 Dec): pocket-correct is
        # not presentable, no proof until musical.
        add("groove_pocket",
            f"genre_not_calibrated: {_genre} bar is "
            "internal only until its reference bank "
            "and blind calibration pass; "
            "presentation refused")
    quality_names = ("groove_pocket", "drum_weight",
                     "bass_lock", "humanisation",
                     "mix_bands")
    if not merge(quality, quality_names):
        if measured_required:
            for name in quality_names:
                if not dims[name]["problems"]:
                    add(name,
                        f"{name} unmeasured: no structured "
                        f"quality_gate dimensions, "
                        f"unproven is not presentable")
    ears_names = ("harmonic_movement_audible",
                  "arrangement_dynamics", "audio_integrity")
    if not merge(ears_gate, ears_names):
        if measured_required:
            for name in ("harmonic_movement_audible",
                         "arrangement_dynamics"):
                if not dims[name]["problems"]:
                    add(name,
                        f"{name} unmeasured: ears "
                        f"producer_gate has not judged "
                        f"the actual file, unproven is "
                        f"not presentable")
    for name, probs in (extra_dimension_problems
                        or {}).items():
        for pr in probs:
            add(name, pr)
    provenance = classify_source(source)
    dims["provenance_label"]["measured"] = provenance
    if provenance["kind"] == "lille_synthesis":
        dims["provenance_label"]["status"] = "pass"
    else:
        add("provenance_label",
            provenance["label"] + "; produce() presents "
            "Lille synthesis only, so this take is "
            "refused here and must travel under its "
            "companion label, beside the editable plan")
    decision = _normalise_grade(grade)
    grade_override = decision == "discard"
    if grade_override:
        add("ethuram_grade",
            "Ethuram graded this discard/trash: his "
            "grade outranks the rubric, nothing is "
            "presented however the dimensions score")
    for dim in dims.values():
        if dim["problems"]:
            dim["status"] = "fail"
            dim["pass"] = False
        elif dim["status"] == "pass":
            dim["pass"] = True
        else:
            # No problems but also no measurement
            # judged it (preflight): never a pass.
            dim["pass"] = False
    failed = [name for name, dim in dims.items()
              if dim["status"] == "fail"]
    unjudged = [name for name, dim in dims.items()
                if dim["status"] == "not_judged"]
    problems = []
    for name, dim in dims.items():
        for pr in dim["problems"]:
            problems.append(f"{name}: {pr}")
    passed = not failed and not unjudged
    return {
        "pass": passed,
        "presentable": passed,
        "presentable_as_lille_synthesis": bool(
            passed and provenance["lille_synthesis"]),
        "standard": "musical at Suno/reference "
                    "standard, dimension by dimension, "
                    "fail-closed",
        "dimensions": dims,
        "failed_dimensions": failed,
        "unjudged_dimensions": unjudged,
        "problems": problems,
        "provenance": provenance,
        "ethuram_grade": decision,
        "grade_override": grade_override,
        "grade_law": "Ethuram discard/trash outranks "
                     "every rubric pass; a keep never "
                     "rescues a below-bar take",
    }


def verify_format(path):
    """Magic-byte format check: 'wav', 'mp3' or
    'unknown'. Extension is a claim; bytes decide."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
    except OSError:
        return "unknown"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:3] == b"ID3" or (
            len(head) >= 2 and head[0] == 0xFF
            and head[1] & 0xE0 == 0xE0):
        return "mp3"
    return "unknown"


def _gate_fail(task_dir, out_wav, payload):
    """Presentation bar, enforced: a gate-failed take is
    not presentable, so produce() returns no file path
    AND leaves no presentable artefact behind -- the
    rendered WAV, its MP3 sibling and any stale
    PROVENANCE.json (which would claim a take that no
    longer stands) are removed. Internal diagnosis keeps
    the named problems and measurements, never a path a
    caller could hand to a listener."""
    for path in (out_wav,
                 os.path.splitext(out_wav)[0] + ".mp3",
                 os.path.join(task_dir, "PROVENANCE.json")):
        try:
            os.unlink(path)
        except OSError:
            pass
    clean = {k: v for k, v in payload.items()
             if k not in ("wav", "mp3", "path", "file")}
    clean["pass"] = False
    clean["presentable"] = False
    clean["file"] = None
    return "PRODUCE_GATE_FAIL " + json.dumps(clean)


def produce(task_dir, args):
    """Render + every gate, or nothing presentable.

    Presentation bar (27 Dec, Ethuram graded v1/v2/v3
    trash; no proof until musical at Suno/reference
    standard -- PRESENTATION_DIMENSIONS judged by
    name in presentation_gate()): blind calibration
    still rejects v1/v2/v3, quality gate passes, ears
    listen to the actual file and the producer gate
    passes blind, format bytes match the name.
    Ethuram's discard/trash (args ethuram_grade)
    outranks a rubric pass and refuses before any
    render; a companion source (ACE-Step/HeartMuLa,
    args/plan source/engine) is labelled companion
    rendering, never Lille synthesis, and is refused
    here. Any failure -- including the ears being
    unavailable -- returns PRODUCE_GATE_FAIL with
    failed_dimensions named, no file path, and no
    artefact left behind. Fail closed, always:
    unmeasured is unpresentable."""
    plan = args.get("plan") or {}
    if isinstance(plan, str):
        plan = json.loads(plan) if plan.strip().startswith("{") else {}
    if args.get("plan_file"):
        pf = args["plan_file"]
        if os.path.isabs(pf) or ".." in pf:
            return "error: plan_file must be sandbox-relative"
        with open(os.path.join(task_dir, pf)) as fh:
            text = fh.read()
        try:
            plan = json.loads(text)
        except ValueError:
            import ast
            plan = ast.literal_eval(text)
    out = args.get("out") or "boom-bap-by-lille-v2.wav"
    if os.path.isabs(out) or ".." in out:
        return "error: out must be a sandbox-relative path"
    # 1.0.85 MP3 naming fault: a WAV master named
    # .mp3 is a lie in the filename. The master is
    # always .wav; the MP3 is encoded beside it.
    stem, ext = os.path.splitext(out)
    if ext.lower() not in (".wav", ".mp3", ""):
        return ("error: out must end .wav or .mp3, "
                f"got {ext!r}")
    out_wav = os.path.join(task_dir, stem + ".wav")
    # Preflight, before any take exists: Ethuram's
    # discard outranks the rubric, companion audio is
    # never Lille synthesis, and a v1-style plan
    # (snare off 2+4, kick/snare collision, bass
    # unglued, grid swing) is below bar by name --
    # none of these is rescued by rendering, so
    # refuse now and clear any stale artefact.
    grade = (args.get("ethuram_grade")
             or args.get("user_grade") or args.get("grade")
             or (plan.get("ethuram_grade")
                 or plan.get("user_grade")
                 or plan.get("grade")
                 if isinstance(plan, dict) else None))
    source = (args.get("source") or args.get("engine")
              or args.get("render_engine")
              or (plan if isinstance(plan, dict) else None))
    try:
        preflight = presentation_gate(
            plan if isinstance(plan, dict) else {},
            grade=grade, source=source,
            measured_required=False)
    except (ValueError, TypeError, KeyError) as e:
        return _gate_fail(task_dir, out_wav, {
            "problems": [f"plan invalid: {e} — nothing "
                         f"rendered or presented"],
            "failed_dimensions": ["groove_pocket"]})
    if preflight["failed_dimensions"]:
        return _gate_fail(task_dir, out_wav, {
            "problems": preflight["problems"],
            "failed_dimensions":
                preflight["failed_dimensions"],
            "presentation_gate": preflight,
            "provenance": preflight["provenance"]})
    # Gate self-check before any take exists: if blind
    # calibration no longer rejects v1/v2/v3 (or rejects
    # the human references), the gate cannot be trusted
    # to judge this take either -- present nothing, and
    # clear any stale artefact at the target path.
    try:
        from . import ears as _ears
        calibration = _ears.blind_calibration()
    except Exception as e:
        return _gate_fail(task_dir, out_wav, {
            "problems": ["blind calibration unavailable: "
                         + type(e).__name__
                         + " — gate unproven, nothing "
                           "presented"]})
    if not calibration["pass"]:
        return _gate_fail(task_dir, out_wav, {
            "problems": ["blind calibration failed: gate "
                         "no longer rejects v1/v2/v3 / "
                         "passes human references — "
                         "nothing presented until the "
                         "gate is repaired"],
            "blind_calibration": calibration})
    prov = render(plan, out_wav)
    if not prov["gate"]["pass"]:
        presentation = presentation_gate(
            plan if isinstance(plan, dict) else {},
            quality=prov["gate"], grade=grade,
            source=source)
        return _gate_fail(task_dir, out_wav, {
            "problems": presentation["problems"],
            "failed_dimensions":
                presentation["failed_dimensions"],
            "presentation_gate": presentation,
            "gate": prov["gate"],
            "blind_calibration": calibration})
    # Ears gate: she listens to her own output before
    # presenting. Silent/clipping/wrong-tempo takes
    # fail named, never presented on numbers alone.
    try:
        heard = _ears.listen(out_wav)
        prov["ears"] = {
            "silent": heard.get("silent"),
            "tempo_bpm": (heard.get("tempo") or {}).get("bpm"),
            "key": (heard.get("key") or {}).get("key"),
            "lufs": (heard.get("loudness") or {}).get("integrated_lufs"),
            "clipped_samples": heard.get("clipped_samples")}
        # Discriminating producer gate (27 Dec rebuild):
        # dynamics/harmonic-movement/arrangement lines
        # calibrated blind on rejected v1/v2/v3 vs human
        # references. Failing = not presented.
        pgate = _ears.producer_gate(heard)
        prov["producer_gate"] = pgate
        extra = {}
        if heard.get("silent"):
            extra.setdefault("audio_integrity", []).append(
                "silent output")
        if (heard.get("clipped_samples") or 0) > 0:
            extra.setdefault("audio_integrity", []).append(
                "output clips: "
                f"{heard.get('clipped_samples')} "
                "clipped samples")
        tb = prov["ears"]["tempo_bpm"]
        if tb and abs(tb - prov["bpm"]) > 6 and \
                abs(tb * 2 - prov["bpm"]) > 6 and \
                abs(tb / 2 - prov["bpm"]) > 6:
            extra.setdefault("groove_pocket", []).append(
                f"heard tempo {tb} vs plan "
                f"{prov['bpm']}: groove pocket does "
                f"not read at the planned tempo")
        presentation = presentation_gate(
            plan if isinstance(plan, dict) else {},
            quality=prov["gate"], ears_gate=pgate,
            grade=grade, source=source,
            extra_dimension_problems=extra)
        prov["presentation_gate"] = presentation
        if not presentation["pass"]:
            return _gate_fail(task_dir, out_wav, {
                "problems": presentation["problems"],
                "failed_dimensions":
                    presentation["failed_dimensions"],
                "presentation_gate": presentation,
                "ears": prov["ears"],
                "producer_gate": pgate,
                "blind_calibration": calibration})
    except Exception as e:
        # Fail closed: ears unavailable used to fall
        # through to PRODUCE_OK -- an unlistened take
        # presented on plan numbers alone. Never again.
        presentation = presentation_gate(
            plan if isinstance(plan, dict) else {},
            quality=prov["gate"], grade=grade,
            source=source,
            extra_dimension_problems={
                "audio_integrity": [
                    "ears unavailable: "
                    + type(e).__name__
                    + " — take unlistened, not "
                      "presentable"]})
        return _gate_fail(task_dir, out_wav, {
            "problems": presentation["problems"],
            "failed_dimensions":
                presentation["failed_dimensions"],
            "presentation_gate": presentation,
            "blind_calibration": calibration})
    ffmpeg = subprocess.run(["which", "ffmpeg"], capture_output=True,
                            text=True).stdout.strip()
    if ffmpeg:
        mp3_path = os.path.splitext(out_wav)[0] + ".mp3"
        r = subprocess.run(
            [ffmpeg, "-y", "-i", out_wav, "-codec:a", "libmp3lame",
             "-b:a", "192k", mp3_path], capture_output=True, text=True,
            timeout=120)
        if r.returncode == 0 and os.path.exists(mp3_path):
            prov["mp3"] = os.path.basename(mp3_path)
            prov["mp3_note"] = "ffmpeg encode of Lille's WAV master only"
    # Format verification gate: extension must match
    # magic bytes, or nothing is presented.
    fmt = verify_format(out_wav)
    if fmt != "wav":
        return _gate_fail(task_dir, out_wav, {
            "problems": [f"audio_integrity: format: "
                         f"master named .wav but reads "
                         f"{fmt!r}"],
            "failed_dimensions": ["audio_integrity"],
            "presentation_gate":
                prov.get("presentation_gate"),
            "blind_calibration": calibration})
    prov["wav"] = os.path.basename(out_wav)
    prov["format_verified"] = {"wav": fmt}
    if prov.get("mp3"):
        mfmt = verify_format(
            os.path.join(task_dir, prov["mp3"]))
        if mfmt != "mp3":
            return _gate_fail(task_dir, out_wav, {
                "problems": [f"audio_integrity: format: "
                             f"mp3 named .mp3 but reads "
                             f"{mfmt!r}"],
                "failed_dimensions": ["audio_integrity"],
                "presentation_gate":
                    prov.get("presentation_gate"),
                "blind_calibration": calibration})
        prov["format_verified"]["mp3"] = mfmt
    # Every gate passed: only now is a file path
    # presentable, with the calibration evidence that
    # the gate judging it still rejects v1/v2/v3.
    prov["presentable"] = True
    prov["provenance"] = classify_source(source)
    prov["ethuram_grade"] = _normalise_grade(grade)
    prov["blind_calibration"] = calibration
    with open(os.path.join(task_dir, "PROVENANCE.json"), "w") as fh:
        json.dump(prov, fh, indent=2)
    return "PRODUCE_OK " + json.dumps(prov)
