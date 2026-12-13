package org.freeagent.app

import java.math.BigInteger

/**
 * The main-page wallet card's summary (v1.0.1): her
 * companion wallet at a glance, across its families, with
 * the balances law in miniature — every figure is a real
 * value, a true zero, or an honest "couldn't load"; a
 * failed read NEVER renders as a number, and zero-balance
 * non-native tokens are not listed (the Assets-view rule).
 *
 * Pure formatting — MainActivity feeds it the engines'
 * AssetBalance lists; WalletActivity keeps the full view.
 */
object WalletSummary {

    /** One family's glance state. */
    sealed class Family {
        /** No keyset for this family yet. */
        object NotSetUp : Family()

        /** Still reading. */
        object Loading : Family()

        /** Loaded (or partially loaded) entries. */
        data class Loaded(
            val entries: List<WalletEngine.AssetBalance>
        ) : Family()
    }

    const val TITLE = "Lille's wallet"
    const val NOT_SET_UP_LINE = "Lille's wallet — not set up yet"

    /**
     * One family's line: "Bitcoin · BTC 0.0004" — the native
     * asset always shows (even a true zero); held non-native
     * tokens join it; a failed native read says so plainly.
     */
    fun familyLine(label: String, family: Family): String =
        when (family) {
            is Family.NotSetUp -> "$label · not set up"
            is Family.Loading -> "$label · loading…"
            is Family.Loaded -> loadedLine(label, family.entries)
        }

    private fun loadedLine(
        label: String, entries: List<WalletEngine.AssetBalance>
    ): String {
        if (entries.isEmpty()) return "$label · couldn't load"
        val native = entries.firstOrNull { it.token.contract == null }
        val parts = mutableListOf<String>()
        if (native == null || native.raw == null) {
            parts.add("couldn't load")
        } else {
            parts.add(
                "${native.token.symbol} " +
                    Evm.formatUnits(native.raw, native.token.decimals)
            )
        }
        for (e in entries) {
            if (e === native) continue
            val raw = e.raw ?: continue // failed token read: omitted, never zeroed
            if (raw == BigInteger.ZERO) continue // not held: not listed
            parts.add(
                "${e.token.symbol} " +
                    Evm.formatUnits(raw, e.token.decimals)
            )
        }
        // Partial token failure is the warning ROW in
        // rows()/cardText (v1.0.44), not a joined fragment
        // here that reads like a token name.
        return "$label · " + parts.joinToString(" · ")
    }

    /** One structured card row (v1.0.44 UX queue):
     *  family label, value, and state kept apart — a
     *  failed read is a state, never a value, and the
     *  partial-load warning is its own row instead of a
     *  "·"-joined fragment that read like a token name. */
    enum class RowState { VALUE, LOADING, NOT_SET_UP, FAILED, WARNING }

    data class Row(
        val label: String,
        val value: String,
        val state: RowState
    )

    fun rows(
        families: List<Pair<String, Family>>
    ): List<Row> {
        val out = mutableListOf<Row>()
        // Failed reads named by family + symbol
        // (v1.0.48): the old generic warning sat under
        // true-zero native rows and read as "these
        // zeros are unknown". Naming exactly what
        // failed makes the zeros that DID load read
        // as the true zeros they are.
        val failed = mutableListOf<String>()
        for ((label, family) in families) {
            when (family) {
                is Family.NotSetUp -> out.add(
                    Row(label, "not set up",
                        RowState.NOT_SET_UP)
                )
                is Family.Loading -> out.add(
                    Row(label, "loading…", RowState.LOADING)
                )
                is Family.Loaded -> {
                    val entries = family.entries
                    val native = entries.firstOrNull {
                        it.token.contract == null
                    }
                    val failedHere = entries
                        .filter { it.raw == null }
                        .map { it.token.symbol }
                    if (failedHere.isNotEmpty()) {
                        failed.add(
                            label + " (" +
                                failedHere.joinToString(", ") +
                                ")"
                        )
                    }
                    if (entries.isEmpty() || native == null ||
                        native.raw == null
                    ) {
                        // Unknown is "—", never 0.00. Any
                        // token that DID load still shows
                        // beside it — a failed native read
                        // must not hide real balances.
                        val loadedTokens = entries
                            .filter {
                                it !== native &&
                                    it.raw != null &&
                                    it.raw != BigInteger.ZERO
                            }
                            .map {
                                "${it.token.symbol} " +
                                    Evm.formatUnits(
                                        it.raw!!,
                                        it.token.decimals
                                    )
                            }
                        val value = listOf(
                            "— couldn't load"
                        ) + loadedTokens
                        out.add(
                            Row(label,
                                value.joinToString(" · "),
                                RowState.FAILED)
                        )
                    } else {
                        val parts = mutableListOf(
                            "${native.token.symbol} " +
                                Evm.formatUnits(
                                    native.raw,
                                    native.token.decimals
                                )
                        )
                        for (e in entries) {
                            if (e === native) continue
                            val raw = e.raw ?: continue
                            if (raw == BigInteger.ZERO) continue
                            parts.add(
                                "${e.token.symbol} " +
                                    Evm.formatUnits(
                                        raw, e.token.decimals
                                    )
                            )
                        }
                        out.add(
                            Row(label,
                                parts.joinToString(" · "),
                                RowState.VALUE)
                        )
                    }
                }
            }
        }
        if (failed.isNotEmpty()) {
            out.add(
                Row(
                    "",
                    "⚠ Couldn't load " +
                        failed.joinToString("; ") +
                        " — failed reads, not zeros. " +
                        "Tap the card to retry those " +
                        "families.",
                    RowState.WARNING
                )
            )
        }
        return out
    }

    /** The card's full text: structured rows rendered
     *  one per line, warning row separate (v1.0.44). */
    fun cardText(families: List<Pair<String, Family>>): String =
        rows(families).joinToString("\n") { row ->
            if (row.label.isEmpty()) row.value
            else "${row.label} · ${row.value}"
        }
}
