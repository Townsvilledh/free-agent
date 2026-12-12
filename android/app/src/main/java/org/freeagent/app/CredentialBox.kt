package org.freeagent.app

import android.content.Context
import android.graphics.Color
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject

/**
 * Secure credential-entry box (v1.0.43 — Ethuram: "Even
 * box for filling in credentials just like yours").
 * When Lille needs a login, password, API key or
 * one-time code, a secure card appears in the chat; the
 * value goes straight into the encrypted vault
 * (DeviceVault); it never passes through the chat
 * transcript, never reaches the model, never appears in
 * logs or task records. Receipts are built from the
 * request alone, never from the value, so a value
 * cannot leak through them by construction. Mirror of
 * free_agent/credbox.py; both pinned by tests with
 * dummy values.
 *
 * Flow: a task calls request_credential{service,kind}
 * and parks (PAUSED, approvalKind=credential, the
 * request on the record — service + kind only). The
 * chat renders the card. Submit writes to the vault
 * (username_password / api_key) or holds the code in
 * memory for the one waiting step (one_time_code —
 * never stored, consumed once by browser_type_secret
 * under its credbox key name, then gone). Chat shows
 * only the receipt line. Cancel leaves a plain
 * "not saved" line; the task resumes and continues
 * honestly or parks — never a fallback asking for the
 * secret in chat text.
 */
object CredentialBox {

    const val KIND_USERNAME_PASSWORD = "username_password"
    const val KIND_API_KEY = "api_key"
    const val KIND_ONE_TIME_CODE = "one_time_code"
    val KINDS = setOf(
        KIND_USERNAME_PASSWORD, KIND_API_KEY,
        KIND_ONE_TIME_CODE
    )

    const val REQUEST_FIELD = "credentialRequest"
    const val APPROVAL_KIND = "credential"

    fun validRequest(service: String, kind: String): Boolean =
        kind in KINDS && service.trim().isNotEmpty() &&
            service.trim().length <= 80

    /** Vault key name derived from the service only. */
    fun vaultKeyFor(service: String, kind: String): String {
        val base = service.trim().lowercase()
            .replace(Regex("[^A-Za-z0-9_.-]+"), "-")
            .trim('-', '.')
            .ifEmpty { "service" }
        val suffix = when (kind) {
            KIND_USERNAME_PASSWORD -> "password"
            KIND_API_KEY -> "api-key"
            else -> "code"
        }
        return "credbox.$base.$suffix".take(64)
    }

    fun storesValue(kind: String): Boolean =
        kind == KIND_USERNAME_PASSWORD || kind == KIND_API_KEY

    fun receiptLine(
        service: String, kind: String, saved: Boolean = true
    ): String {
        val name = service.trim()
        if (!saved) {
            return "Not saved for $name — nothing was stored."
        }
        if (kind == KIND_ONE_TIME_CODE) {
            return "Code for $name received — used for " +
                "this step only, not stored."
        }
        return "Saved for $name — stored securely."
    }

    fun cardExplainer(kind: String): String =
        if (kind == KIND_ONE_TIME_CODE) {
            "This goes straight to the waiting step on " +
                "this device. It is not stored, and Lille " +
                "never sees it in chat."
        } else {
            "This goes to secure storage on this device. " +
                "Lille never sees it in chat."
        }

    fun cardTitle(service: String, kind: String): String =
        when (kind) {
            KIND_USERNAME_PASSWORD ->
                "Sign-in for ${service.trim()}"
            KIND_API_KEY -> "API key for ${service.trim()}"
            else -> "One-time code for ${service.trim()}"
        }

    // One-time codes live ONLY here, in memory, until
    // the waiting step consumes them once. Never on
    // disk, never in a record, never in chat.
    private val pendingCodes = mutableMapOf<String, String>()

    fun holdOneTimeCode(key: String, code: String) {
        synchronized(pendingCodes) { pendingCodes[key] = code }
    }

    /** Consume (once) a held one-time code by its
     *  credbox key name. Second call returns null. */
    fun consumeOneTimeCode(key: String): String? =
        synchronized(pendingCodes) { pendingCodes.remove(key) }

    fun hasOneTimeCode(key: String): Boolean =
        synchronized(pendingCodes) { pendingCodes.containsKey(key) }

    /**
     * Submit from the card. [username] is account
     * metadata (recorded beside the vault key name, like
     * the existing accounts record); [secret] is the
     * password / API key / code. Returns the receipt
     * line for chat, or null when the vault write failed
     * (the card stays, nothing is claimed saved). The
     * secret crosses into exactly one sink: the vault,
     * or the in-memory code holder.
     */
    fun submit(
        context: Context, service: String, kind: String,
        username: String, secret: String
    ): String? {
        if (!validRequest(service, kind)) return null
        if (secret.isEmpty()) return null
        val key = vaultKeyFor(service, kind)
        if (kind == KIND_ONE_TIME_CODE) {
            holdOneTimeCode(key, secret)
            return receiptLine(service, kind)
        }
        val vault = DeviceVault(context)
        if (!vault.putSecret(key, secret)) return null
        if (kind == KIND_USERNAME_PASSWORD &&
            username.isNotBlank()
        ) {
            vault.recordAccount(
                service.trim(), username.trim(), key
            )
        }
        return receiptLine(service, kind)
    }

