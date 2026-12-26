"""Attachment understanding + media viewer logic
(v1.0.52) — pure logic mirroring AttachmentSense.kt.

What is understood locally, for real: text-family files
are read (bounded) on the phone; images/video/audio get
metadata derivatives (dimensions/duration) and thumbnails.
Vision (seeing picture content) is NOT claimed without a
vision route the user opted into — media is private by
default and never uploaded by default. Derivatives live
beside the local copy and are deleted with it.
"""

TEXT_MIMES = ("text/", "application/json",
              "application/xml", "application/x-yaml")
TEXT_EXTS = (".txt", ".md", ".csv", ".json", ".xml",
             ".yaml", ".yml", ".log", ".py", ".kt", ".js",
             ".html", ".css")
EXTRACT_CAP = 20000        # chars fed to the brain
DERIVATIVE_SUFFIX = ".lille-derivative.json"


def kind_of(mime, name=""):
    m = (mime or "").lower()
    if m.startswith("image/"):
        return "image"
    if m.startswith("video/"):
        return "video"
    if m.startswith("audio/"):
        return "audio"
    if m.startswith(TEXT_MIMES) or \
            name.lower().endswith(TEXT_EXTS):
        return "text"
    return "file"


def extract_text(raw_bytes):
    """Bounded local text extraction. Returns (text,
    truncated). Undecodable bytes yield ('', False) —
    never a guessed reading."""
    try:
        text = raw_bytes.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        try:
            text = raw_bytes.decode("utf-8", "strict")
        except Exception:
            return "", False
    if "\x00" in text:
        return "", False
    truncated = len(text) > EXTRACT_CAP
    return text[:EXTRACT_CAP], truncated


def understanding_label(kind, meta):
    """Honest label from what was actually derived."""
    meta = meta or {}
    if kind == "text" and meta.get("chars"):
        return (f"Read on this phone "
                f"({meta['chars']} characters"
                + (", truncated" if meta.get("truncated")
                   else "") + ")")
    if kind == "image" and meta.get("width"):
        seen = ("seen via your opted-in vision route"
                if meta.get("vision") else
                "not seen — no vision route opted in")
        return (f"Image {meta['width']}×{meta['height']} "
                f"saved on this phone; {seen}")
    if kind in ("video", "audio") and meta.get("seconds"):
        return (f"{kind.capitalize()} "
                f"{meta['seconds']}s saved on this phone; "
                "not watched/listened to" if kind == "video"
                else f"Audio {meta['seconds']}s saved on "
                     "this phone")
    return "Saved on this phone with your caption"


def vision_gate(opted_in, route_label=""):
    """Cloud vision is opt-in per route class; default
    is never upload. Returns (allowed, line)."""
    if not opted_in:
        return False, (
            "Pictures stay on this phone — no vision "
            "route is opted in, so Lille has not seen "
            "this image. Opt in under Settings to let a "
            "named route see pictures you send.")
    return True, (f"Pictures you send are uploaded to "
                  f"{route_label or 'the opted-in route'} "
                  "so Lille can see them.")


VISION_ROUTE_LABEL = ("Groq vision (your key, "
                      "meta-llama/llama-4-scout-"
                      "17b-16e-instruct)")

def vision_route_gate(opted_in, has_own_key,
                      private_content=False):
    """Live vision opt-in gate (v1.0.53). All three must
    hold: explicit Settings opt-in, user's own Groq key,
    and content not private-classified. Returns
    (allowed, line naming the exact route or blocker)."""
    if private_content:
        return False, ("Private content is never sent to "
                       "a vision route; the picture stays "
                       "on this phone, not seen.")
    if not opted_in:
        return vision_gate(False)
    if not has_own_key:
        return False, ("Vision is opted in but no own "
                       "Groq key is set, so the picture "
                       "stays on this phone, not seen. Add "
                       "your Groq key in Settings.")
    return True, (f"Opted in: a downscaled copy goes to "
                  f"{VISION_ROUTE_LABEL} in the background "
                  "after your bubble sends; the "
                  "description lands as a follow-up "
                  "naming that route.")

def turn_content(caption, items):
    """items: [{name, kind, text?, meta?}]. Text content
    rides in (it was really read); images carry the
    honest not-seen marker unless vision ran."""
    lines = [caption] if caption else []
    for i, it in enumerate(items, 1):
        if it["kind"] == "text" and it.get("text"):
            lines.append(
                f"[file {i}: {it['name']} — read on this "
                f"phone]\n{it['text']}")
        elif it["kind"] == "image":
            meta = it.get("meta") or {}
            if meta.get("vision") and meta.get("description"):
                lines.append(
                    f"[image {i}: {meta['description']}]")
            else:
                lines.append(f"[image {i}: not seen — no "
                             "vision route opted in]")
        elif it["kind"] == "video":
            lines.append(f"[video {i}: not watched]")
        elif it["kind"] == "audio":
            lines.append(f"[audio {i}: saved, not "
                         "transcribed yet]")
        else:
            lines.append(f"[file {i}: {it['name']}]")
    lines.append(
        "Note: only text marked 'read on this phone' was "
        "actually read; do not claim to have seen, "
        "watched, or heard anything else.")
    return "\n".join(x for x in lines if x)


def retention_plan(files, now_ms, keep_days=90):
    """Derivatives + local copies older than keep_days
    are listed for deletion; originals in the user's
    gallery are never touched (copies only)."""
    cutoff = now_ms - keep_days * 86400 * 1000
    return [f["path"] for f in files
            if f.get("mtime_ms", now_ms) < cutoff]


def viewer_kind(kind):
    return {"image": "image", "video": "video",
            "audio": "audio", "text": "text"}.get(
                kind, "file")
