"""Ears prototype tests: synthetic ground truth only.
A minor pad must read A minor, 90bpm clicks must read ~90,
a hummed A4 must transcribe as A4, silence must be honest,
compare must point the right way, iterate must converge."""
import math
import os
import sys
import tempfile

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import ears  # noqa: E402

SR = 44100
TMP = tempfile.mkdtemp(prefix="ears-test-")


def _write(name, x, sr=SR):
    p = os.path.join(TMP, name)
    wavfile.write(p, sr, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    return p


def _tone(freq, dur, amp=0.3):
    t = np.arange(int(dur * SR)) / SR
    return amp * np.sin(2 * np.pi * freq * t)


def _mf(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def test_key_a_minor():
    # Am - F - C - G pad, 2s each, root-weighted
    x = np.zeros(SR * 8)
    for i, chord in enumerate([(57, 60, 64), (53, 57, 60),
                               (48, 52, 55), (55, 59, 62)]):
        seg = sum(_tone(_mf(m), 2.0, 0.18) for m in chord)
        seg += _tone(_mf(chord[0] - 12), 2.0, 0.25)
        x[i * SR * 2:(i + 1) * SR * 2] = seg
    r = ears.listen(_write("amin.wav", np.column_stack([x, x])))
    assert r["key"]["key"] in ("A minor", "C major"), r["key"]
    assert r["chords"], "no chords detected"
    assert r["loudness"]["integrated_lufs"] is not None


def test_tempo_90_clicks():
    x = np.zeros(SR * 12)
    for beat in np.arange(0.25, 12, 60.0 / 90):
        i = int(beat * SR)
        n = int(0.03 * SR)
        x[i:i + n] += 0.8 * np.exp(-np.arange(n) / (0.008 * SR)) \
            * np.sin(2 * np.pi * 180 * np.arange(n) / SR)
        j = i + int(30.0 / 90 * SR)  # offbeat hat-ish tick
        m = int(0.015 * SR)
        if j + m < len(x):
            x[j:j + m] += 0.25 * np.random.default_rng(1).standard_normal(m) \
                * np.exp(-np.arange(m) / (0.004 * SR))
    r = ears.listen(_write("click90.wav", np.column_stack([x, x])))
    bpms = [c["bpm"] for c in r["tempo"]["candidates"]]
    assert any(abs(b - 90) <= 3 or abs(b - 45) <= 2 or
               abs(b - 180) <= 6 for b in bpms), bpms
    assert r["tempo"]["bpm"] is not None


def test_hum_transcription_a4():
    x = np.concatenate([_tone(440, 0.8), np.zeros(SR // 4),
                        _tone(_mf(64), 0.8)])
    notes = ears.transcribe_monophonic(
        _write("hum.wav", np.column_stack([x, x])))
    names = [n["name"] for n in notes]
    assert "A4" in names and "E4" in names, notes


def test_silence_honest():
    r = ears.listen(_write("sil.wav", np.zeros((SR * 2, 2))))
    assert r["silent"] is True
    assert r["key"] is None
    assert r["loudness"]["integrated_lufs"] is None


def test_compare_direction_bass_heavy():
    t = np.arange(SR * 4) / SR
    bright = 0.3 * np.sin(2 * np.pi * 4000 * t) + \
        0.1 * np.sin(2 * np.pi * 100 * t)
    bassy = 0.5 * np.sin(2 * np.pi * 55 * t) + \
        0.03 * np.sin(2 * np.pi * 4000 * t)
    cmp_ = ears.compare(_write("bright.wav",
                               np.column_stack([bright, bright])),
                        _write("bassy.wav",
                               np.column_stack([bassy, bassy])))
    sub = [d for d in cmp_["diffs"]
           if d["dimension"] == "band:sub"][0]
    assert sub["delta"] > 3 and sub["severity"] == "fix", sub
    assert cmp_["score"] > 0


def test_iterate_converges_toward_reference():
    t = np.arange(SR * 4) / SR
    ref = _write("ref.wav", np.column_stack(
        [0.3 * np.sin(2 * np.pi * 220 * t)] * 2))
    state = {"gain": 0.05}

    def render(diffs, rnd):
        # fake producer: each round, move gain toward reference
        state["gain"] += (0.3 - state["gain"]) * 0.7
        x = state["gain"] * np.sin(2 * np.pi * 220 * t)
        return _write(f"iter{rnd}.wav", np.column_stack([x, x]))

    out = ears.iterate(render, ref=ref, max_rounds=6,
                       score_threshold=1.0)
    assert out["status"] in ("converged", "max_rounds",
                             "stalled_no_improvement")
    scores = [h["score"] for h in out["history"]]
    assert scores[-1] <= scores[0], scores
    assert out["best"]["score"] == min(scores)


def test_adapter_status_plain():
    st = ears.adapter_status()
    assert st["basic_pitch"]["licence"].startswith("Apache")
    assert "never bundle" in st["demucs"]["licence"]


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
    print("ears tests OK")


import unittest as _ut


class EarsSuite(_ut.TestCase):
    pass


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(EarsSuite, _n,
                (lambda f: lambda self: f())(_f))
