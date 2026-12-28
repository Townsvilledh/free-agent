"""Creative full-capability gate (Ethuram 28 Dec 2026).

Tools are for everything: Tra-ap, OGO ERA, AMONG MEN, Fluid,
TALA, games. Before any creative proof is presented, task
planning must show every relevant capability was considered —
3D/visual/motion/music/story/product — with alive, beautiful,
consistent output as the bar. No TikTok-grade cut-and-paste,
no shallow diffusion, no stills pretending to move.
"""

DIMENSIONS = (
    "storyline", "character_consistency", "alive_motion",
    "living_background", "music_sound", "visual_craft_3d",
    "product_fit", "provenance",
)

PRODUCTS = ("tra-ap", "ogo-era", "among-men", "fluid", "tala",
            "game", "film", "music")


def plan_creative_task(product, brief, capabilities):
    """Return planning record; missing dimensions named, never
    silently skipped. capabilities: dict dimension -> tool/route
    or explicit 'not-applicable: reason'."""
    product = str(product).lower()
    gaps = []
    for dim in DIMENSIONS:
        route = str(capabilities.get(dim, "")).strip()
        if not route:
            gaps.append(dim)
    return {
        "product": product,
        "known_product": product in PRODUCTS,
        "brief": brief,
        "capabilities": dict(capabilities),
        "gaps": gaps,
        "ready_to_produce": not gaps,
        "law": ("full-capability use before proof; alive, "
                "beautiful, consistent; no shallow diffusion "
                "cut-and-paste; internal gate before grade"),
    }


def proof_gate(plan, scores, threshold=80, floor=60):
    """scores: dimension -> 0..100 measured/graded internally.
    Pass only if plan complete, every dimension scored, mean at
    threshold and none below floor. Unmeasured = failed."""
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
    return {"pass": mean >= threshold and not low,
            "mean": round(mean, 1), "below_floor": low}
