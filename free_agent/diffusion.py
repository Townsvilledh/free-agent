"""Lille native diffusion pipeline (25 Dec 2026, Ethuram order).

Her own in-house diffusion to the Veo 3.1 Lite / Seedance standard,
not third-party dependence: open weights she runs on external
compute she controls (her server, the user's computer, a free GPU
notebook, rented GPU when revenue pays). Compute rented today is
named plainly as compute; the capability — director, identity lock,
prompt law, lip-sync stage, QA gates — is hers and portable.

Stack (licence-verified 25 Dec 2026, primary sources in
specs/2026-12-25-lille-native-diffusion.md):
  identity plate  Qwen-Image-Edit-2511 (Apache-2.0) /
                  FLUX.1 schnell (Apache-2.0)
  motion          Wan 2.2 TI2V-5B / I2V-A14B DiT (Apache-2.0)
  lip-sync        MuseTalk (MIT), audio-conditioned on the real
                  vocal; LatentSync is sketch-only (detector terms)
  interpolation   RIFE (MIT)
  upscale         Real-ESRGAN (BSD-3-Clause)
  assembly        FFmpeg LGPL build; generated audio stripped,
                  the user's real audio muxed, words verified.

Laws encoded here, not left to prompt hope:
  * integrated living face — never a still face with a moving
    mouth attached; the whole head/body is generated together.
  * living background — clouds, light, atmosphere and environment
    move in every shot; a frozen backdrop FAILS QA even when the
    subject moves (Ethuram, 25 Dec 21:41 WAT).
  * one verb per lyric phrase; groove by phrase, never literal
    word-by-word gestures.
  * camera locked for whole-body shots (push-in crops waist-up).
  * his audio is the only voice: generated audio is stripped and
    the real segment muxed; a take timed to generated audio but
    not to the real segment after mux is a fail.
  * character consistency is a gate measured on sampled frames,
    not an adjective in the prompt.
Pure standard library; generation itself is an external-compute
job routed through compute_router with its licence gate.
"""
import math
import statistics

from .compute_router import check_licences, LicenceRefused  # noqa: F401
from .motion_qa import (assess_lip_sync, assess_motion, frame_diffs,
                        word_timing_lock)  # noqa: F401

# tool -> role in her stack. Licence/use live in compute_router's
# registry; this table is the engineering placement.
STACK = {
    "qwen-image-edit-2511": ("identity-plate", "external-gpu",
                             "Apache-2.0"),
    "flux.1-schnell": ("identity-plate-alt", "external-gpu",
                       "Apache-2.0"),
    "wan-2.2": ("motion-dit", "external-gpu", "Apache-2.0"),
    "musetalk": ("lip-sync", "external-gpu", "MIT"),
    "rife": ("interpolate", "external-gpu", "MIT"),
    "real-esrgan": ("upscale", "external-gpu", "BSD-3-Clause"),
    "ffmpeg-lgpl": ("assembly-mux", "on-device-or-external",
                    "LGPL-2.1+"),
    "mediapipe": ("landmarks-qa", "on-device", "Apache-2.0"),
}

# Veo 3.1 Lite basketball reference, measured 25 Dec 2026
# (1280x720, 24fps, 192f): frame-diff mean 3.60, p95 5.96,
# frozen 0/192, identity histogram drift 0->0.101 gradual.
VEO_REFERENCE = {"frame_diff_mean": 3.60, "frame_diff_p95": 5.96,
                 "frozen_frames": 0, "identity_drift": 0.101,
                 "width": 1280, "height": 720, "fps": 24,
                 "bg_mean_diff": 1.735, "bg_alive_fraction": 1.0}

NEGATIVE_FENCE = (
    "still face with moving mouth, pasted face, frozen background, "
    "static backdrop, morphing identity, changing outfit, extra "
    "fingers, extra limbs, counting gestures, hands on hips, "
    "prayer hands, held grin, mumbling, frozen mouth, watermark, "
    "text, logos, numerals on clothes, waist-up crop, zoom, "
    "push-in, camera drift, duplicate person, sliding feet")

LIVING_BACKGROUND_KEYS = ("clouds", "light", "atmosphere",
                          "environment")


class SceneRefused(ValueError):
    """The scene spec breaks a diffusion law; fix the spec, do
    not generate around it."""


