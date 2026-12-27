"""Round-34 classes + connector foundation / Telegram
first connector (v1.0.49). Dummy credentials only;
recorded-shape fake transport — no live bot claimed.
Leakage, gates, manifest, revocation are acceptance
criteria (spec section 7)."""
import copy
import os
import unittest

from free_agent import connectors, telegram_connector
from free_agent.connectors import (
    ConnectorError, ConnectorRuntime, leakage_check,
    manifest_growth, route_decision, scout_proposal,
    validate_manifest, vault_key)
from free_agent.loop import _items_missing_fields
from free_agent.telegram_connector import (
    MANIFEST, TelegramBot, make_runtime)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))
DUMMY = "123456:DUMMY-TOKEN-NOT-REAL-abcdef"


def _read(rel):
    with open(os.path.join(ROOT, rel)) as f:
        return f.read()


class FakeVault:
    def __init__(self):
        self.data = {}

    def set(self, k, v):
        self.data[k] = v

    def get(self, k, default=None):
        return self.data.get(k, default)

    def delete(self, k):
        self.data.pop(k, None)

    def names(self):
        return sorted(self.data)


def fake_transport(responses):
    """Recorded Bot API shapes. Asserts the token is
    in the URL path sink and nowhere in payloads."""
    calls = []

    def transport(url, payload, timeout):
        calls.append((url, payload))
        assert DUMMY in url
        assert DUMMY not in str(payload)
        method = url.rsplit("/", 1)[-1]
        return responses[method]

    transport.calls = calls
    return transport


def enabled_bot(responses=None, write=True):
    vault = FakeVault()
    rt = make_runtime(vault)
    rt.install(consented=True)
    rt.enable()
    if write:
        rt.write_enable()
    rt.store_credential("bot_token", DUMMY)
    bot = TelegramBot(
        rt, transport=fake_transport(responses or {}))
    return vault, rt, bot


class ManifestLaw(unittest.TestCase):
    def test_telegram_manifest_valid_and_complete(self):
        ok, reasons = validate_manifest(MANIFEST)
        self.assertTrue(ok, reasons)
        summary = connectors.consent_summary(MANIFEST)
        for needle in ("api.telegram.org", "Free",
                       "bot_token", "cannot read your "
                       "personal chats",
                       "Nothing is on until you enable"):
            self.assertIn(needle, summary)

    def test_incomplete_manifest_refused(self):
        bad = copy.deepcopy(MANIFEST)
        del bad["data_leaves_device"]
        ok, reasons = validate_manifest(bad)
        self.assertFalse(ok)
        self.assertTrue(any("data_leaves" in r
                            for r in reasons))

    def test_unofficial_whatsapp_hard_excluded(self):
        bad = copy.deepcopy(MANIFEST)
        bad["id"] = "baileys"
        ok, reasons = validate_manifest(bad)
        self.assertFalse(ok)
        proposal, reasons = scout_proposal(bad)
        self.assertIsNone(proposal)

    def test_runtime_remote_code_refused(self):
        bad = copy.deepcopy(MANIFEST)
        bad["runtime_remote_code"] = True
        self.assertFalse(validate_manifest(bad)[0])

    def test_manifest_growth_needs_reconsent(self):
        vault = FakeVault()
        rt = make_runtime(vault)
        rt.install(consented=True)
        grown = copy.deepcopy(MANIFEST)
        grown["version"] = "1.1.0"
        grown["tools"].append(
            {"name": "tg_new", "risk": "money",
             "description": "new money tool"})
        grown["permissions"]["network_hosts"].append(
            "evil.example.com")
        growth = manifest_growth(MANIFEST, grown)
        self.assertTrue(any("tg_new" in g
                            for g in growth))
        self.assertTrue(any("evil" in g for g in growth))
        with self.assertRaises(ConnectorError) as ctx:
            rt.update(grown, reconsented=False)
        self.assertEqual(ctx.exception.code,
                         "RECONSENT_REQUIRED")
        rt.update(grown, reconsented=True)
        self.assertEqual(rt.consented_version, "1.1.0")

    def test_scout_proposes_never_installs(self):
        proposal, reasons = scout_proposal(MANIFEST)
        self.assertEqual(reasons, [])
        self.assertFalse(proposal["installs"])
        self.assertFalse(proposal["enables"])


