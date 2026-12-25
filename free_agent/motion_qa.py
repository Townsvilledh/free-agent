"""Coherent-motion QA + timing-chart planning (2026-12-25).

Keyframe switching is not animation: motion reads from intermediate
states and velocity continuity. This module measures a frame sequence
for exactly that, deterministically, on-device (QA is an on-device job
in the compute router; generation stays external).

Frames are grayscale rows: list of bytes/list-of-int rows, all frames
the same shape. Pure standard library.
"""
import statistics


def _flat(frame):
    out = []
    for row in frame:
        out.extend(row)
    return out


def frame_diffs(frames):
    """Mean absolute pixel change between consecutive frames."""
    flats = [_flat(f) for f in frames]
    diffs = []
    for a, b in zip(flats, flats[1:]):
        if len(a) != len(b) or not a:
            raise ValueError("frames must share shape and be non-empty")
        diffs.append(sum(abs(x - y) for x, y in zip(a, b)) / len(a))
    return diffs


def _means(frames):
    return [sum(_flat(f)) / max(1, len(_flat(f))) for f in frames]


def assess_motion(frames, jump_factor=4.0, flicker_amp=6.0):
    """Verdict dict: passed, reasons, diffs. A keyframe-swap sequence
    (still, still, jump, still) fails; eased inbetweened motion passes.
    Deliberate cuts belong between shots: assess per shot."""
    reasons = []
    if len(frames) < 3:
        return {"passed": False, "reasons": ["fewer than 3 frames: no motion to judge"],
                "diffs": []}
    diffs = frame_diffs(frames)
    moving = [d for d in diffs if d > 0.5]
    if not moving:
        reasons.append("no motion: frames are identical stills")
    else:
        med = statistics.median(moving)
        worst = max(diffs)
        if med > 0 and worst > jump_factor * med:
            reasons.append(
                "frame jump %.1f is %.1fx the median step %.1f: swap, not motion"
                % (worst, worst / med, med))
        # Velocity continuity: step size must change gradually.
        for i in range(1, len(diffs)):
            prev, cur = diffs[i - 1], diffs[i]
            if prev > 0.5 and cur > 0.5 and max(prev, cur) > jump_factor * min(prev, cur):
                reasons.append("velocity discontinuity at frame %d (%.1f -> %.1f)"
                               % (i + 1, prev, cur))
                break
        stills = sum(1 for d in diffs if d <= 0.5)
        if stills >= len(diffs) // 2 and worst > jump_factor * max(med, 0.5):
            reasons.append("held stills punctuated by jumps: keyframe switching")
    means = _means(frames)
    deltas = [b - a for a, b in zip(means, means[1:])]
    flips = sum(1 for a, b in zip(deltas, deltas[1:])
                if a * b < 0 and abs(a) > flicker_amp and abs(b) > flicker_amp)
    if flips >= 2:
        reasons.append("brightness flicker: mean luminance oscillates %d times" % flips)
    # Identity drift proxy: distance from first frame must grow
    # gradually, not arrive in one replacement step.
    first = _flat(frames[0])
    dist = [sum(abs(x - y) for x, y in zip(first, _flat(f))) / len(first)
            for f in frames[1:]]
    steps = [dist[0]] + [abs(b - a) for a, b in zip(dist, dist[1:])]
    if dist and max(dist) > 1.0 and max(steps) > 0.8 * max(dist) and len(frames) > 4:
        reasons.append("identity replacement: subject changes in one step, not gradually")
    return {"passed": not reasons, "reasons": reasons,
            "diffs": [round(d, 2) for d in diffs]}


def ease_in_out(t):
    """Smoothstep spacing curve: slow out of a key, slow into the next."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def timing_chart(frames, ease="in-out"):
    """Spacing chart: normalised positions 0..1 for `frames` drawings
    between two keys (inclusive), per classical spacing practice."""
    if frames < 2:
        raise ValueError("need at least the two keys")
    pos = []
    for i in range(frames):
        t = i / (frames - 1)
        pos.append(ease_in_out(t) if ease == "in-out" else t)
    return pos


def inbetween_plan(keys, fps=24, seconds_per_key=0.5):
    """Frame schedule between locked keys: each key pair gets eased
    inbetweens; returns [(key_index, t, frame_number)] with t in
    [0,1] along that pair. Keys themselves are t=0 of each pair."""
    span = max(2, round(fps * seconds_per_key))
    plan, frame = [], 0
    for k in range(len(keys) - 1):
        for t in timing_chart(span + 1)[:-1]:
            plan.append((k, round(t, 4), frame))
            frame += 1
    if keys:
        plan.append((len(keys) - 1, 0.0, frame))
    return plan
