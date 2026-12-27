"""Deep scout intake (Horizon pattern) — scout what the
work needs, study it in depth, never skim.

Ethuram's direction (27 Dec): Lille scouts the internet
for anything she needs in anything she is doing — music,
art, visuals, whatever — and the means is understanding:
an in-depth scan, not a shallow one; get what she really
needs, study it, understand it. This module is the
deterministic intake half of that loop. It does no
network and holds no keys: the brain (keyless routes
only) does the reading; this module decides what counts
as a need, plans sources by authority, dedupes against
memory, weights sources official > primary > secondhand,
rejects shallow scans at a depth gate, and turns what
survives into a study queue feeding the craft curricula.

Safe X routes are law here: mirrors and official public
routes first (oEmbed, syndication, mirror APIs); never
logged-in scraping, never an automation service that
puts an account at risk, never anything that could get
@jeetethuram limited or banned. A search snippet is a
lead, never evidence.
"""
import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse

# Craft -> curriculum lane the study queue feeds, and the
# primary-source shapes that craft's understanding needs.
CRAFTS = {
    "music": {
        "curriculum": "music-producer",
        "primary_shapes": ("recording listened to and "
                           "measured", "score or lead sheet",
                           "artist or producer interview",
                           "session or stem breakdown"),
        "depth_extra": "listening",
    },
    "art": {
        "curriculum": "design-reference",
        "primary_shapes": ("the work itself, seen whole",
                           "artist statement or process "
                           "record", "museum or archive "
                           "catalogue entry"),
        "depth_extra": "looking",
    },
    "visuals": {
        "curriculum": "directing-visual-grammar",
        "primary_shapes": ("the sequence watched whole",
                           "director or cinematographer "
                           "interview", "storyboard or "
                           "production record"),
        "depth_extra": "watching",
    },
    "video": {
        "curriculum": "video-motion",
        "primary_shapes": ("the clip watched whole",
                           "maker breakdown", "production "
                           "record"),
        "depth_extra": "watching",
    },
    "code": {
        "curriculum": "software-factory",
        "primary_shapes": ("official documentation",
                           "source code", "changelog or "
                           "release notes"),
        "depth_extra": "reading-code",
    },
    "general": {
        "curriculum": "self-improvement-loop",
        "primary_shapes": ("primary document or dataset",
                           "first-hand account"),
        "depth_extra": "reading",
    },
}

# Source tiers, strongest first. Weight is for ordering
# the study queue and for the depth gate; a lower tier
# never outranks a higher one on the same claim.
TIERS = ("official", "primary", "secondhand", "snippet")
TIER_WEIGHT = {"official": 3, "primary": 2,
               "secondhand": 1, "snippet": 0}

# Routes that are always refused, whatever they promise:
# they risk an account or break the keyless law.
BANNED_ROUTES = (
    "logged-in scraping", "logged in scraping",
    "scrape with account", "apify", "cookie session",
    "session cookie", "borrowed account",
    "someone else's account", "paywall bypass",
    "bot-check bypass", "captcha farm",
)
# Safe public routes for X content, in order.
X_SAFE_ROUTES = (
    "official oEmbed (publish.twitter.com/oembed)",
    "public syndication embed",
    "mirror API (fxtwitter-style, public, no login)",
    "search snippet as lead only, then open a mirror",
)

_TRACKING = {"utm_source", "utm_medium", "utm_campaign",
             "utm_term", "utm_content", "fbclid", "gclid",
             "ref", "ref_src", "s", "t"}


def validate_need(need):
    """(ok, reasons) — a scout run starts from a real
    need in current work, not curiosity drift. The need
    names the craft, the exact thing to understand, and
    the work it feeds; without the work, there is no
    way to judge depth or stop."""
    reasons = []
    if not isinstance(need, dict):
        return False, ["need is not an object"]
    craft = str(need.get("craft", "")).strip().lower()
    if craft not in CRAFTS:
        reasons.append(
            f"craft {craft!r} unknown — one of "
            + ", ".join(sorted(CRAFTS)))
    question = str(need.get("question", "")).strip()
    if len(question.split()) < 4:
        reasons.append("question too thin — name the "
                       "exact thing to understand, in "
                       "a full phrase")
    if not str(need.get("feeds", "")).strip():
        reasons.append("need must name the current work "
                       "it feeds (feeds) — scouting with "
                       "no work attached is drift")
    return (not reasons), reasons


