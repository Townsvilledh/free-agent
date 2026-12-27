"""1.0.89: code-a stale execution gate, probe-timeout
wall pivot, connector health demotion, mini-agent
proof board detail. Held-out fixtures."""
import time
import unittest
from types import SimpleNamespace

from free_agent import connectors, loop, miniagent


def step(n, tool, args=""):
    return SimpleNamespace(
        n=n, kind="tool", tool=tool, args_summary=args,
        result_summary="", result_full="")


class StaleExecution(unittest.TestCase):
    def state(self, changed, steps):
        return {"produced": ["median.py"],
                "changed_step": {"median.py": changed},
                "steps": steps}

    def test_failed_run_before_rewrite_bounces(self):
        st = self.state(13, [step(
            11, "run_python", "refs=['median.py']")])
        out = loop._stale_execution_finish_defect(
            st, "exit 1\nstderr: median.py: numbers.txt "
                "contains no numbers")
        self.assertIn("stale evidence", out)

    def test_verified_claim_before_rewrite_bounces(self):
        st = self.state(9, [step(
            5, "run_python", "refs=['median.py']")])
        out = loop._stale_execution_finish_defect(
            st, "Created median.py, self-test passed.")
        self.assertIn("re-run", out)

    def test_fresh_run_after_change_passes(self):
        st = self.state(9, [step(
            10, "run_python", "refs=['median.py']")])
        self.assertIsNone(
            loop._stale_execution_finish_defect(
                st, "self-test passed, exit 0"))

    def test_no_execution_claim_passes(self):
        st = self.state(9, [])
        self.assertIsNone(
            loop._stale_execution_finish_defect(
                st, "Created median.py with a median "
                    "function and --test flag."))

    def test_other_file_run_does_not_count(self):
        st = self.state(9, [step(
            10, "run_python", "refs=['other.py']")])
        self.assertIsNotNone(
            loop._stale_execution_finish_defect(
                st, "verified by execution"))


class WallPivot(unittest.TestCase):
    def test_spent_budget_names_unproduced_report(self):
        out = loop._wall_pivot_suffix({
            "browser_open_spent": 300,
            "task_text": "Audit topics and write "
                         "audit-report.md, then finish.",
            "produced": []})
        self.assertIn("audit-report.md", out)
        self.assertIn("do NOT open or search again", out)
        self.assertIn("unverified", out)

    def test_unspent_budget_silent(self):
        self.assertEqual(loop._wall_pivot_suffix({
            "browser_open_spent": 100,
            "task_text": "write audit-report.md",
            "produced": []}), "")

    def test_produced_report_finish_now(self):
        out = loop._wall_pivot_suffix({
            "browser_open_spent": 300,
            "task_text": "write audit-report.md",
            "produced": ["audit-report.md"]})
        self.assertIn("Finish NOW", out)


MANIFEST = {
    "id": "demo", "name": "Demo", "version": "1.0",
    "publisher": "own", "source": "own",
    "description": "demo connector",
    "tools": [{"name": "read_it", "risk": "read",
               "description": "read"}],
    "permissions": {"network_hosts": ["api.example.com"],
                    "android": []},
    "auth": {"type": "none", "credentials": []},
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


class ConnectorHealth(unittest.TestCase):
    def runtime(self):
        rt = connectors.ConnectorRuntime(
            dict(MANIFEST), Vault())
        rt.install(True)
        rt.enable()
        return rt

    def test_stale_probe_demotes_ready(self):
        rt = self.runtime()
        rt.last_probe = {
            "probed": True,
            "probed_at": time.time() - 25 * 3600,
            "verdict": "CONNECTED"}
        self.assertEqual(rt.health()["verdict"],
                         "STALE_PROBE")

    def test_quarantine_demotes_ready(self):
        rt = self.runtime()
        rt.quarantined = True
        self.assertEqual(rt.health()["verdict"],
                         "QUARANTINED_RECONSENT")

    def test_fresh_probe_stays_ready(self):
        rt = self.runtime()
        rt.last_probe = {
            "probed": True, "probed_at": time.time(),
            "verdict": "CONNECTED"}
        self.assertEqual(rt.health()["verdict"],
                         "READY_READ")


class MiniProofBoard(unittest.TestCase):
    def test_stale_named_with_next_step(self):
        now = time.time()
        obs = {s[0]: True for s in miniagent.PROOF_STEPS}
        at = {s[0]: now for s in miniagent.PROOF_STEPS}
        first = miniagent.PROOF_STEPS[0][0]
        at[first] = now - 31 * 24 * 3600
        board = miniagent.proof_checklist(
            obs, now=now, observed_at=at)
        self.assertFalse(board["proven"])
        self.assertEqual(board["stale"], 1)
        self.assertIn("stale", board["claim"])
        self.assertIn(first, board["next_step"])


if __name__ == "__main__":
    unittest.main()