def validate_scene(scene):
    """Enforce the laws before any compute is touched."""
    if not scene.get("identity_plate"):
        raise SceneRefused("identity plate required: character "
                           "consistency is locked, not hoped for")
    bg = scene.get("living_background") or {}
    missing = [k for k in LIVING_BACKGROUND_KEYS
               if not str(bg.get(k, "")).strip()]
    if missing:
        raise SceneRefused(
            "living background incomplete (%s): clouds, light, "
            "atmosphere and environment must each move; a frozen "
            "backdrop is a failed take" % ", ".join(missing))
    phrases = scene.get("phrases") or []
    if not phrases:
        raise SceneRefused("phrase script required: one verb per "
                           "lyric phrase")
    for p in phrases:
        verb = str(p.get("verb", "")).strip()
        if not verb or " " in verb or "," in verb:
            raise SceneRefused(
                "phrase %r: exactly one verb per phrase (got %r); "
                "groove by phrase, never literal word gestures"
                % (p.get("lyric", "")[:40], verb))
        if p.get("end", 0) <= p.get("start", 0):
            raise SceneRefused("phrase timing must end after it "
                               "starts (real audio window)")
    if scene.get("whole_body") and scene.get("camera") not in (
            None, "static locked"):
        raise SceneRefused("whole-body shot needs a static locked "
                           "camera; push-in crops waist-up")
    if not scene.get("real_audio"):
        raise SceneRefused("real audio required: his recording is "
                           "the only voice, generated audio is "
                           "stripped and never delivered")
    return scene


def build_prompt(scene):
    """Director prompt: picture layer then sound layer, the Veo
    recipe written for her own Wan stack."""
    validate_scene(scene)
    bg = scene["living_background"]
    lines = [
        "One continuous shot, %s. %s"
        % (scene.get("setting", "the locked location"),
           scene.get("subject", "the locked character")),
        "Wardrobe: %s. Identity, face, hair, outfit and world "
        "identical in every frame; one integrated living face and "
        "body generated together, never a still face with a "
        "moving mouth." % scene.get("wardrobe", "as locked"),
    ]
    if scene.get("whole_body"):
        lines.append("Whole body head-to-shoes in frame for the "
                     "entire shot, static locked camera, no zoom, "
                     "no push-in, no reframing.")
    else:
        lines.append("Camera: %s, one continuous move."
                     % scene.get("camera", "static locked"))
    lines.append(
        "Living background, alive in every frame: clouds %s; "
        "light %s; atmosphere %s; environment %s. The backdrop "
        "is never frozen while the character moves."
        % (bg["clouds"], bg["light"], bg["atmosphere"],
           bg["environment"]))
    for p in scene["phrases"]:
        lines.append(
            "%.2f-%.2fs: he %s with %s energy, full-body groove "
            "on the beat, mouth performing the exact lyric: \"%s\""
            % (p["start"], p["end"], p["verb"],
               p.get("emotion", "focused"), p["lyric"]))
    lines.append("Sound: his real recorded voice only; mouth, "
                 "hands, face and emotion agree because they are "
                 "conditioned on the same performance.")
    return {"prompt": "\n".join(lines),
            "negative_prompt": scene.get("negative_prompt")
            or NEGATIVE_FENCE}


def plan_pipeline(scene, paid=False):
    """Stage plan through the licence gate. Every stage names its
    tool, where it runs, and what proves it. Free-tier closed
    platforms may appear only as proof routes, never as the
    capability."""
    validate_scene(scene)
    stages = [
        {"stage": "identity-plate", "tool": "qwen-image-edit-2511",
         "where": "external-gpu",
         "proof": "plate graded against character lock"},
        {"stage": "motion", "tool": "wan-2.2",
         "where": "external-gpu",
         "proof": "frame-diff + frozen-frame QA vs Veo reference"},
        {"stage": "lip-sync", "tool": "musetalk",
         "where": "external-gpu",
         "proof": "mouth/audio correlation at lag 0 on the real "
                  "vocal; closures on M/B/P words"},
        {"stage": "interpolate", "tool": "rife",
         "where": "external-gpu",
         "proof": "velocity continuity, no swap spikes"},
        {"stage": "upscale", "tool": "real-esrgan",
         "where": "external-gpu",
         "proof": "identity sampling after upscale"},
        {"stage": "mux-real-audio", "tool": "ffmpeg-lgpl",
         "where": "on-device-or-external",
         "proof": "generated audio stripped; words exact"},
        {"stage": "qa", "tool": "mediapipe",
         "where": "on-device",
         "proof": "motion + background-motion + lip-sync gates"},
    ]
    rows = check_licences([s["tool"] for s in stages], paid)
    for stage, row in zip(stages, rows):
        stage["licence"] = row["licence"]
    return {"stages": stages, "paid": paid,
            "compute_note": "weights are open and hers to run; "
                            "GPU is compute, rented or free, "
                            "never capability dependence"}


def mux_command(video, real_audio, out, start=0.0):
    """Strip generated audio, mux the real segment. -map picks
    video from input 0 and audio only from input 1, so no
    generated voice can survive into the deliverable."""
    return ["ffmpeg", "-y", "-i", video, "-ss", str(start),
            "-i", real_audio, "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-shortest", out]