def source_plan(need):
    """Ordered source plan for a valid need: official
    first, then primary shapes for the craft, then
    secondhand for orientation and contradiction, X only
    by safe public routes, snippets as leads only.
    Keyless throughout — no route here needs an account
    or a personal key."""
    ok, reasons = validate_need(need)
    if not ok:
        return {"ok": False, "reasons": reasons, "plan": []}
    craft = need["craft"].strip().lower()
    info = CRAFTS[craft]
    q = need["question"].strip()
    plan = [
        {"tier": "official", "route": "official docs, "
         "catalogue, label, museum, or publisher page "
         f"for: {q}", "keyless": True},
    ]
    for shape in info["primary_shapes"]:
        plan.append({"tier": "primary",
                     "route": f"{shape} — {q}",
                     "keyless": True})
    plan.append({"tier": "secondhand",
                 "route": "reputable write-ups and "
                 "criticism for orientation and "
                 "contradiction, checked back against "
                 "primary", "keyless": True})
    plan.append({"tier": "secondhand",
                 "route": "X via safe public routes "
                 "only: " + "; ".join(X_SAFE_ROUTES),
                 "keyless": True})
    plan.append({"tier": "snippet",
                 "route": "keyless search (DuckDuckGo / "
                 "Wikipedia / OpenLibrary) — snippets "
                 "are leads to open, never evidence",
                 "keyless": True})
    return {"ok": True, "reasons": [], "craft": craft,
            "curriculum": info["curriculum"],
            "plan": plan,
            "banned": list(BANNED_ROUTES)}


def route_allowed(route_text):
    """(ok, reason) — any route that risks an account,
    borrows a login, or bypasses a wall is refused
    before it is tried, however good the data looks."""
    low = str(route_text or "").lower()
    for banned in BANNED_ROUTES:
        if banned in low:
            return False, (f"route refused: {banned} — "
                           "never risk an account or a "
                           "login for scout data; use a "
                           "mirror or official route")
    return True, ""