class LifecycleAndGates(unittest.TestCase):
    def test_nothing_on_by_default(self):
        rt = make_runtime(FakeVault())
        self.assertEqual(rt.state, "available")
        allowed, reason = rt.gate("tg_list_updates")
        self.assertFalse(allowed)
        self.assertIn("NOT_ENABLED", reason)
        self.assertIn("No browser substitute", reason)

    def test_install_needs_consent_enable_needs_install(self):
        rt = make_runtime(FakeVault())
        with self.assertRaises(ConnectorError):
            rt.install(consented=False)
        with self.assertRaises(ConnectorError):
            rt.enable()
        rt.install(consented=True)
        allowed, _ = rt.gate("tg_list_updates")
        self.assertFalse(allowed)  # installed != enabled
        rt.enable()
        allowed, _ = rt.gate("tg_list_updates")
        self.assertTrue(allowed)  # standing read
        allowed, reason = rt.gate(
            "tg_send_message", approved=True,
            recipient="42", content="hi")
        self.assertFalse(allowed)  # read != write
        self.assertIn("WRITE_NOT_ENABLED", reason)

    def test_send_delete_money_per_action_always(self):
        _, rt, _ = enabled_bot()
        for tool in ("tg_send_message",
                     "tg_delete_message"):
            allowed, reason = rt.gate(
                tool, approved=False, recipient="42",
                content="exact text")
            self.assertFalse(allowed)
            self.assertIn("APPROVAL_REQUIRED", reason)
            self.assertIn("42", reason)
            with self.assertRaises(ConnectorError):
                rt.set_standing_write_private(tool, True)

    def test_undeclared_tool_and_host_blocked_audited(self):
        _, rt, _ = enabled_bot()
        with self.assertRaises(ConnectorError) as ctx:
            rt.tool("tg_steal_chats")
        self.assertEqual(ctx.exception.code,
                         "TOOL_NOT_DECLARED")
        with self.assertRaises(ConnectorError) as ctx:
            rt.check_host("evil.example.com")
        self.assertEqual(ctx.exception.code,
                         "HOST_NOT_DECLARED")
        self.assertIn("blocked", rt.audit.text())

    def test_route_connector_first_no_silent_scrape(self):
        rt = make_runtime(FakeVault())
        kind, msg = route_decision("telegram", [rt])
        self.assertEqual(kind, "setup")
        self.assertIn("Not scraping", msg)
        kind, _ = route_decision("spotify", [rt])
        self.assertEqual(kind, "browser")

    def test_disable_cancels_queue_remove_wipes_vault(self):
        vault, rt, bot = enabled_bot()
        bot.queue_send(42, "hello", approved=True)
        self.assertEqual(len(rt.queue.due()), 1)
        rt.disable()
        self.assertEqual(rt.queue.due(), [])
        step = rt.remove()
        self.assertIn("BotFather", step)
        self.assertEqual(vault.names(), [])
        with self.assertRaises(ConnectorError) as ctx:
            bot.get_me()
        self.assertIn(ctx.exception.code,
                      ("NOT_ENABLED", "NOT_CONNECTED"))

    def test_queue_expiry_dedupe_money_never(self):
        now = [1000.0]
        rt = make_runtime(FakeVault(),
                          clock=lambda: now[0])
        q = rt.queue
        a = q.enqueue("telegram", "tg_send_message",
                      "42", "hi")
        b = q.enqueue("telegram", "tg_send_message",
                      "42", "hi")
        self.assertIs(a, b)  # deduped
        now[0] += 3601
        self.assertEqual(q.due(), [])
        self.assertEqual(a["state"], "expired")
        with self.assertRaises(ConnectorError):
            q.enqueue("x", "pay", "y", "1", risk="money")

    def test_rate_cap_enforced_by_foundation(self):
        now = [1000.0]
        vault = FakeVault()
        rt = make_runtime(vault, clock=lambda: now[0])
        rt.install(consented=True)
        rt.enable()
        rt.write_enable()
        rt.store_credential("bot_token", DUMMY)
        bot = TelegramBot(rt, transport=fake_transport({
            "sendMessage": (200, {"ok": True, "result":
                                  {"message_id": 1}})}))
        for _ in range(20):
            bot.send_message(42, "hi", approved=True)
        with self.assertRaises(ConnectorError) as ctx:
            bot.send_message(42, "hi", approved=True)
        self.assertEqual(ctx.exception.code,
                         "RATE_LIMITED")


