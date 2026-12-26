"""Route-hang discipline (v1.0.58) — canonical facts.

Born of Ethuram's phone defect 2026-12-15 17:00 WAT:
stuck "waiting route / thinking" 17+ minutes, no reply,
status said nothing useful. Diagnosis claimed-vs-
shipped: the 90 s stream deadline (v1.0.49) lived only
in the Python router and fired only when a stream line
arrived; the phone had no overall call deadline
(readTimeout is inactivity — a slow drip reset it), the
queued route polled ~6 minutes plus drip reads, and
retryable exhaustion re-scheduled itself escalating
with no bound behind a static thinking bubble.
"""


def description():
    """Canonical route-hang description: every surface
    quotes this. Work terms only — no route names, no
    errors, no mechanics on the surface (seamless law)."""
    return (
        "Route-hang discipline: every attempt to get an "
        "answer carries an overall deadline (45 seconds "
        "for a direct attempt, 90 seconds for a queued "
        "attempt, submit and polls together), enforced "
        "even if nothing ever arrives — a hung or "
        "slow-drip attempt is cut and the next way is "
        "tried immediately and invisibly, with no route "
        "names or errors shown. One reply walk is "
        "bounded (4 minutes in chat, 3 minutes for one "
        "task step): by then there is a reply, a partial "
        "reply, or one plain honest line — never silent "
        "stuck thinking. If every way is resting, the "
        "work waits only until the shortest rest ends "
        "(wake on new capacity) and continues on its "
        "own; it does not sleep longer and longer. The "
        "live status says what she is doing, what she "
        "is waiting on, how long it has been, and when "
        "it last moved. Phone re-test is the acceptance "
        "proof; not claimed resolved until then.")
