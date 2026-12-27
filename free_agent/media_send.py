"""Media send, WhatsApp method Slice 1 (v1.0.50) — pure logic.

Pick, caption, send instantly; upload/process after. The
composer never blocks on loading/copying/understanding.
Per specs/2026-12-12-lille-media-send-whatsapp-method.md §1/§3/§5.
Vision is a labelled gap: stored-and-noted honesty, never a
claim to have seen. Media is private by default (local-only).
"""
BATCH_CAP = 10
SIZE_CAPS = {"image": 25 * 1024 * 1024,
             "video": 100 * 1024 * 1024,
             "file": 50 * 1024 * 1024}
STATES = ("sent-local", "queued", "processing", "ready", "failed")
_TRANSITIONS = {
    "sent-local": {"queued", "failed"},
    "queued": {"processing", "failed"},
    "processing": {"ready", "failed", "queued"},  # launch reconcile
    "ready": set(),
    "failed": {"queued"},  # retry per item, media kept
}

def kind_of(mime):
    mime = (mime or "").lower()
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/"):
        return "video"
    return "file"

def accept_batch(items):
    """items: [{name,mime,size}] -> (accepted, notes).
    Over-cap batch keeps first 10 and says so; oversized
    item is skipped plainly, batch proceeds."""
    notes, accepted = [], []
    if len(items) > BATCH_CAP:
        notes.append(f"Keeping the first {BATCH_CAP} items; "
                     f"{len(items) - BATCH_CAP} not added.")
        items = items[:BATCH_CAP]
    for it in items:
        kind = kind_of(it.get("mime"))
        size = it.get("size")
        if size is not None and size > SIZE_CAPS[kind]:
            notes.append(
                f"{it.get('name','item')} is over the "
                f"{SIZE_CAPS[kind] // (1024*1024)} MB {kind} "
                "limit — skipped, the rest still send.")
            continue
        accepted.append({**it, "kind": kind, "state": "sent-local"})
    return accepted, notes

def can_send(text, items):
    """Send enabled whenever strip non-empty or text present.
    No loading gate, ever."""
    return bool((text or "").strip()) or bool(items)

def transition(item, to):
    if to not in _TRANSITIONS.get(item.get("state"), set()):
        return False
    item["state"] = to
    return True

def reconcile_on_launch(items):
    """Items stuck processing at launch reset to queued."""
    for it in items:
        if it.get("state") == "processing":
            it["state"] = "queued"
    return items

def item_label(item):
    state = item.get("state")
    if state == "ready":
        return ("Lille can't see pictures yet — saved with "
                "your caption" if item.get("kind") == "image"
                else "Saved with your caption — not watched yet"
                if item.get("kind") == "video"
                else "Saved with your caption")
    if state == "failed":
        return f"Couldn't save this one ({item.get('error','unknown')}) — tap to retry"
    if state == "queued":
        return "Queued — will process in the background"
    if state == "processing":
        return "Processing in the background…"
    return "Sent"

def turn_content(caption, items):
    """Caption + media as one turn; exact caption preserved."""
    markers = []
    for i, it in enumerate(items, 1):
        if it.get("kind") == "image":
            markers.append(f"[image {i}: not yet seen]")
        elif it.get("kind") == "video":
            markers.append(f"[video {i}: not watched]")
        else:
            markers.append(f"[file {i}: {it.get('name','file')}, "
                           f"{it.get('mime') or 'unknown type'}]")
    note = ("Note: attachments are stored on this phone and "
            "noted by name — do not claim to have seen, "
            "watched, or read their contents.")
    parts = [p for p in [(caption or ""), *markers, note] if p]
    return "\n".join(parts)

def display_text(caption, items):
    names = ", ".join(it.get("name", "attachment") for it in items)
    base = f"[attachment: {names}]" if items else ""
    return f"{caption} {base}".strip() if caption else base

# --- 1.0.78: retry/dedupe hardening (instant-send law) ---
MAX_RETRIES = 5

def dedupe_batch(items, seen_hashes=()):
    """Same content twice in one batch (or already stored)
    is kept once and named; caption/send never blocks."""
    seen, kept, notes = set(seen_hashes), [], []
    for it in items:
        h = it.get("content_hash")
        if h and h in seen:
            notes.append(f"{it.get('name','item')} is already "
                         "in this chat — not added twice.")
            continue
        if h:
            seen.add(h)
        kept.append(it)
    return kept, notes

def retry_plan(item):
    """Failed item: bounded exponential backoff, media kept.
    Returns (retry: bool, delay_seconds, label). Never
    retries a ready item; never drops the item."""
    if item.get("state") != "failed":
        return False, 0, item_label(item)
    n = int(item.get("retries", 0))
    if n >= MAX_RETRIES:
        return False, 0, ("Couldn't save this one after "
            f"{MAX_RETRIES} tries — it stays in the chat; "
            "tap to retry by hand.")
    return True, min(300, 5 * (2 ** n)), (
        f"Retrying in the background (try {n + 1} of "
        f"{MAX_RETRIES}) — the item stays sent meanwhile.")

def apply_retry(item):
    ok, delay, label = retry_plan(item)
    if ok:
        item["retries"] = int(item.get("retries", 0)) + 1
        transition(item, "queued")
    return ok, delay, label
