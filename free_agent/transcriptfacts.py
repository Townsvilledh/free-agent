"""Transcript rendering facts (v1.0.54) — canonical
description mirroring TranscriptFacts.kt. Born of
round-39 transcript probe: she invented a Room DB /
named class detail no tool result showed. Only the
facts below may be claimed; any storage class, DB
engine or unbounded-history claim beyond them is
invented and must not be stated."""

def description():
    return (
        "Transcript: the chat transcript is a "
        "RecyclerView (LinearLayoutManager) with a "
        "TranscriptAdapter holding recycled row "
        "containers — only visible bubbles attach, "
        "rows recycle on scroll (onViewRecycled), so "
        "a long chat does not inflate every bubble "
        "into one ScrollView column. Existing bubble "
        "builders, styling, menus and voices are "
        "unchanged; LinearLayout gravity/margins "
        "convert to FrameLayout params on bind. "
        "Scroll honesty: new content is followed "
        "only when already near the bottom "
        "(TranscriptMath near-bottom, 3 items; "
        "Latest pill otherwise). No database engine "
        "or storage class is named here — do not "
        "invent one (no Room DB claim); phone scroll "
        "behaviour on the Galaxy A12 is unproven "
        "until tested there.")
