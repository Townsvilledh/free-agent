"""Lille's listening ear (27 Dec 2026).

Why this exists: Ethuram graded the v2 boom-bap render trash --
zeros and ones, no ear. OpenAI's Astra lesson (research file
tra-ap-lille-producer-2026-12-27) is that an agent with native
audio input + a local synth/DSP stack transcribes, mixes and
self-checks without a black-box song model. Lille cannot ship a
closed audio-language model, so her ear is built in layers:

  Layer 0 (this module, always available): own DSP on
  numpy/scipy (BSD) + ffmpeg decode/metering. No keys, no
  downloads, runs on the A12-class phone and this VM today.
  Spectral balance, loudness (BS.1770 via ffmpeg ebur128),
  true peak, crest, stereo width/mono-compat, chroma -> key
  (Krumhansl-Schmuckler) and chord-per-bar templates, onset
  envelope -> tempo candidates + beat grid, structure novelty
  segmentation, monophonic pitch track (hum -> notes).
  Every figure carries method + confidence; silence and
  failure are reported, never faked as zeros.

  Layer 1 (optional adapters, detected, never required):
  Basic Pitch (Apache-2.0, 230KB ONNX) polyphonic
  transcription-to-MIDI; Beat This! small0 (MIT, ~8-10MB ONNX)
  beats/downbeats; Spleeter (MIT code+weights) stems on
  device, Demucs companion (MIT code, weights licence
  unstated -- downloader + notice, never bundled as MIT);
  CLAP / CLAP2 (Apache-2.0 weights) zero-shot tagging;
  all-in-one (MIT) structure on companion compute.
  Adapters report "unavailable" plainly when absent.

  Layer 2 (companion compute only, user-owned): audio-language
  models -- Qwen2-Audio-7B-Instruct (Apache-2.0, ~4.2GB at
  4-bit) is the licence-clean default; NVIDIA Music Flamingo
  is stronger for music but its licence is custom/unconfirmed,
  so it is never a default. Their prose is a second opinion;
  Layer 0 numbers are the ground truth they must agree with.

Excluded on licence: madmom pretrained weights (CC BY-NC-SA),
Essentia pretrained models (CC BY-NC-ND; library is AGPLv3,
compatible in principle, but heavy to bundle and its models
are not), aubio (GPL-3.0, compatible via AGPL s13 but a
native dependency we do not need), YuE2/MusicGen-class NC
weights. Provenance is stated per measurement.

Public API:
  listen(path) -> report dict (JSON-serialisable)
  compare(ref_path_or_report, own_path_or_report) -> diffs
  iterate(render_fn, ref=None, targets=None, max_rounds=6)
      render_fn(diffs_or_none, round_index) -> wav path
      Loops render -> listen -> compare until the diff score
      stops improving or falls under threshold. Deterministic
      status; every round kept in history.
  transcribe_monophonic(path) -> note list (hum/voice/lead)
  adapter_status() -> which optional ears are installed

CLI: python -m free_agent.ears TRACK.wav [--compare REF.wav]
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np
from scipy.io import wavfile
from scipy.signal import stft as _stft

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F",
              "F#", "G", "G#", "A", "A#", "B"]
BANDS = [("sub", 20, 60), ("bass", 60, 250), ("low_mid", 250, 500),
         ("mid", 500, 2000), ("high_mid", 2000, 6000),
         ("air", 6000, 20000)]
# Krumhansl-Schmuckler key profiles
_KS_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09,
                    2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_KS_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53,
                    2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


# ---------------------------------------------------------------- load
def load_audio(path):
    """Return (float32 array shape (n, ch) in [-1,1], sample_rate).

    WAV via scipy; anything else decoded by ffmpeg (present on
    VM and companion; on phone the platform decoder feeds WAV).
    Raises ValueError with a plain reason on failure -- callers
    must surface it, not substitute silence."""
    if not os.path.exists(path):
        raise ValueError(f"no such file: {path}")
    try:
        sr, data = wavfile.read(path)
    except Exception:
        sr, data = _ffmpeg_decode(path)
    x = np.asarray(data)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    elif x.dtype == np.int32:
        x = x.astype(np.float32) / 2147483648.0
    elif x.dtype == np.uint8:
        x = (x.astype(np.float32) - 128.0) / 128.0
    else:
        x = x.astype(np.float32)
    if x.ndim == 1:
        x = x[:, None]
    if x.shape[0] == 0:
        raise ValueError(f"empty audio: {path}")
    return np.clip(x, -1.0, 1.0), int(sr)


def _ffmpeg_decode(path):
    with tempfile.NamedTemporaryFile(suffix=".wav",
                                     delete=False) as tf:
        tmp = tf.name
    try:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path,
             "-ac", "2", tmp],
            capture_output=True, text=True, timeout=300)
        if r.returncode != 0 or not os.path.getsize(tmp):
            raise ValueError(
                f"cannot decode {path}: {r.stderr.strip()[:200]}")
        return wavfile.read(tmp)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _ffmpeg_loudness(path):
    """Integrated LUFS + true peak from ffmpeg ebur128
    (BS.1770). Returns dict or None -- never a guessed number."""
    try:
        r = subprocess.run(
            ["ffmpeg", "-nostats", "-i", path, "-af",
             "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, timeout=600)
    except Exception:
        return None
    tail = r.stderr[-3000:]
    m_i = re.search(r"I:\s*(-?[\d.]+) LUFS", tail)
    m_tp = re.search(r"True peak:.*?Peak:\s*(-?[\d.]+) dBFS",
                     tail, re.S)
    m_lra = re.search(r"LRA:\s*([\d.]+) LU", tail)
    if not m_i:
        return None
    out = {"integrated_lufs": float(m_i.group(1)),
           "method": "ffmpeg ebur128 (BS.1770)"}
    if m_tp:
        out["true_peak_dbtp"] = float(m_tp.group(1))
    if m_lra:
        out["loudness_range_lu"] = float(m_lra.group(1))
    return out


# ---------------------------------------------------------------- dsp
def _spec(mono, sr, n_fft=4096, hop=1024):
    f, t, z = _stft(mono, fs=sr, window="hann", nperseg=n_fft,
                    noverlap=n_fft - hop, boundary=None,
                    padded=False)
    return f, t, np.abs(z)


def _bands(f, mag):
    power = (mag ** 2).mean(axis=1)
    total = power[(f >= 20) & (f <= 20000)].sum() or 1e-20
    out = {}
    for name, lo, hi in BANDS:
        e = power[(f >= lo) & (f < hi)].sum()
        out[name] = {"energy_pct": round(100.0 * e / total, 2),
                     "db_rel_total": round(
                         10 * math.log10(e / total + 1e-20), 2)}
    return out


def _chroma(f, mag):
    """Pitch-class energy from STFT, 50Hz-5kHz, log-compressed
    so a loud bass note cannot drown the harmony."""
    mask = (f >= 50) & (f <= 5000)
    ff, mm = f[mask], np.log1p(20 * mag[mask])
    midi = np.round(69 + 12 * np.log2(ff / 440.0)).astype(int)
    pc = np.mod(midi, 12)
    chroma = np.zeros((12, mm.shape[1]))
    for c in range(12):
        rows = pc == c
        if rows.any():
            chroma[c] = mm[rows].sum(axis=0)
    n = np.linalg.norm(chroma, axis=0, keepdims=True)
    return chroma / np.maximum(n, 1e-9)


def _key(chroma_mean):
    scores = []
    for root in range(12):
        for mode, prof in (("major", _KS_MAJ), ("minor", _KS_MIN)):
            p = np.roll(prof, root)
            s = np.corrcoef(chroma_mean, p)[0, 1]
            scores.append((float(s), root, mode))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    return {"key": f"{NOTE_NAMES[best[1]]} {best[2]}",
            "root": NOTE_NAMES[best[1]], "mode": best[2],
            "correlation": round(best[0], 3),
            "margin_over_next": round(best[0] - second[0], 3),
            "runner_up": f"{NOTE_NAMES[second[1]]} {second[2]}",
            "method": "chroma + Krumhansl-Schmuckler",
            "confidence": ("high" if best[0] > 0.8 and
                           best[0] - second[0] > 0.08 else
                           "medium" if best[0] > 0.6 else "low")}


_CHORD_TEMPLATES = {}
for _root in range(12):
    for _suffix, _iv in (("", (0, 4, 7)), ("m", (0, 3, 7)),
                         ("7", (0, 4, 7, 10)),
                         ("maj7", (0, 4, 7, 11)),
                         ("m7", (0, 3, 7, 10)),
                         ("dim", (0, 3, 6)), ("sus4", (0, 5, 7))):
        _v = np.zeros(12)
        for _i in _iv:
            _v[(_root + _i) % 12] = 1.0
        _CHORD_TEMPLATES[f"{NOTE_NAMES[_root]}{_suffix}"] = \
            _v / np.linalg.norm(_v)


def _chords(chroma, t, seg_bounds):
    out = []
    for a, b in seg_bounds:
        cols = (t >= a) & (t < b)
        if cols.sum() < 2:
            continue
        c = chroma[:, cols].mean(axis=1)
        if np.linalg.norm(c) < 1e-6:
            continue
        c = c / np.linalg.norm(c)
        ranked = sorted(((float(c @ v), name) for name, v in
                         _CHORD_TEMPLATES.items()), reverse=True)
        out.append({"start_s": round(float(a), 2),
                    "end_s": round(float(b), 2),
                    "chord": ranked[0][1],
                    "score": round(ranked[0][0], 3),
                    "runner_up": ranked[1][1]})
    # merge neighbours with the same chord
    merged = []
    for c in out:
        if merged and merged[-1]["chord"] == c["chord"] and \
                abs(merged[-1]["end_s"] - c["start_s"]) < 0.05:
            merged[-1]["end_s"] = c["end_s"]
        else:
            merged.append(dict(c))
    return merged


def _onset_env(mono, sr):
    f, t, mag = _spec(mono, sr, n_fft=2048, hop=512)
    flux = np.maximum(np.diff(np.log1p(50 * mag), axis=1), 0)
    env = flux.sum(axis=0)
    env = np.concatenate([[0.0], env])
    # remove slow trend so tempo autocorr sees pulses
    k = max(3, int(0.5 * sr / 512))
    trend = np.convolve(env, np.ones(k) / k, mode="same")
    return t, np.maximum(env - trend, 0), 512 / sr


def _tempo(t, env, hop_s):
    if env.max() <= 0 or len(env) < 16:
        return {"bpm": None, "candidates": [],
                "confidence": "none",
                "method": "onset-envelope autocorrelation",
                "note": "no onsets found (silence or pad?)"}
    e = env - env.mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    ac = ac / (ac[0] + 1e-20)
    cands = []
    for bpm in np.arange(40, 201, 0.5):
        lag = int(round(60.0 / bpm / hop_s))
        if 1 <= lag < len(ac):
            # log-normal prior centred ~100bpm, mild: breaks
            # octave ties toward the danceable reading but the
            # full candidate list stays visible.
            prior = math.exp(-0.5 * (math.log2(bpm / 100.0)
                                     / 0.9) ** 2)
            cands.append((float(ac[lag] * (0.65 + 0.35 * prior)),
                          float(bpm), float(ac[lag])))
    cands.sort(reverse=True)
    top, picked = cands[0], []
    for s, bpm, raw in cands:
        if all(abs(math.log2(bpm / p["bpm"])) > 0.06
               for p in picked):
            picked.append({"bpm": bpm, "score": round(s, 3),
                           "autocorr": round(raw, 3)})
        if len(picked) >= 4:
            break
    # beat-grid phase for the top tempo
    period = 60.0 / top[1]
    phases = np.linspace(0, period, 48, endpoint=False)
    best_phase, best_val = 0.0, -1.0
    dur = t[-1] if len(t) else 0
    for ph in phases:
        beats = np.arange(ph, dur, period)
        idx = np.clip((beats / hop_s).astype(int), 0, len(env) - 1)
        v = env[idx].mean()
        if v > best_val:
            best_val, best_phase = v, float(ph)
    beats = np.arange(best_phase, dur, period)
    return {"bpm": top[1], "candidates": picked,
            "beat_times_s": [round(float(b), 3) for b in beats],
            "first_beat_s": round(best_phase, 3),
            "confidence": ("high" if top[2] > 0.35 else
                           "medium" if top[2] > 0.18 else "low"),
            "method": "onset-envelope autocorrelation + phase "
                      "search; half/double-time ambiguity kept "
                      "in candidates, never hidden"}


def _structure(chroma, t, mono_rms_t, mono_rms):
    """Novelty segmentation: chroma+energy change points.
    Labels are relative-energy heuristics, named as such."""
    if len(t) < 40:
        return [{"start_s": 0.0,
                 "end_s": round(float(t[-1]) if len(t) else 0, 2),
                 "label_guess": "whole track (too short to "
                                "segment)", "mean_rms_db": None}]
    hop_s = float(t[1] - t[0])
    win = max(4, int(4.0 / hop_s))          # ~4s comparison
    feat = chroma.T.copy()
    e = np.interp(t, mono_rms_t, mono_rms)
    feat = np.hstack([feat, (e / (e.max() + 1e-9))[:, None] * 0.7])
    nov = np.zeros(len(t))
    for i in range(win, len(t) - win):
        a = feat[i - win:i].mean(axis=0)
        b = feat[i:i + win].mean(axis=0)
        nov[i] = np.linalg.norm(a - b)
    # peaks at least 6s apart, above median+MAD threshold
    thr = np.median(nov) + 1.2 * np.median(
        np.abs(nov - np.median(nov))) + 1e-9
    bounds, last = [0.0], -1e9
    for i in np.argsort(nov)[::-1]:
        if nov[i] < thr:
            break
        if t[i] - last > 6 and 4 < t[i] < t[-1] - 4:
            bounds.append(float(t[i]))
            last = float(t[i])
    bounds = sorted(bounds) + [float(t[-1])]
    secs = []
    for a, b in zip(bounds, bounds[1:]):
        m = (mono_rms_t >= a) & (mono_rms_t < b)
        rms = float(np.sqrt((mono_rms[m] ** 2).mean())) \
            if m.any() else 0.0
        secs.append({"start_s": round(a, 2), "end_s": round(b, 2),
                     "mean_rms_db": round(
                         20 * math.log10(rms + 1e-12), 1)})
    if secs:
        loud = max(s["mean_rms_db"] for s in secs)
        for i, s in enumerate(secs):
            rel = s["mean_rms_db"] - loud
            s["label_guess"] = (
                "intro/outro (quiet edge)" if i in
                (0, len(secs) - 1) and rel < -4 else
                "hook/chorus-level (loudest)" if rel > -1.5 else
                "breakdown (quiet)" if rel < -6 else
                "verse-level")
            s["label_method"] = "relative energy heuristic only; " \
                                "all-in-one (MIT, companion) " \
                                "gives named sections"
    return secs


def _pitch_track(mono, sr, fmin=60, fmax=1200):
    """Autocorrelation pitch per 46ms frame (hum/lead)."""
    frame, hop = 2048, 512
    out = []
    min_lag, max_lag = int(sr / fmax), int(sr / fmin)
    for start in range(0, max(0, len(mono) - frame), hop):
        seg = mono[start:start + frame] * np.hanning(frame)
        rms = float(np.sqrt((seg ** 2).mean()))
        if rms < 0.01:
            out.append((start / sr, None, 0.0))
            continue
        ac = np.correlate(seg, seg, "full")[frame - 1:]
        ac = ac / (ac[0] + 1e-20)
        lag = min_lag + int(np.argmax(ac[min_lag:max_lag]))
        conf = float(ac[lag])
        # parabolic interpolation for cents accuracy
        if 0 < lag < len(ac) - 1:
            d = 0.5 * (ac[lag - 1] - ac[lag + 1]) / \
                (ac[lag - 1] - 2 * ac[lag] + ac[lag + 1] + 1e-20)
            lag_f = lag + float(np.clip(d, -1, 1))
        else:
            lag_f = float(lag)
        out.append((start / sr,
                    sr / lag_f if conf > 0.55 else None, conf))
    return out


def transcribe_monophonic(path):
    """Hum/sung/lead line -> notes. Basic Pitch adapter is the
    polyphonic route; this is the always-available monophonic
    ear and says so in every note's provenance."""
    x, sr = load_audio(path)
    mono = x.mean(axis=1)
    track = _pitch_track(mono, sr)
    notes, cur = [], None
    hop_s = 512 / sr
    for t, freq, conf in track:
        midi = None
        if freq:
            midi = int(round(69 + 12 * math.log2(freq / 440.0)))
        if cur and midi == cur["midi"]:
            cur["end_s"] = t + hop_s
            cur["_conf"].append(conf)
        else:
            if cur:
                notes.append(cur)
            cur = ({"midi": midi, "name": NOTE_NAMES[midi % 12] +
                    str(midi // 12 - 1), "start_s": round(t, 3),
                    "end_s": t + hop_s, "_conf": [conf]}
                   if midi is not None else None)
    if cur:
        notes.append(cur)
    out = []
    for n in notes:
        if n["end_s"] - n["start_s"] >= 0.07:
            n["end_s"] = round(n["end_s"], 3)
            n["confidence"] = round(float(np.mean(n.pop("_conf"))), 3)
            n["provenance"] = "ears.py autocorrelation pitch " \
                              "(monophonic)"
            out.append(n)
    return out


# ---------------------------------------------------------------- adapters
def adapter_status():
    import importlib.util as iu
    def has(mod):
        return iu.find_spec(mod) is not None
    return {
        "basic_pitch": {"installed": has("basic_pitch"),
                        "licence": "Apache-2.0 code+weights",
                        "role": "polyphonic transcription->MIDI",
                        "hardware": "A12 OK (230KB ONNX, <20MB RAM)"},
        "beat_this": {"installed": has("beat_this"),
                      "licence": "MIT code+weights (training-data "
                                 "caveat upstream)",
                      "role": "beats + downbeats",
                      "hardware": "small0 ~8-10MB ONNX, A12/" 
                                  "companion CPU"},
        "spleeter": {"installed": has("spleeter"),
                     "licence": "MIT code+weights",
                     "role": "stems, on-device draft",
                     "hardware": "A12 draft; >11kHz cut known"},
        "demucs": {"installed": has("demucs"),
                   "licence": "MIT code; weights licence unstated "
                              "-- download+notice, never bundle "
                              "as MIT",
                   "role": "stems, companion quality",
                   "hardware": "companion CPU/GPU"},
        "clap": {"installed": has("transformers"),
                 "licence": "Apache-2.0 weights (LAION CLAP/CLAP2)",
                 "role": "zero-shot tags / text-audio similarity",
                 "hardware": "companion CPU (~0.3-0.6GB fp16); "
                             "small CLAP2 variants phone-possible"},
        "all_in_one": {"installed": has("allin1"),
                       "licence": "MIT (needs torch/NATTEN/madmom "
                                  "code; madmom weights NC -- "
                                  "do not use them)",
                       "role": "named structure sections",
                       "hardware": "companion, GPU to be quick"},
        "qwen2_audio": {"installed": False,
                        "licence": "Apache-2.0 weights",
                        "role": "audio-language second opinion",
                        "hardware": "companion only, ~4.2GB at "
                                    "4-bit; never on A12"},
    }


# ---------------------------------------------------------------- listen
def listen(path):
    x, sr = load_audio(path)
    mono = x.mean(axis=1)
    dur = len(mono) / sr
    peak = float(np.abs(x).max())
    rms = float(np.sqrt((x ** 2).mean()))
    silent = peak < 1e-4
    f, t, mag = _spec(mono, sr)
    power = mag ** 2
    psum = power.sum(axis=0) + 1e-20
    centroid = float((f[:, None] * power).sum() / power.sum()) \
        if power.sum() > 0 else 0.0
    cum = np.cumsum(power.mean(axis=1))
    rolloff = float(f[np.searchsorted(cum, 0.85 * cum[-1])]) \
        if cum[-1] > 0 else 0.0
    flat = float(np.exp(np.log(power + 1e-20).mean(axis=0)).mean()
                 / (power.mean(axis=0).mean() + 1e-20))
    chroma = _chroma(f, mag)
    chroma_mean = chroma.mean(axis=1)
    if chroma_mean.max() > 0:
        chroma_mean = chroma_mean / chroma_mean.max()
    ot, oenv, hop_s = _onset_env(mono, sr)
    tempo = _tempo(ot, oenv, hop_s)
    # chord segments: one bar if tempo known, else 2s windows
    if tempo["bpm"]:
        # Half-time tempo readings (<70) double the bar
        # and average two chords into one segment — the
        # progression disappears from the report. Chord
        # segments use the doubled tempo there.
        eff_bpm = tempo["bpm"] * 2 if tempo["bpm"] < 70 \
            else tempo["bpm"]
        bar = 4 * 60.0 / eff_bpm
        bounds = [(a, min(a + bar, dur))
                  for a in np.arange(0, dur, bar)]
    else:
        bounds = [(a, min(a + 2.0, dur))
                  for a in np.arange(0, dur, 2.0)]
    # short-term RMS curve (0.5s) for structure/dynamics
    win = max(1, int(0.5 * sr))
    nwin = max(1, len(mono) // win)
    rms_curve = np.sqrt((mono[:nwin * win].reshape(nwin, win)
                         ** 2).mean(axis=1))
    rms_t = np.arange(nwin) * 0.5
    # stereo
    if x.shape[1] >= 2:
        L, R = x[:, 0], x[:, 1]
        corr = float(np.corrcoef(L, R)[0, 1]) \
            if L.std() > 0 and R.std() > 0 else 1.0
        mid_e = float(((L + R) / 2).var())
        side_e = float(((L - R) / 2).var())
        width = side_e / (mid_e + side_e + 1e-20)
        mono_loss = 10 * math.log10(
            (mid_e + 1e-20) / ((L.var() + R.var()) / 2 + 1e-20))
        balance = 10 * math.log10((L.var() + 1e-20) /
                                  (R.var() + 1e-20))
    else:
        corr, width, mono_loss, balance = 1.0, 0.0, 0.0, 0.0
    clipped = int((np.abs(x) >= 0.999).sum())
    loud = _ffmpeg_loudness(path) if not silent else None
    report = {
        "path": str(path), "duration_s": round(dur, 3),
        "sample_rate": sr, "channels": int(x.shape[1]),
        "silent": silent,
        "peak_dbfs": round(20 * math.log10(peak + 1e-12), 2),
        "rms_dbfs": round(20 * math.log10(rms + 1e-12), 2),
        "crest_db": round(20 * math.log10(
            (peak + 1e-12) / (rms + 1e-12)), 2),
        "clipped_samples": clipped,
        "loudness": loud or {
            "integrated_lufs": None,
            "method": "unavailable (ffmpeg ebur128 failed or "
                      "silence) -- not estimated"},
        "bands": _bands(f, mag),
        "spectral_centroid_hz": round(centroid, 1),
        "spectral_rolloff85_hz": round(rolloff, 1),
        "spectral_flatness": round(min(flat, 1.0), 4),
        "stereo": {"correlation": round(corr, 3),
                   "width_side_pct": round(100 * width, 1),
                   "mono_compat_loss_db": round(mono_loss, 2),
                   "balance_lr_db": round(balance, 2)},
        "key": _key(chroma_mean) if not silent else None,
        "chroma_profile": {NOTE_NAMES[i]: round(
            float(chroma_mean[i]), 3) for i in range(12)},
        "tempo": tempo,
        "chords": _chords(chroma, t, bounds) if not silent
                  else [],
        "structure": _structure(chroma, t, rms_t, rms_curve),
        "dynamics": {
            "quiet_pct_below_-40db": round(100 * float(
                (rms_curve < 0.01).mean()), 1),
            "rms_curve_db_p10_p50_p90": [
                round(float(v), 1) for v in np.percentile(
                    20 * np.log10(rms_curve + 1e-12),
                    [10, 50, 90])]},
        "provenance": "Layer 0 own DSP (numpy/scipy BSD) + "
                      "ffmpeg metering; no model, no key, "
                      "no network. Adapters: see "
                      "adapter_status().",
    }
    return report


# ---------------------------------------------------------------- compare
def _as_report(v):
    return v if isinstance(v, dict) else listen(v)


def compare(ref, own):
    """Dimension-by-dimension diffs with plain-language fixes.
    Score = weighted distance; lower is closer. A diff is only
    claimed where both sides actually measured it."""
    r, o = _as_report(ref), _as_report(own)
    diffs, score = [], 0.0

    def add(dim, ref_v, own_v, delta, unit, weight, fix):
        nonlocal score
        sev = ("ok" if abs(delta) <= weight[0] else
               "notice" if abs(delta) <= weight[1] else "fix")
        score += weight[2] * max(0.0, abs(delta) - weight[0])
        diffs.append({"dimension": dim, "reference": ref_v,
                      "own": own_v, "delta": round(delta, 2),
                      "unit": unit, "severity": sev,
                      "fix": fix if sev != "ok" else ""})

    for band in r["bands"]:
        d = o["bands"][band]["db_rel_total"] - \
            r["bands"][band]["db_rel_total"]
        add(f"band:{band}", r["bands"][band]["energy_pct"],
            o["bands"][band]["energy_pct"], d, "dB rel. total",
            (1.5, 4.0, 1.0),
            f"{band} is {abs(d):.1f}dB {'hotter' if d > 0 else 'quieter'} "
            f"than reference -- {'cut' if d > 0 else 'lift'} that "
            f"range or rebalance the elements living there")
    rl = r["loudness"].get("integrated_lufs")
    ol = o["loudness"].get("integrated_lufs")
    if rl is not None and ol is not None:
        add("loudness_lufs", rl, ol, ol - rl, "LUFS",
            (1.0, 3.0, 1.5),
            "match integrated loudness at mastering, after the "
            "mix balance is right -- not by crushing crest")
    add("crest_db", r["crest_db"], o["crest_db"],
        o["crest_db"] - r["crest_db"], "dB", (2.0, 5.0, 0.6),
        "crest far from reference: check bus compression / "
        "limiter amount and transient balance")
    add("centroid_hz", r["spectral_centroid_hz"],
        o["spectral_centroid_hz"],
        math.log2((o["spectral_centroid_hz"] + 1) /
                  (r["spectral_centroid_hz"] + 1)),
        "octaves", (0.25, 0.6, 4.0),
        "overall brightness differs -- see band diffs first")
    add("stereo_width_pct", r["stereo"]["width_side_pct"],
        o["stereo"]["width_side_pct"],
        o["stereo"]["width_side_pct"] -
        r["stereo"]["width_side_pct"], "pct points",
        (6.0, 15.0, 0.15),
        "width differs: pan/chorus/mid-side decisions, watch "
        "mono compatibility")
    if r["tempo"]["bpm"] and o["tempo"]["bpm"]:
        ratio = o["tempo"]["bpm"] / r["tempo"]["bpm"]
        add("tempo_bpm", r["tempo"]["bpm"], o["tempo"]["bpm"],
            o["tempo"]["bpm"] - r["tempo"]["bpm"], "bpm",
            (2.0, 6.0, 0.4),
            "tempo differs (check half/double-time candidates "
            "before re-rendering)" if not (0.48 < ratio < 0.52
                                           or 1.9 < ratio < 2.1)
            else "own tempo reads as half/double the reference "
                 "-- likely the same groove, verify by ear")
    if r.get("key") and o.get("key"):
        same = r["key"]["key"] == o["key"]["key"]
        diffs.append({"dimension": "key",
                      "reference": r["key"]["key"],
                      "own": o["key"]["key"],
                      "delta": 0 if same else 1, "unit": "match",
                      "severity": "ok" if same else "notice",
                      "fix": "" if same else
                      "key differs -- intentional transpose or "
                      "wrong root? check bass root against "
                      "chroma profile"})
        if not same:
            score += 2.0
    diffs.sort(key=lambda d: {"fix": 0, "notice": 1, "ok": 2}
               [d["severity"]])
    return {"score": round(score, 3), "diffs": diffs,
            "reference_path": r.get("path"),
            "own_path": o.get("path"),
            "method": "Layer 0 measured diffs only; severity "
                      "thresholds per dimension in code"}


# --------------------------------------- reference dimensions
# The presentation bar (27 Dec, Ethuram): boom-bap proofs
# v1/v2/v3 graded trash; no proof reaches him until it is
# musical at Suno/reference standard. "Reference standard"
# is a musical bar measured dimension by dimension against
# human reference productions -- never copying a reference
# track, never third-party AI output claimed as Lille's.
# Every dimension any gate or comparison judges is listed
# here with its source and what failing it means. A good
# compare() score alone never presents a track: the hard
# lines in producer_gate() and producer_engine.quality_gate
# must also pass, blind, and blind_calibration() must still
# reject v1/v2/v3 (produce() checks before presenting).
REFERENCE_DIMENSIONS = (
    # Canonical presentation dimensions (the Suno/
    # reference-standard bar, producer_engine.
    # presentation_gate): every presentable take is
    # judged on each by name, fail-closed. The detailed
    # compare/producer_gate/quality_gate lines below are
    # the measurements that feed them.
    {"dimension": "groove_pocket",
     "source": "presentation_gate",
     "unit": "BPM/swing %/steps + heard tempo",
     "means": "84-98 BPM, 54-65% swing, snare on beats "
              "2+4, kick anchors downbeat, no kick/snare "
              "collision, heard tempo matches plan"},
    {"dimension": "drum_weight",
     "source": "presentation_gate",
     "unit": "band % + crest dB (mix proxy)",
     "means": "kick/snare placement plus sub not "
              "swamping, presence/crack audible, crest "
              "8-17 dB; no isolated drum stem is "
              "measured, so this is a named proxy, "
              "never claimed as stem proof"},
    {"dimension": "bass_lock",
     "source": "presentation_gate",
     "unit": "steps/MIDI roots/sections",
     "means": "bass roots in bass register, bass "
              "present in sections, engine places bass "
              "on kick steps; kick/snare collision or "
              "missing downbeat unglues it and fails"},
    {"dimension": "harmonic_movement_audible",
     "source": "presentation_gate",
     "unit": "distinct chords + changes heard",
     "means": ">=4 distinct chords and >=6 changes "
              "heard by the ears on the actual file; a "
              "plan progression nobody can hear fails"},
    {"dimension": "arrangement_dynamics",
     "source": "presentation_gate",
     "unit": "LU LRA + RMS spread dB + sections",
     "means": "LRA >=3, RMS p90-p10 spread >=6 dB, "
              "audible section contrast; one level "
              "start to finish is the v1/v2/v3 fault"},
    {"dimension": "humanisation",
     "source": "presentation_gate",
     "unit": "hat velocity CV + bar correlation",
     "means": "hat velocity CV >=0.15 and mean bar "
              "correlation <=0.82 measured; flat hats "
              "or near-identical bars = zeros-and-ones, "
              "unmeasured monotony fails closed"},
    {"dimension": "mix_bands",
     "source": "presentation_gate",
     "unit": "% energy per band + peak dBFS",
     "means": "sub_kick <=58, mids >=6, presence >=4, "
              "peak <=-0.8 dBFS hard lines; low_mid/air "
              "reported measured, no hard line claimed "
              "until calibrated on references"},
    {"dimension": "provenance_label",
     "source": "presentation_gate",
     "unit": "source classification",
     "means": "ACE-Step/HeartMuLa/companion audio is "
              "labelled companion rendering, never Lille "
              "synthesis; unknown source fails closed"},
    {"dimension": "ethuram_grade",
     "source": "presentation_gate",
     "unit": "keep/discard",
     "means": "Ethuram's discard/trash outranks every "
              "rubric pass; a keep never rescues a take "
              "below the presentation bar"},
    # compare(): own vs a named human reference, severity
    # ok/notice/fix per dimension; score is distance, lower
    # is closer. Tolerances live in compare().
    {"dimension": "band:sub", "source": "compare",
     "unit": "dB rel. total (20-60 Hz)",
     "means": "sub weight vs reference; spectral balance "
              "alone does not discriminate musical from "
              "trash (Fire is sub-heavier than v3)"},
    {"dimension": "band:bass", "source": "compare",
     "unit": "dB rel. total (60-250 Hz)",
     "means": "kick/bass body vs reference"},
    {"dimension": "band:low_mid", "source": "compare",
     "unit": "dB rel. total (250-500 Hz)",
     "means": "mud/warmth vs reference"},
    {"dimension": "band:mid", "source": "compare",
     "unit": "dB rel. total (500 Hz-2 kHz)",
     "means": "vocal/hook body vs reference; v1 hollow "
              "at 2.0%, but sparse sub-led human work "
              "(Fire 0.76%) passes -- never a hard line"},
    {"dimension": "band:high_mid", "source": "compare",
     "unit": "dB rel. total (2-6 kHz)",
     "means": "presence/crack vs reference"},
    {"dimension": "band:air", "source": "compare",
     "unit": "dB rel. total (6-20 kHz)",
     "means": "air/hat sheen vs reference"},
    {"dimension": "loudness_lufs", "source": "compare",
     "unit": "LUFS integrated (BS.1770)",
     "means": "master loudness vs reference; matched at "
              "mastering, never by crushing crest"},
    {"dimension": "crest_db", "source": "compare",
     "unit": "dB peak-to-RMS",
     "means": "transient life vs reference; far off = "
              "bus compression/limiter wrong"},
    {"dimension": "centroid_hz", "source": "compare",
     "unit": "octaves of spectral centroid",
     "means": "overall brightness vs reference"},
    {"dimension": "stereo_width_pct", "source": "compare",
     "unit": "side-energy percentage points",
     "means": "width vs reference, mono compat watched"},
    {"dimension": "tempo_bpm", "source": "compare",
     "unit": "BPM (half/double-time kept visible)",
     "means": "groove tempo vs reference/plan"},
    {"dimension": "key", "source": "compare",
     "unit": "match/mismatch",
     "means": "heard key vs reference; mismatch = wrong "
              "root or intentional transpose, named"},
    # producer_gate(): hard reject lines, blind on the
    # ears report. Any failure = not presentable.
    {"dimension": "loudness_range_lu",
     "source": "producer_gate", "unit": "LU (LRA)",
     "means": "hard line >=3; v1/v2/v3 0.6/1.9/1.8, "
              "human 6.2/17.4. Unmeasured fails closed"},
    {"dimension": "rms_spread_db", "source": "producer_gate",
     "unit": "dB, RMS p90-p10",
     "means": "hard line >=6; arrangement contrast. "
              "v1/v2/v3 2.6/4.0/3.4, human 9.5/26.3"},
    {"dimension": "distinct_chords",
     "source": "producer_gate", "unit": "chords heard",
     "means": "hard line >=4 on any presentable-length "
              "take; a progression must be audible"},
    {"dimension": "chord_changes", "source": "producer_gate",
     "unit": "changes heard",
     "means": "hard line >=6; harmony must move, not "
              "loop in two-chord stasis"},
    {"dimension": "sections", "source": "producer_gate",
     "unit": "structure segments heard",
     "means": "hard line: <3 sections only with >=8 dB "
              "spread; intro/verse/hook as places"},
    {"dimension": "silent/clipped", "source": "producer_gate",
     "unit": "boolean / sample count",
     "means": "silence or clipping is never presentable"},
    # producer_engine.quality_gate(): plan + render lines.
    {"dimension": "groove_grid", "source": "quality_gate",
     "unit": "steps/BPM/swing %",
     "means": "snare on beats 2+4, kick anchors downbeat "
              "without colliding, 84-98 BPM, 54-65% swing"},
    {"dimension": "bands_pct", "source": "quality_gate",
     "unit": "% energy per band",
     "means": "sub_kick <=58, mids >=6, presence >=4; "
              "v1 low-end swamp/hollow mids fault"},
    {"dimension": "bar_corr_mean", "source": "quality_gate",
     "unit": "mean bar-to-bar correlation",
     "means": "hard line <=0.82; near-identical bars = "
              "loop monotony"},
    {"dimension": "hat_velocity_cv", "source": "quality_gate",
     "unit": "coefficient of variation",
     "means": "hard line >=0.15; flat hats = machine-gun "
              "groove, zeros-and-ones fault"},
    {"dimension": "peak_ceiling", "source": "quality_gate",
     "unit": "dBFS",
     "means": "hard line <=-0.8 dBFS whole-file peak"},
)


def _calibration_report(lra, spread, chords, changes,
                        sections=2, mid=9.0, dur=116):
    """Measured shape of a calibration track as an ears
    report. Carries no label, title or maker: the gate
    judges it blind, exactly as it judges a fresh take."""
    seq = [{"chord": chords[i % len(chords)]}
           for i in range(max(changes + 1, len(chords)))]
    return {"duration_s": dur, "silent": False,
            "clipped_samples": 0,
            "loudness": {"loudness_range_lu": lra},
            "dynamics": {"rms_curve_db_p10_p50_p90":
                         [-18, -15, -18 + spread]},
            "chords": seq,
            "structure": [{}] * sections,
            "bands": {"mid": {"energy_pct": mid}}}


# Blind calibration set: Ethuram's three trash-graded
# proofs (must reject) vs his human productions measured
# through this same listen() (must pass). Labels live
# outside the reports and are attached only after judging.
CALIBRATION_FIXTURES = (
    ("rejected-v1", False, _calibration_report(
        0.6, 2.6, ["Am7", "Dm7"], 32, mid=2.04)),
    ("rejected-v2", False, _calibration_report(
        1.9, 4.0, ["C7", "Cm7", "Dm7", "Gm7"], 20,
        mid=9.1)),
    ("rejected-v3", False, _calibration_report(
        1.8, 3.4, ["A#maj7", "C7", "Cm7", "D#maj7"], 28,
        mid=9.1)),
    ("reference-townsville-treep", True,
     _calibration_report(
         6.2, 9.5,
         ["A#maj7", "C#maj7", "D7", "Dm7", "Fm7"], 40,
         mid=21.7)),
    ("reference-fire-instrumental", True,
     _calibration_report(
         17.4, 26.3, ["Am", "C7", "Dm7", "F"], 36,
         sections=8, mid=0.76)),
)


def blind_calibration():
    """Gate self-check: producer_gate, blind, must reject
    v1/v2/v3 and pass the human references. If this ever
    fails the gate itself is untrustworthy and produce()
    presents nothing."""
    verdicts = []
    for label, should_pass, report in CALIBRATION_FIXTURES:
        gate = producer_gate(report)
        verdicts.append({
            "fixture": label, "expected_pass": should_pass,
            "gate_pass": gate["pass"],
            "correct": gate["pass"] == should_pass,
            "failed_dimensions":
                gate.get("failed_dimensions", []),
            "problems": gate["problems"]})
    return {"pass": all(v["correct"] for v in verdicts),
            "verdicts": verdicts,
            "method": "blind: labels withheld from "
                      "producer_gate, attached after "
                      "judging; v1/v2/v3 must reject, "
                      "human references must pass"}


# ------------------------------------------------ producer gate
# Rebuilt 27 Dec after v1/v2/v3 all graded trash by
# Ethuram while the old gate passed them. Calibration is
# measured, not vibes: the three rejected tracks vs his
# own human productions (Fire instrumental, Townsville
# Treep) through this same listen():
#   rejected: LRA 0.6/1.9/1.8, RMS p90-p10 spread
#     2.6/4.0/3.4 dB, 2-4 detected chords, 2 sections,
#     mid band 2.0/9.1/9.1%
#   human:    LRA 17.4/6.2, spread 26.3/9.5 dB,
#     4-6 chords, arrangement movement
# Spectral balance alone does NOT discriminate (Fire is
# sub-heavier than v3) — dynamics, harmonic movement and
# arrangement do. A track that fails any hard line is
# not presented, whatever its loudness numbers say.
def producer_gate(report):
    """Hard reject lines for presenting a produced track.
    Returns {pass, presentable, problems, dimensions,
    failed_dimensions, measured}. Blind: judged on the
    ears report alone, never on who made it. Problems
    are grouped under the canonical presentation
    dimensions so produce() can refuse by name."""
    r = _as_report(report)
    dim_problems = {}

    def add(dimension, problem):
        dim_problems.setdefault(dimension, []).append(problem)

    loud = r.get("loudness") or {}
    lra = loud.get("loudness_range_lu")
    dyn = (r.get("dynamics") or {}).get(
        "rms_curve_db_p10_p50_p90") or [0, 0, 0]
    spread = dyn[2] - dyn[0]
    chords = r.get("chords") or []
    distinct = sorted({c.get("chord") for c in chords
                       if c.get("chord")})
    changes = sum(1 for a, b in zip(chords, chords[1:])
                  if a.get("chord") != b.get("chord"))
    sections = len(r.get("structure") or [])
    mid = ((r.get("bands") or {}).get("mid") or {}
           ).get("energy_pct", 0)
    dur = r.get("duration_s") or 0
    if r.get("silent"):
        add("audio_integrity", "silent output")
    if (r.get("clipped_samples") or 0) > 100:
        add("audio_integrity", "clipping samples present")
    # Fail closed on unmeasured dimensions: a take whose
    # dynamics were never measured is unproven, and
    # unproven is not presentable (the old gate skipped
    # the LRA line entirely when ffmpeg metering failed).
    if not dur:
        add("audio_integrity",
            "duration unmeasured — cannot judge a take "
            "the ears could not measure")
        add("arrangement_dynamics",
            "arrangement dynamics unmeasured: no duration")
        add("harmonic_movement_audible",
            "harmonic movement unmeasured: no duration")
    elif dur <= 20:
        add("audio_integrity",
            f"too short to present as a musical proof: "
            f"{dur}s (<=20) — progression, arrangement "
            f"and dynamics cannot be heard in a stub")
    if lra is None:
        add("arrangement_dynamics",
            "loudness range unmeasured (ffmpeg ebur128 "
            "unavailable) — dynamics unproven, not "
            "presentable")
    elif lra < 3.0:
        add("arrangement_dynamics",
            f"flat dynamics: loudness range {lra} LU "
            f"(<3) — one level start to finish, the "
            f"v1/v2/v3 fault; arrangement must breathe "
            f"(dropouts, section contrast, builds)")
    if spread < 6.0:
        add("arrangement_dynamics",
            f"no arrangement contrast: RMS spread "
            f"p90-p10 {spread:.1f} dB (<6) — sections "
            f"must differ in energy, not just in name")
    # Progression lines apply to every presentable-length
    # take, not only >60s: a 45s loop is still a proof
    # reaching a listener, and 11+ bars is room enough
    # for four chords to move.
    if dur > 20 and len(distinct) < 4:
        add("harmonic_movement_audible",
            f"no chord progression heard: only "
            f"{len(distinct)} distinct chords detected "
            f"({', '.join(distinct) or 'none'}) — a "
            f"progression must move through at least 4 "
            f"chords audibly")
    if dur > 30 and changes < 6:
        add("harmonic_movement_audible",
            f"harmony does not move: {changes} chord "
            f"changes heard (<6) — looped two-chord "
            f"stasis, not a progression")
    if sections < 3 and spread < 8.0:
        add("arrangement_dynamics",
            f"one-block structure: {sections} section(s) "
            f"heard with {spread:.1f} dB spread — intro/"
            f"verse/hook must be audible as different "
            f"places")
    measured = {
        "duration_s": dur,
        "lra": lra, "rms_spread_db": round(spread, 1),
        "distinct_chords": distinct,
        "chord_changes": changes,
        "sections": sections, "mid_pct": mid}
    dimensions = {}
    for name in ("arrangement_dynamics",
                 "harmonic_movement_audible",
                 "audio_integrity"):
        probs = dim_problems.get(name, [])
        dimensions[name] = {
            "status": "fail" if probs else "pass",
            "pass": not probs,
            "problems": probs,
            "measured": measured}
    problems = [pr for probs in dim_problems.values()
                for pr in probs]
    return {"pass": not problems,
            "presentable": not problems,
            "problems": problems,
            "dimensions": dimensions,
            "failed_dimensions": [
                name for name, dim in dimensions.items()
                if not dim["pass"]],
            "measured": measured,
            "method": "ears producer gate, calibrated on "
                      "rejected v1/v2/v3 vs human "
                      "reference productions, blind"}


# ---------------------------------------------------------------- iterate
def iterate(render_fn, ref=None, targets=None, max_rounds=6,
            score_threshold=3.0):
    """The ears loop: render -> listen -> compare -> revise.
    render_fn(diffs_or_none, round_index) must return a wav
    path (it owns the musical decisions; ears owns the
    measurement). Stops when score <= threshold, when a round
    fails to improve on the best, or at max_rounds. History is
    returned whole -- no silent discards."""
    ref_report = _as_report(ref) if ref else None
    history, best = [], None
    diffs = None
    for rnd in range(max_rounds):
        path = render_fn(diffs, rnd)
        report = listen(path)
        if ref_report:
            cmp_ = compare(ref_report, report)
        elif targets:
            cmp_ = compare(targets, report)
        else:
            cmp_ = {"score": 0.0, "diffs": []}
        entry = {"round": rnd, "path": str(path),
                 "score": cmp_["score"], "report": report,
                 "diffs": cmp_["diffs"]}
        history.append(entry)
        if best is None or cmp_["score"] < best["score"]:
            best = entry
        if cmp_["score"] <= score_threshold:
            return {"status": "converged", "best": best,
                    "history": history}
        if rnd >= 1 and cmp_["score"] >= \
                history[-2]["score"] - 1e-9 and \
                best["round"] < rnd:
            return {"status": "stalled_no_improvement",
                    "best": best, "history": history}
        diffs = cmp_["diffs"]
    return {"status": "max_rounds", "best": best,
            "history": history}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("usage: python -m free_agent.ears TRACK "
              "[--compare REF]", file=sys.stderr)
        raise SystemExit(2)
    if "--compare" in sys.argv:
        ref = sys.argv[sys.argv.index("--compare") + 1]
        print(json.dumps(compare(ref, args[0]), indent=2))
    else:
        print(json.dumps(listen(args[0]), indent=2))