def canonical_url(url):
    """Canonical form for dedupe: scheme/host lowered,
    www and fragment dropped, tracking parameters
    stripped, trailing slash trimmed. The same page
    reached by two campaign links is one source."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    p = urlparse(raw if "://" in raw else "https://" + raw)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/+$", "", p.path or "")
    query = urlencode(sorted(
        (k, v) for k, v in parse_qsl(p.query)
        if k.lower() not in _TRACKING))
    return host + path + (("?" + query) if query else "")


def dedupe_key(source):
    """Stable memory key for one source: canonical URL
    when there is one, else a fingerprint of the
    normalised title. Stored in memory so the next
    scout run never re-studies what is already known."""
    if not isinstance(source, dict):
        return ""
    canon = canonical_url(source.get("url", ""))
    if canon:
        return "url:" + canon
    title = re.sub(r"[^a-z0-9]+", " ",
                   str(source.get("title", "")).lower())
    title = " ".join(title.split())
    if not title:
        return ""
    return "title:" + hashlib.sha256(
        title.encode()).hexdigest()[:16]


def dedupe(sources, seen_keys=()):
    """Split sources into (new, duplicates) against the
    memory keys already studied and within the batch
    itself. Order is preserved; first sighting wins."""
    seen = set(seen_keys or ())
    new, dupes = [], []
    for source in sources or []:
        key = dedupe_key(source)
        if key and key in seen:
            dupes.append(source)
        else:
            if key:
                seen.add(key)
            new.append(source)
    return new, dupes


def tier_of(source):
    tier = str((source or {}).get("tier", "")).strip().lower()
    return tier if tier in TIER_WEIGHT else "secondhand"


def weight(source):
    return TIER_WEIGHT[tier_of(source)]


def rank_sources(sources):
    """Strongest first: official, then primary, then
    secondhand; snippets last and never as evidence.
    Stable within a tier."""
    return sorted(sources or [], key=lambda s: -weight(s))


# Minimum depth: a scan that misses any of these is
# shallow and is rejected, not summarised into looking
# deep. Music/art/visuals additionally require the
# craft's own sense-work (listening/looking/watching)
# on a primary source — reading about a track is not
# hearing it.
MIN_SOURCES = 3
MIN_TIERS = 2


def depth_gate(need, findings):
    """(ok, reasons) — the shallow-scan rejection gate.

    findings: {sources: [{tier, url/title, dated}],
    claims: [{text, source_key}], mechanism: how/why
    it works in her own words, application: what it
    changes in the current work, contradictions: [...]
    or explicit 'none found', sense_work: for
    music/art/visuals, what was heard/seen and measured
    on a primary source}.
    """
    reasons = []
    ok, why = validate_need(need)
    if not ok:
        return False, why
    findings = findings if isinstance(findings, dict) else {}
    sources = [s for s in findings.get("sources") or []
               if isinstance(s, dict)]
    evidence = [s for s in sources if weight(s) > 0]
    if len(evidence) < MIN_SOURCES:
        reasons.append(
            f"shallow: {len(evidence)} evidence sources, "
            f"need at least {MIN_SOURCES} independent "
            "ones (snippets do not count)")
    tiers = {tier_of(s) for s in evidence}
    if len(tiers) < MIN_TIERS:
        reasons.append(
            "shallow: sources from one tier only — "
            "cross-check across tiers (official / "
            "primary / secondhand)")
    if not (tiers & {"official", "primary"}):
        reasons.append(
            "shallow: no official or primary source — "
            "secondhand alone is hearsay, go to the "
            "source itself")
    keys = {dedupe_key(s) for s in evidence}
    claims = findings.get("claims") or []
    if not claims:
        reasons.append("no claims recorded — a scan "
                       "with nothing stated was not "
                       "understood")
    for claim in claims:
        if not isinstance(claim, dict) or \
                claim.get("source_key") not in keys:
            reasons.append(
                "a claim has no evidence source behind "
                "it — every claim traces to a source "
                "that was opened")
            break
    if len(str(findings.get("mechanism", "")).split()) < 8:
        reasons.append(
            "no mechanism: state how and why it works "
            "in your own words, not what it is called")
    if not str(findings.get("application", "")).strip():
        reasons.append(
            "no application: name what this changes in "
            "the current work, or it was trivia")
    if "contradictions" not in findings:
        reasons.append(
            "contradictions not checked — record what "
            "disagreed, or state none found after "
            "looking")
    if any(not s.get("dated") for s in evidence):
        reasons.append(
            "an evidence source is undated — date every "
            "source so stale facts are never read as "
            "current")
    craft = need["craft"].strip().lower()
    sense = CRAFTS[craft]["depth_extra"]
    if sense in ("listening", "looking", "watching") and \
            len(str(findings.get("sense_work", ""))
                .split()) < 6:
        reasons.append(
            f"shallow for {craft}: no {sense} recorded "
            "on a primary source — reading about it is "
            "not experiencing it; note what was heard/"
            "seen and measured")
    return (not reasons), reasons


def study_queue(need, findings, seen_keys=()):
    """Turn gate-passing findings into study items for
    the craft curriculum: strongest sources first, each
    with a study action (experience it, reproduce it,
    teach it back), deduped against memory. A shallow
    scan queues nothing — it goes back for depth."""
    ok, reasons = depth_gate(need, findings)
    craft = str((need or {}).get("craft", "")).strip().lower()
    if not ok:
        return {"ok": False, "reasons": reasons, "queue": []}
    info = CRAFTS[craft]
    fresh, dupes = dedupe(findings.get("sources") or [],
                          seen_keys)
    queue = []
    for source in rank_sources(
            [s for s in fresh if weight(s) > 0]):
        queue.append({
            "curriculum": info["curriculum"],
            "craft": craft,
            "tier": tier_of(source),
            "weight": weight(source),
            "key": dedupe_key(source),
            "title": source.get("title", ""),
            "url": source.get("url", ""),
            "study": [
                f"{info['depth_extra']}: experience the "
                "source itself, whole, before notes",
                "reproduce: make the thing it teaches, "
                "small, in the current work",
                "teach-back: state the mechanism from "
                "memory; gaps send it back to the queue",
            ],
        })
    return {"ok": True, "reasons": [],
            "curriculum": info["curriculum"],
            "queue": queue,
            "already_known": [dedupe_key(s) for s in dupes],
            "mechanism": findings.get("mechanism", ""),
            "application": findings.get("application", "")}


def intake(need, findings=None, seen_keys=()):
    """One entry point: validate the need, plan sources,
    and — when findings come back — gate depth and emit
    the study queue. Returns the stage reached so the
    loop knows whether to read more or study now."""
    planned = source_plan(need)
    if not planned["ok"]:
        return {"stage": "need-rejected", **planned}
    if findings is None:
        return {"stage": "planned", **planned}
    queued = study_queue(need, findings, seen_keys)
    if not queued["ok"]:
        return {"stage": "shallow-rejected",
                "plan": planned["plan"], **queued}
    return {"stage": "study-queued",
            "plan": planned["plan"], **queued}