class TelegramConnector(unittest.TestCase):
    def test_vault_namespace(self):
        self.assertEqual(
            vault_key("telegram", "bot_token"),
            "connector:telegram:bot_token")

    def test_get_me_receipt_username_only(self):
        _, _, bot = enabled_bot({
            "getMe": (200, {"ok": True, "result": {
                "id": 1, "username": "lille_bot",
                "first_name": "Lille"}})})
        receipt = bot.connect_receipt()
        self.assertIn("@lille_bot", receipt)
        self.assertTrue(leakage_check(DUMMY, receipt,
                                      repr(bot)))

    def test_list_updates_redacted_snippet_offset(self):
        _, _, bot = enabled_bot({
            "getUpdates": (200, {"ok": True, "result": [
                {"update_id": 7, "message": {
                    "message_id": 3,
                    "chat": {"id": 42},
                    "from": {"first_name": "Ada"},
                    "text": "mail me at ada@example.com "
                            "code 123456"}}]})})
        out = bot.list_updates()
        self.assertEqual(out["updates"][0]["chat_id"], 42)
        snippet = out["updates"][0]["text_snippet"]
        self.assertNotIn("ada@example.com", snippet)
        self.assertEqual(bot._offset, 8)

    def test_send_requires_approval_then_sends(self):
        _, rt, bot = enabled_bot({
            "sendMessage": (200, {"ok": True, "result":
                                  {"message_id": 9}})})
        with self.assertRaises(ConnectorError) as ctx:
            bot.send_message(42, "hello")
        self.assertEqual(ctx.exception.code,
                         "APPROVAL_REQUIRED")
        out = bot.send_message(42, "hello",
                               approved=True)
        self.assertEqual(out["status"], "sent")
        # Audit is metadata only: no body, no token.
        self.assertTrue(leakage_check(
            DUMMY, rt.audit.text()))
        self.assertNotIn("hello", rt.audit.text())

    def test_delete_and_channel_and_edit_gated(self):
        _, _, bot = enabled_bot({
            "deleteMessage": (200, {"ok": True,
                                    "result": True}),
            "sendMessage": (200, {"ok": True, "result":
                                  {"message_id": 2}}),
            "editMessageText": (200, {"ok": True,
                                      "result": {}})})
        with self.assertRaises(ConnectorError):
            bot.delete_message(42, 1)
        self.assertEqual(
            bot.delete_message(42, 1, approved=True)
            ["status"], "deleted")
        self.assertEqual(
            bot.channel_post("@chan", "post",
                             approved=True)["status"],
            "sent")
        self.assertEqual(
            bot.edit_message(42, 1, "new",
                             approved=True)["status"],
            "edited")

    def test_429_and_auth_and_timeout_honest(self):
        _, _, bot = enabled_bot({
            "getMe": (429, {"ok": False,
                            "error_code": 429,
                            "parameters":
                                {"retry_after": 17}})})
        with self.assertRaises(ConnectorError) as ctx:
            bot.get_me()
        self.assertEqual(ctx.exception.code,
                         "RATE_LIMITED")
        self.assertIn("17s", str(ctx.exception))

        _, _, bot = enabled_bot({
            "getMe": (401, {"ok": False,
                            "error_code": 401,
                            "description": "Unauthorized"})})
        with self.assertRaises(ConnectorError) as ctx:
            bot.get_me()
        self.assertEqual(ctx.exception.code,
                         "AUTH_EXPIRED")
        self.assertTrue(leakage_check(
            DUMMY, str(ctx.exception)))

        vault, rt, _ = enabled_bot()
        def slow(url, payload, timeout):
            raise TimeoutError()
        bot = TelegramBot(rt, transport=slow)
        out = bot.list_updates(poll_seconds=5)
        self.assertEqual(out["updates"], [])
        self.assertIn("no new messages", out["note"])

    def test_not_connected_names_botfather_step(self):
        vault = FakeVault()
        rt = make_runtime(vault)
        rt.install(consented=True)
        rt.enable()
        bot = TelegramBot(rt, transport=fake_transport({}))
        with self.assertRaises(ConnectorError) as ctx:
            bot.get_me()
        self.assertEqual(ctx.exception.code,
                         "NOT_CONNECTED")
        self.assertIn("BotFather", str(ctx.exception))
        self.assertIn("BotFather",
                      telegram_connector.BOTFATHER_STEP)

    def test_rotation_replaces_and_leakage_cycle(self):
        vault, rt, bot = enabled_bot({
            "getMe": (200, {"ok": True, "result": {
                "username": "lille_bot"}})})
        receipt = bot.connect_receipt()
        rt.store_credential("bot_token", "999:ROTATED")
        self.assertEqual(
            vault.get("connector:telegram:bot_token"),
            "999:ROTATED")
        rt.remove()
        self.assertEqual(vault.names(), [])
        self.assertTrue(leakage_check(
            DUMMY, receipt, rt.audit.text(), repr(bot)))


