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


# --- Ethuram grade 2026-12-26: background only a little alive is not
# alive; ending lip-sync lagged off exact lyric timing. Both gates
# below are measured, per-step/per-word, never averaged away.

VEO_BG_MEAN_DIFF = 1.735   # reference take, outside subject box
VEO_BG_ALIVE_FRACTION = 1.0


def _bg_flat(frame, box):
    """Pixels outside subject box (x0, y0, x1, y1); box None = all."""
    out = []
    for y, row in enumerate(frame):
        for x, v in enumerate(row):
            if box and box[0] <= x < box[2] and box[1] <= y < box[3]:
                continue
            out.append(v)
    return out


def assess_background(frames, subject_box=None, alive_step=0.3,
                      min_mean_diff=1.2, min_alive_fraction=1.0):
    """Living-background gate, measured outside the subject box on
    every step. 'A little alive' fails: mean background change must
    clear min_mean_diff (Veo reference 1.735) AND every step must move
    (alive_fraction 1.0, as the reference). Clouds, light, atmosphere
    and environment detail moving is the requirement, not a backdrop
    that twitches once."""
    if len(frames) < 3:
        return {"passed": False, "reasons": ["fewer than 3 frames"],
                "bg_diffs": [], "bg_mean_diff": 0.0, "alive_fraction": 0.0}
    flats = [_bg_flat(f, subject_box) for f in frames]
    diffs = []
    for a, b in zip(flats, flats[1:]):
        if len(a) != len(b) or not a:
            raise ValueError("frames must share shape; box must leave background")
        diffs.append(sum(abs(x - y) for x, y in zip(a, b)) / len(a))
    mean = sum(diffs) / len(diffs)
    alive = sum(1 for d in diffs if d > alive_step) / len(diffs)
    reasons = []
    if mean < min_mean_diff:
        reasons.append(
            "background only a little alive: mean diff %.3f below %.3f "
            "(Veo reference %.3f)" % (mean, min_mean_diff, VEO_BG_MEAN_DIFF))
    if alive < min_alive_fraction:
        dead = [i + 1 for i, d in enumerate(diffs) if d <= alive_step]
        reasons.append(
            "background frozen on step(s) %s: alive %.0f%% of steps, "
            "living background is every step" % (dead, alive * 100))
    return {"passed": not reasons, "reasons": reasons,
            "bg_diffs": [round(d, 3) for d in diffs],
            "bg_mean_diff": round(mean, 3), "alive_fraction": round(alive, 3)}


def word_timing_lock(words, fps=24):
    """Conditioning schedule from dissected lyric word timings.
    words: [(word, start_ms, end_ms)]. Every word, final phrase
    included, gets its exact frame span; the ending is scheduled
    with the same lock as the opening, never left to drift."""
    schedule = []
    for word, start_ms, end_ms in words:
        if end_ms <= start_ms:
            raise ValueError("word %r ends before it starts" % (word,))
        schedule.append({
            "word": word, "start_ms": start_ms, "end_ms": end_ms,
            "start_frame": round(start_ms * fps / 1000),
            "end_frame": round(end_ms * fps / 1000)})
    starts = [s["start_ms"] for s in schedule]
    if starts != sorted(starts):
        raise ValueError("word timings must be in lyric order")
    return schedule


def assess_lip_sync(words, observed, tolerance_ms=80, ending_words=3):
    """Exact word-timing gate. words: [(word, start_ms, end_ms)] from
    the real vocal; observed: [(word, mouth_start_ms)] measured on the
    take. Offset is reported per word; the ending (last `ending_words`
    words) is judged on its own — a good average never rescues a
    lagging ending, and the last word's error is named."""
    obs = {}
    for word, ms in observed:
        obs.setdefault(word, []).append(ms)
    per_word, reasons = [], []
    used = {}
    for word, start_ms, _end in words:
        hits = obs.get(word, [])
        i = used.get(word, 0)
        if i >= len(hits):
            per_word.append({"word": word, "offset_ms": None})
            reasons.append("word %r has no mouth event on the take" % word)
            continue
        used[word] = i + 1
        per_word.append({"word": word, "offset_ms": hits[i] - start_ms})
    offsets = [p["offset_ms"] for p in per_word if p["offset_ms"] is not None]
    ending = per_word[-ending_words:] if ending_words else []
    for p in per_word:
        if p["offset_ms"] is not None and abs(p["offset_ms"]) > tolerance_ms:
            where = "ending " if p in ending else ""
            reasons.append(
                "%sword %r off exact timing by %+d ms (tolerance %d ms)"
                % (where, p["word"], p["offset_ms"], tolerance_ms))
    last = per_word[-1] if per_word else {"word": None, "offset_ms": None}
    return {"passed": not reasons, "reasons": reasons,
            "per_word": per_word,
            "mean_offset_ms": round(sum(offsets) / len(offsets), 1) if offsets else None,
            "max_abs_offset_ms": max((abs(o) for o in offsets), default=None),
            "ending_offsets_ms": [p["offset_ms"] for p in ending],
            "last_word": last["word"],
            "last_word_error_ms": last["offset_ms"]}
