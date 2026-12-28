"""Creative full-capability gate (Ethuram 28 Dec 2026).

Tools are for everything: Tra-ap, OGO ERA, AMONG MEN, Fluid,
TALA, games. Before any creative proof is presented, task
planning must show every relevant capability was considered —
3D/visual/motion/music/story/product — with alive, beautiful,
consistent output as the bar. No TikTok-grade cut-and-paste,
no shallow diffusion, no stills pretending to move.

Reference law (Ethuram 28 Dec 14:54): references are the
STANDARD, never imitation. Copying a reference's motions,
shots or surface is boxed fixation — a failure, not fidelity.
The work must be original, all-around creative BEYOND the
example: the reference sets the quality bar, Lille invents
past it.

Eyes/ears + graphics hard gate (28 Dec 14:54/14:57): scene,
movement, lip-sync and graphics quality are inspected
internally against the standard before anything reaches
grade — clear face, consistent character, expression, lip
lock, graphics quality. Ungradeable work NEVER reaches the
grader. A failed proof means change tools/approach and
re-prove internally; resending the same approach (trash) is
refused by fingerprint.
"""
import hashlib
import json

DIMENSIONS = (
    "storyline", "character_consistency", "alive_motion",
    "living_background", "music_sound", "visual_craft_3d",
    "product_fit", "provenance",
)

# Inspected, not assumed: each scored from the actual rendered
# frames/audio (eyes) and heard mix (ears) against the
# reference standard. Unmeasured = failed.
EYES_EARS = (
    "scene", "movement", "lip_sync", "graphics_quality",
    "face_clarity", "character_consistency", "expression",
    "ears_mix",
)

PRODUCTS = ("tra-ap", "ogo-era", "among-men", "fluid", "tala",
            "game", "film", "music")

REFERENCE_LAW = (
    "references are the standard, never imitation: copying "
    "motions/shots/surface is boxed fixation and fails; "
    "original all-around creative beyond the example")


def approach_fingerprint(approach):
    """Stable fingerprint of a production approach (tools,
    route, motion source, model/settings class). A failed
    proof's fingerprint may not be resent."""
    blob = json.dumps(approach, sort_keys=True,
                      default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def plan_creative_task(product, brief, capabilities,
                       reference_standard=None,
                       original_beyond=None,
                       approach=None,
                       failed_approaches=()):
    """Return planning record; missing dimensions named, never
    silently skipped. capabilities: dict dimension -> tool/route
    or explicit 'not-applicable: reason'.

    reference_standard: what bar the reference sets (quality,
    craft) — never what to copy. original_beyond: the original
    creative move past the example. approach: dict naming
    tools/route; refused if its fingerprint already failed."""
    product = str(product).lower()
    gaps = []
    for dim in DIMENSIONS:
        route = str(capabilities.get(dim, "")).strip()
        if not route:
            gaps.append(dim)
    if not str(reference_standard or "").strip():
        gaps.append("reference_standard")
    if not str(original_beyond or "").strip():
        gaps.append("original_beyond_example")
    fingerprint = (approach_fingerprint(approach)
                   if approach else None)
    if approach is None:
        gaps.append("approach")
    elif fingerprint in set(failed_approaches):
        gaps.append("approach_already_failed_change_tools")
    return {
        "product": product,
        "known_product": product in PRODUCTS,
        "brief": brief,
        "capabilities": dict(capabilities),
        "reference_standard": reference_standard,
        "original_beyond": original_beyond,
        "approach": approach,
        "approach_fingerprint": fingerprint,
        "gaps": gaps,
        "ready_to_produce": not gaps,
        "law": ("full-capability use before proof; alive, "
                "beautiful, consistent; no shallow diffusion "
                "cut-and-paste; internal gate before grade; "
                + REFERENCE_LAW),
    }


def eyes_ears_gate(scores, threshold=80, floor=70):
    """Hard gate on inspected output. scores: EYES_EARS
    dimension -> 0..100 from actually viewing frames and
    hearing the mix. Graphics quality, movement and lip-sync
    below floor = ungradeable, never presented."""
    missing = [d for d in EYES_EARS if d not in scores]
    if missing:
        return {"pass": False, "ungradeable": True,
                "reason": "uninspected: " + ",".join(missing)}
    vals = [float(scores[d]) for d in EYES_EARS]
    low = [d for d in EYES_EARS if float(scores[d]) < floor]
    mean = sum(vals) / len(vals)
    ok = mean >= threshold and not low
    return {"pass": ok, "ungradeable": not ok,
            "mean": round(mean, 1), "below_floor": low,
            "reason": ("" if ok else
                       "below standard: " + ",".join(low)
                       + " — change tools/approach, re-prove "
                         "internally, never resend")}


def proof_gate(plan, scores, eyes_ears=None, threshold=80,
               floor=60):
    """scores: dimension -> 0..100 measured/graded internally.
    Pass only if plan complete, every dimension scored, mean at
    threshold and none below floor, AND the eyes/ears graphics
    hard gate passes. Unmeasured = failed; ungradeable never
    reaches grade."""
    if not plan.get("ready_to_produce"):
        return {"pass": False, "reason": "plan gaps: "
                + ",".join(plan.get("gaps", []))}
    missing = [d for d in DIMENSIONS if d not in scores]
    if missing:
        return {"pass": False,
                "reason": "unmeasured: " + ",".join(missing)}
    vals = [float(scores[d]) for d in DIMENSIONS]
    low = [d for d in DIMENSIONS if float(scores[d]) < floor]
    mean = sum(vals) / len(vals)
    result = {"pass": mean >= threshold and not low,
              "mean": round(mean, 1), "below_floor": low}
    gate = eyes_ears_gate(eyes_ears or {})
    result["eyes_ears"] = gate
    if not gate["pass"]:
        result["pass"] = False
        result["reason"] = gate["reason"]
    return result


# Still-first procedure (Ethuram 28 Dec 15:27): top-notch
# visuals are studied, not merely diffused — art/graphics
# styles, drawing, background, colouring per style. Step 1:
# still image presented and confirmed high quality. Step 2
# only then: motion/action/lip diffusion, itself confirmed.
# No skipping steps.
STYLE_STUDY = ("art_style", "drawing", "background",
               "colouring", "lighting", "composition")


def still_first_gate(still_scores, motion_requested,
                     still_confirmed=False, threshold=85,
                     floor=75):
    """still_scores: STYLE_STUDY + face_clarity/
    character_consistency/graphics_quality inspected on the
    still. Motion may not start until the still passes AND
    is confirmed high quality."""
    required = STYLE_STUDY + ("face_clarity",
                              "character_consistency",
                              "graphics_quality")
    missing = [d for d in required if d not in still_scores]
    if missing:
        return {"pass": False, "stage": "still",
                "reason": "uninspected still: "
                          + ",".join(missing)}
    low = [d for d in required
           if float(still_scores[d]) < floor]
    mean = sum(float(still_scores[d])
               for d in required) / len(required)
    if low or mean < threshold:
        return {"pass": False, "stage": "still",
                "mean": round(mean, 1), "below_floor": low,
                "reason": "still below top-notch standard: "
                          + ",".join(low)
                          + " — study style, change approach, "
                            "re-prove still; motion not started"}
    if motion_requested and not still_confirmed:
        return {"pass": False, "stage": "still",
                "mean": round(mean, 1),
                "reason": "still passes internally but is "
                          "not yet confirmed high quality; "
                          "motion/action/lip diffusion waits"}
    return {"pass": True, "stage": "motion" if
            motion_requested else "still",
            "mean": round(mean, 1)}