    private val SECRET_NOUN_RE = Regex(
        "\\b(password|passcode|api[\\s_-]?key|secret key|" +
            "one[\\s-]?time code|otp|verification code|" +
            "private key|seed phrase)\\b",
        RegexOption.IGNORE_CASE
    )
    private val CHAT_ASK_RE = Regex(
        "\\b(type|paste|send|enter|give|share|tell|write|" +
            "reply with|respond with)\\b[^.!?\\n]{0,60}$",
        RegexOption.IGNORE_CASE
    )

    /** True when a message asks the user to put a secret
     *  into the chat itself — the defect the box
     *  replaces. Naming the secure box is not an ask.
     *  Mirror of credbox.asks_secret_in_chat. */
    fun asksSecretInChat(text: String): Boolean {
        val low = text.lowercase()
        if ("secure" in low &&
            ("box" in low || "card" in low ||
                "storage" in low)
        ) {
            return false
        }
        for (m in SECRET_NOUN_RE.findAll(text)) {
            val before = text.substring(
                maxOf(0, m.range.first - 80), m.range.first
            )
            if (CHAT_ASK_RE.containsMatchIn(before)) {
                return true
            }
            val after = text.substring(
                m.range.last + 1,
                minOf(text.length, m.range.last + 61)
            )
            if (Regex(
                    "^\\s*(here|in (the )?chat|below)\\b",
                    RegexOption.IGNORE_CASE
                ).containsMatchIn(after)
            ) {
                return true
            }
        }
        return false
    }

    /** The pending request on a task record, or null. */
    fun pendingRequest(task: JSONObject): Pair<String, String>? {
        val req = task.optJSONObject(REQUEST_FIELD) ?: return null
        val service = req.optString("service")
        val kind = req.optString("kind")
        return if (validRequest(service, kind)) {
            service to kind
        } else {
            null
        }
    }

    /**
     * Build the in-thread card. Masked input with
     * show/hide, submit/cancel, the one plain explainer
     * line. [onSubmit] receives (username, secret) —
     * the caller writes via [submit] and posts only the
     * receipt; the secret never enters chat state.
     * Fields clear themselves on submit/cancel.
     */
    fun buildCard(
        context: Context, service: String, kind: String,
        onSubmit: (String, String) -> Unit,
        onCancel: () -> Unit
    ): View {
        val dp = context.resources.displayMetrics.density
        fun px(v: Int) = (v * dp).toInt()
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundResource(R.drawable.bg_card)
            setPadding(px(14), px(14), px(14), px(14))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(0, px(6), 0, px(6)) }
        }
        card.addView(TextView(context).apply {
            text = cardTitle(service, kind)
            setTextColor(Color.parseColor("#F5EFE7"))
            textSize = 17f
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        })
        card.addView(TextView(context).apply {
            text = cardExplainer(kind)
            setTextColor(Color.parseColor("#ADA294"))
            textSize = 13f
            setPadding(0, px(4), 0, px(10))
        })
        val usernameField = if (
            kind == KIND_USERNAME_PASSWORD
        ) {
            EditText(context).apply {
                hint = "Username or email"
                setTextColor(Color.parseColor("#F5EFE7"))
                setHintTextColor(Color.parseColor("#ADA294"))
                inputType = InputType.TYPE_CLASS_TEXT or
                    InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
                minHeight = px(48)
                contentDescription = "Username for $service"
            }.also { card.addView(it) }
        } else {
            null
        }
        val secretField = EditText(context).apply {
            hint = when (kind) {
                KIND_USERNAME_PASSWORD -> "Password"
                KIND_API_KEY -> "API key"
                else -> "One-time code"
            }
            setTextColor(Color.parseColor("#F5EFE7"))
            setHintTextColor(Color.parseColor("#ADA294"))
            inputType = InputType.TYPE_CLASS_TEXT or
                InputType.TYPE_TEXT_VARIATION_PASSWORD
            minHeight = px(48)
            contentDescription = hint
        }
        card.addView(secretField)
        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, px(10), 0, 0)
        }
        var shown = false
        val toggle = Button(context).apply {
            text = "Show"
            minHeight = px(48)
            contentDescription = "Show or hide the entry"
            setOnClickListener {
                shown = !shown
                secretField.inputType =
                    InputType.TYPE_CLASS_TEXT or
                        if (shown) {
                            InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                        } else {
                            InputType.TYPE_TEXT_VARIATION_PASSWORD
                        }
                text = if (shown) "Hide" else "Show"
                secretField.setSelection(
                    secretField.text.length
                )
            }
        }
        val cancel = Button(context).apply {
            text = "Cancel"
            minHeight = px(48)
            setOnClickListener {
                secretField.text.clear()
                usernameField?.text?.clear()
                onCancel()
            }
        }
        val save = Button(context).apply {
            text = if (kind == KIND_ONE_TIME_CODE) {
                "Use code"
            } else {
                "Save securely"
            }
            minHeight = px(48)
            setBackgroundResource(R.drawable.bg_button_accent)
            setTextColor(Color.parseColor("#1A1206"))
            setOnClickListener {
                val user = usernameField?.text?.toString() ?: ""
                val secret = secretField.text.toString()
                // Clear before the callback so the value
                // does not linger in the view hierarchy.
                secretField.text.clear()
                usernameField?.text?.clear()
                onSubmit(user, secret)
            }
        }
        row.addView(toggle)
        row.addView(cancel)
        row.addView(save)
        card.addView(row)
        return card
    }
}