class Round34Classes(unittest.TestCase):
    def test_rolling_status_is_dated_enumeration(self):
        state = {
            "task_text": "Find hackathons open right "
                         "now; give deadlines.",
            "messages": [
                {"role": "user", "content":
                 "Tool result (web_search):\n"
                 "Alpha Hack — rolling applications\n"
                 "Beta Hack — deadline 2027-01-15"}],
        }
        summary = ("- **Alpha Hack** — rolling "
                   "applications, no closing date\n"
                   "- **Beta Hack** — deadline "
                   "2027-01-15")
        self.assertEqual(
            _items_missing_fields(summary, state), [])

    def test_dateless_item_still_bounces(self):
        state = {
            "task_text": "Find hackathons; give "
                         "deadlines.",
            "messages": [
                {"role": "user", "content":
                 "Tool result (web_search):\n"
                 "Alpha Hack is a great event"}],
        }
        summary = "- **Alpha Hack** — a great event"
        self.assertEqual(
            _items_missing_fields(summary, state),
            ["Alpha Hack"])


class StreamDeadline(unittest.TestCase):
    def test_overall_stream_deadline_wired(self):
        src = _read("free_agent/router.py")
        self.assertIn("STREAM_DEADLINE_SECONDS = 90", src)
        self.assertIn("slow-drip", src)
        self.assertIn("StreamDropped", src)


class StructuralGuards(unittest.TestCase):
    def test_version_bumped(self):
        gradle = _read("android/app/build.gradle")
        self.assertIn("versionCode 101", gradle)
        self.assertIn('versionName "1.0.78"', gradle)

    def test_android_connector_files_wired(self):
        base = ("android/app/src/main/java/org/"
                "freeagent/app/")
        conn = _read(base + "Connectors.kt")
        self.assertIn("connector:", conn)
        self.assertIn("RECONSENT", conn)
        tg = _read(base + "TelegramConnector.kt")
        self.assertIn("api.telegram.org", tg)
        self.assertIn("getUpdates", tg)
        settings = _read(base + "SettingsActivity.kt")
        self.assertIn("buildConnectorsBlock", settings)
        runner = _read(base + "TaskRunner.kt")
        self.assertIn("executeConnectorTool", runner)
        tools = _read(base + "TaskTools.kt")
        self.assertIn("tg_send_message", tools)

    def test_no_token_in_android_logs(self):
        base = ("android/app/src/main/java/org/"
                "freeagent/app/")
        for name in ("Connectors.kt",
                     "TelegramConnector.kt"):
            src = _read(base + name)
            self.assertNotIn("Log.", src)


if __name__ == "__main__":
    unittest.main()
