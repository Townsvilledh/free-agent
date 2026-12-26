"""Director proficiency rubric (26 Dec sole-artist addendum).

Deterministic scoring of a directing plan against the craft rubric:
hook, story spine, continuity, character, motion, sound, format fit.
A plan below bar fails with named gaps — never agreement.
"""
FORMATS = {
    "film": {"aspect": "16:9", "hook_s": 30},
    "series": {"aspect": "16:9", "hook_s": 60},
    "music-video": {"aspect": "16:9", "hook_s": 8},
    "ad": {"aspect": "9:16", "hook_s": 3},
    "social": {"aspect": "9:16", "hook_s": 3},
    "status": {"aspect": "9:16", "hook_s": 2},
}
SPINE = ("want", "obstacle", "cost", "choice", "consequence")
CONTINUITY = ("axis", "screen_direction", "eyeline", "wardrobe",
              "light", "identity_plate", "living_background")


def grade_plan(plan):
    gaps = []
    fmt = FORMATS.get(plan.get("format", ""))
    if fmt is None:
        gaps.append("unknown format: direct format-natively, never crop one cut everywhere")
    else:
        if plan.get("aspect") != fmt["aspect"]:
            gaps.append(f"aspect {plan.get('aspect')} != {fmt['aspect']} for {plan['format']}")
        if plan.get("hook_at_s", 999) > fmt["hook_s"]:
            gaps.append(f"hook at {plan.get('hook_at_s')}s misses {fmt['hook_s']}s window")
    spine = plan.get("spine") or {}
    for k in SPINE:
        if not spine.get(k):
            gaps.append(f"story spine missing {k}")
    cont = plan.get("continuity") or {}
    for k in CONTINUITY:
        if not cont.get(k):
            gaps.append(f"continuity ledger missing {k}")
    if plan.get("format") == "music-video":
        if not plan.get("section_map"):
            gaps.append("music video needs section/bar/energy map before visuals")
        if not plan.get("word_timing_lock"):
            gaps.append("exact word-timing lock through ending required")
    if plan.get("format") in ("ad", "social"):
        if not plan.get("single_action"):
            gaps.append("one message, one action: single_action missing")
        if not plan.get("captions"):
            gaps.append("sound-off captions required")
    if plan.get("third_party_ai"):
        gaps.append("sole artist: third-party AI dumped, GPU compute only")
    score = max(0, 100 - 10 * len(gaps))
    return {"score": score, "pass": not gaps, "gaps": gaps}