def _region_diffs(frames, box):
    """Mean abs change inside box (x0,y0,x1,y1 fractions)."""
    diffs = []
    for a, b in zip(frames, frames[1:]):
        h, w = len(a), len(a[0])
        x0, x1 = int(box[0] * w), max(int(box[2] * w), int(box[0] * w) + 1)
        y0, y1 = int(box[1] * h), max(int(box[3] * h), int(box[1] * h) + 1)
        total, n = 0, 0
        for y in range(y0, min(y1, h)):
            ra, rb = a[y], b[y]
            for x in range(x0, min(x1, w)):
                total += abs(ra[x] - rb[x])
                n += 1
        diffs.append(total / max(n, 1))
    return diffs


def background_motion_qa(frames, subject_box=(0.3, 0.1, 0.7, 1.0),
                         min_mean=1.2, min_moving_share=1.0):
    """Living-background gate: measure change OUTSIDE the subject
    box (sky/court edges). A take whose character moves over a
    frozen backdrop fails here however good the performance is."""
    if len(frames) < 3:
        return {"passed": False,
                "reasons": ["fewer than 3 frames"], "bg_diffs": []}
    strips = [(0.0, 0.0, subject_box[0], 1.0),
              (subject_box[2], 0.0, 1.0, 1.0),
              (0.0, 0.0, 1.0, subject_box[1])]
    per_strip = [_region_diffs(frames, s) for s in strips
                 if s[2] > s[0] and s[3] > s[1]]
    bg = [statistics.mean(vals) for vals in zip(*per_strip)]
    mean = statistics.mean(bg) if bg else 0.0
    moving = sum(1 for d in bg if d > 0.3) / max(len(bg), 1)
    reasons = []
    if mean < min_mean:
        reasons.append(
            "background only a little alive: backdrop change %.3f below %.2f (Veo reference 1.735) "
            "while subject moves — living background law failed"
            % (mean, min_mean))
    if moving < min_moving_share:
        reasons.append(
            "background alive in only %.0f%% of steps (need %.0f%%)"
            % (moving * 100, min_moving_share * 100))
    return {"passed": not reasons, "reasons": reasons,
            "bg_mean_diff": round(mean, 3),
            "bg_moving_share": round(moving, 3),
            "bg_diffs": [round(d, 3) for d in bg]}


def _corr(xs, ys):
    if len(xs) < 3 or len(xs) != len(ys):
        return 0.0
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs)
                    * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def lip_sync_qa(mouth_open, audio_energy, max_lag=2,
                min_corr=0.45):
    """Mouth aperture vs vocal energy, lag searched in frames.
    Pass needs correlation at lag 0 (or +-1 frame re-timeable);
    a mouth timed to other audio fails after the real mux."""
    best = (0.0, 0)
    for lag in range(-max_lag, max_lag + 1):
        if lag >= 0:
            pairs = list(zip(mouth_open[lag:], audio_energy))
        else:
            pairs = list(zip(mouth_open, audio_energy[-lag:]))
        c = _corr([p[0] for p in pairs], [p[1] for p in pairs])
        if c > best[0]:
            best = (c, lag)
    reasons = []
    if best[0] < min_corr:
        reasons.append("mouth/audio correlation %.2f below %.2f: "
                       "lip-sync not 100 at the lyric spot"
                       % (best[0], min_corr))
    if abs(best[1]) > 1:
        reasons.append("mouth offset %+d frames: re-time once or "
                       "regenerate" % best[1])
    return {"passed": not reasons, "reasons": reasons,
            "correlation": round(best[0], 3), "lag_frames": best[1]}


def grade_clip(frames, mouth_open=None, audio_energy=None,
               subject_box=(0.3, 0.1, 0.7, 1.0),
               words=None, observed_mouth=None):
    """All gates, scored against the Veo reference measurements.
    Never claim the standard met below the measurements."""
    motion = assess_motion(frames)
    bg = background_motion_qa(frames, subject_box)
    diffs = frame_diffs(frames) if len(frames) >= 2 else [0.0]
    mean = statistics.mean(diffs)
    frozen = sum(1 for d in diffs if d <= 0.05)
    lip = (lip_sync_qa(mouth_open, audio_energy)
           if mouth_open and audio_energy
           else {"passed": False,
                 "reasons": ["lip-sync unmeasured: no mouth/audio "
                             "series supplied"]})
    word_lock = (assess_lip_sync(words, observed_mouth)
                 if words and observed_mouth else
                 {"passed": False,
                  "reasons": ["word-timing lock unmeasured: exact "
                              "lyric timings + observed mouth events "
                              "required, ending included"]})
    reasons = (motion["reasons"] + bg["reasons"] + lip["reasons"]
               + word_lock["reasons"])
    if frozen:
        reasons.append("%d frozen steps (Veo reference: 0)" % frozen)
    return {
        "passed": not reasons, "reasons": reasons,
        "frame_diff_mean": round(mean, 3),
        "veo_frame_diff_mean": VEO_REFERENCE["frame_diff_mean"],
        "frozen_steps": frozen,
        "background": bg, "lip_sync": lip, "motion": motion,
        "word_lock": word_lock,
        "standard_met": not reasons
        and mean >= 0.5 * VEO_REFERENCE["frame_diff_mean"],
    }
