"""1.0.79 depth: connector health board, engine-pack
install/delete plans, worktree-discipline pack.
Held-out phrasings: verdicts from state, never vibes;
undeclared native file refuses the whole pack."""
import unittest

from free_agent import connectors, miniagent, skills


def manifest(cid="demo", creds=("api_key",)):
    return {
        "id": cid, "name": "Demo", "version": "1.0",
        "publisher": "own", "source": "own",
        "description": "demo connector",
        "tools": [{"name": "read_it", "risk": "read",
                   "description": "read"},
                  {"name": "send_it", "risk": "send",
                   "description": "send"}],
        "permissions": {"network_hosts": ["api.example.com"],
                        "android": []},
        "auth": {"type": "api_key",
                 "credentials": list(creds)},
        "data_leaves_device": "queries",
        "costs": "free", "privacy_class": "personal",
        "rate_limits": {"send_per_minute": 5,
                        "send_per_day": 50},
        "offline_behaviour": "queue",
    }


class Vault:
    def __init__(self):
        self.d = {}
    def get(self, k):
        return self.d.get(k)
    def set(self, k, v):
        self.d[k] = v
    def delete(self, k):
        self.d.pop(k, None)
    def names(self):
        return list(self.d)


class ConnectorHealthTest(unittest.TestCase):
    def rt(self):
        return connectors.ConnectorRuntime(manifest(), Vault())

    def test_available_is_not_connected_with_step(self):
        h = self.rt().health()
        self.assertEqual(h["verdict"], "NOT_CONNECTED")
        self.assertIn("Settings", h["next_step"])
        self.assertNotIn("api_key", str(h["tools"]))

    def test_installed_is_not_enabled(self):
        r = self.rt(); r.install(True)
        self.assertEqual(r.health()["verdict"],
                         "INSTALLED_NOT_ENABLED")

    def test_enabled_missing_credential_named_no_value(self):
        r = self.rt(); r.install(True); r.enable()
        h = r.health()
        self.assertEqual(h["verdict"], "CREDENTIAL_MISSING")
        self.assertEqual(h["credentials_missing"], ["api_key"])
        self.assertIn("never in chat", h["next_step"])

    def test_ready_read_then_write_gated(self):
        r = self.rt(); r.install(True); r.enable()
        r.store_credential("api_key", "secret-value-123")
        h = r.health()
        self.assertEqual(h["verdict"], "READY_READ")
        self.assertNotIn("secret-value-123", str(h))
        r.write_enable()
        self.assertEqual(r.health()["verdict"],
                         "READY_WRITE_GATED")

    def test_depth_board_empty_and_counts(self):
        self.assertIn("No connectors installed",
                      connectors.depth_report([]))
        r = self.rt()
        board = connectors.depth_report([r])
        self.assertIn("NOT_CONNECTED 1", board)
        self.assertIn("Demo", board)

    def test_queue_and_audit_depth_counted(self):
        r = self.rt(); r.install(True); r.enable()
        r.store_credential("api_key", "x")
        r.write_enable()
        r.queue.enqueue("demo", "send_it", "ada", "hi")
        r.gate("send_it", recipient="ada", content="hi")
        h = r.health()
        self.assertEqual(h["queued"], 1)
        self.assertEqual(
            h["audit_decisions"].get("awaiting_approval"), 1)


class EnginePackPlanTest(unittest.TestCase):
    def good(self):
        return [(f, 1000)
                for f in miniagent.ENGINE_PACK_FILES]

    def test_exact_set_passes(self):
        ok, reasons, plan = \
            miniagent.engine_pack_install_plan(
                self.good(), miniagent.ENGINE_PACKS[0])
        self.assertTrue(ok, reasons)
        self.assertEqual(len(plan["files"]), 7)

    def test_undeclared_file_refuses_whole_pack(self):
        entries = self.good() + [("libevil.so", 10)]
        ok, reasons, _ = \
            miniagent.engine_pack_install_plan(entries)
        self.assertFalse(ok)
        self.assertTrue(any("undeclared" in r
                            for r in reasons))

    def test_traversal_and_duplicate_refused(self):
        entries = self.good() + [("../libllama.so", 10)]
        ok, reasons, _ = \
            miniagent.engine_pack_install_plan(entries)
        self.assertFalse(ok)
        entries = self.good() + [("libllama.so", 10)]
        ok, reasons, _ = \
            miniagent.engine_pack_install_plan(entries)
        self.assertFalse(ok)
        self.assertTrue(any("duplicate" in r
                            for r in reasons))

    def test_missing_and_oversize_refused(self):
        ok, reasons, _ = \
            miniagent.engine_pack_install_plan(
                self.good()[:-1])
        self.assertFalse(ok)
        big = [(f, 10 ** 9)
               for f in miniagent.ENGINE_PACK_FILES]
        ok, reasons, _ = \
            miniagent.engine_pack_install_plan(
                big, miniagent.ENGINE_PACKS[0])
        self.assertFalse(ok)

    def test_delete_plan_names_unknown(self):
        plan = miniagent.engine_pack_delete_plan(
            "arm64-v8a",
            ["libllama.so", "mystery.bin"])
        self.assertEqual(plan["delete"], ["libllama.so"])
        self.assertEqual(plan["leave_and_name"],
                         ["mystery.bin"])
        self.assertIn("not touched", plan["line"])


class WorktreePackTest(unittest.TestCase):
    def test_pack_discovered_and_selected(self):
        packs, refused = skills.discover(["skills"])
        names = [p["name"] for p in packs]
        self.assertIn("worktree-discipline", names)
        self.assertEqual(refused, [])
        self.assertEqual(len(packs), 24)
        picked = skills.select_skills(
            "two agents keep colliding in git, "
            "set up a worktree per branch job",
            ["skills"])
        self.assertTrue(picked)
        self.assertEqual(picked[0]["name"],
                         "worktree-discipline")


if __name__ == "__main__":
    unittest.main()
