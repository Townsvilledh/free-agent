"""Slice C (1.0.89 worktree): probe/proof evidence
governs present-tense verdicts. Held-out fixtures:
fresh auth-rejection/degraded must demote READY
and route; CONNECTED must not survive disable,
credential rotation or manifest update; future/NaN
evidence is stale, never fresh; NOT_CONNECTED names
the exact setup step (re-enable != install)."""
import math
import time
import unittest

from free_agent import connectors, miniagent
from tests.test_depth_179 import Vault, manifest


def enabled(creds=True):
    r = connectors.ConnectorRuntime(manifest(), Vault())
    r.install(True)
    r.enable()
    if creds:
        r.store_credential("api_key", "dummy-value")
    return r


class FreshProbeGoverns(unittest.TestCase):
    def test_auth_rejected_health_and_route(self):
        r = enabled()
        self.assertEqual(
            r.live_probe(lambda: {"status": "auth_error"})
            ["verdict"], "NOT_CONNECTED")
        h = r.health()
        self.assertEqual(h["verdict"], "NOT_CONNECTED")
        self.assertIn("reconnect", h["next_step"])
        self.assertIn("secure box", h["next_step"])
        kind, msg = connectors.route_decision("demo", [r])
        self.assertEqual(kind, "setup")
        self.assertIn("reconnect", msg)
        self.assertIn("Not scraping", msg)
        self.assertIn("NOT_CONNECTED 1",
                      connectors.depth_report([r]))

    def test_auth_rejected_can_reprobe_and_recover(self):
        r = enabled()
        r.live_probe(lambda: {"status": "auth_error"})
        # Re-probe must not be short-circuited by the
        # NOT_CONNECTED health verdict it can clear.
        out = r.live_probe(lambda: {"status": "ok"})
        self.assertEqual(out["verdict"], "CONNECTED")
        self.assertTrue(out["probed"])
        self.assertEqual(r.health()["verdict"],
                         "READY_READ")

    def test_degraded_health_and_route_name_retry(self):
        r = enabled()
        r.live_probe(lambda: {"status": "down"})
        h = r.health()
        self.assertEqual(h["verdict"], "DEGRADED")
        self.assertIn("no success is claimed",
                      h["next_step"])
        kind, msg = connectors.route_decision("demo", [r])
        self.assertEqual(kind, "connector")
        self.assertIn("re-probe", msg)

    def test_missing_credential_health_and_route(self):
        r = enabled(creds=False)
        h = r.health()
        self.assertEqual(h["verdict"],
                         "CREDENTIAL_MISSING")
        self.assertIn("api_key", h["next_step"])
        self.assertIn("never in chat", h["next_step"])
        kind, msg = connectors.route_decision("demo", [r])
        self.assertEqual(kind, "setup")
        self.assertIn("CREDENTIAL_MISSING", msg)


class ConnectedDoesNotSurviveLifecycle(unittest.TestCase):
    def test_disable_then_reenable_needs_reprobe(self):
        r = enabled()
        r.live_probe(lambda: {"status": "ok"})
        r.disable()
        h = r.health()
        self.assertEqual(h["verdict"], "NOT_CONNECTED")
        self.assertIn("re-enable", h["next_step"])
        self.assertNotIn("install and enable",
                         h["next_step"])
        self.assertEqual(h["probe_freshness"],
                         "NEVER_PROBED")
        r.enable()
        self.assertEqual(r.health()["probe_freshness"],
                         "NEVER_PROBED")

    def test_credential_rotation_voids_probe(self):
        r = enabled()
        r.live_probe(lambda: {"status": "ok"})
        r.store_credential("api_key", "rotated-dummy")
        self.assertEqual(r.health()["probe_freshness"],
                         "NEVER_PROBED")
        self.assertIsNone(r.last_probe)

    def test_manifest_update_voids_probe(self):
        r = enabled()
        r.live_probe(lambda: {"status": "ok"})
        r.update(manifest(), reconsented=True)
        self.assertIsNone(r.last_probe)
        self.assertEqual(r.health()["probe_freshness"],
                         "NEVER_PROBED")

    def test_disabled_missing_credential_names_both(self):
        r = enabled(creds=False)
        r.disable()
        step = r.health()["next_step"]
        self.assertIn("re-enable", step)
        self.assertIn("api_key", step)
        self.assertIn("secure box", step)

    def test_installed_missing_credential_names_both(self):
        r = connectors.ConnectorRuntime(manifest(), Vault())
        r.install(True)
        h = r.health()
        self.assertEqual(h["verdict"],
                         "INSTALLED_NOT_ENABLED")
        self.assertIn("enable it", h["next_step"])
        self.assertIn("api_key", h["next_step"])


class EvidenceTimestamps(unittest.TestCase):
    def test_future_probe_is_stale_not_fresh(self):
        now = time.time()
        v, age = connectors.probe_freshness(
            {"probed": True, "verdict": "CONNECTED",
             "probed_at": now + 365 * 86400}, now=now)
        self.assertEqual(v, "STALE_PROBE")
        self.assertLess(age, 0)

    def test_small_skew_still_fresh(self):
        now = time.time()
        v, _ = connectors.probe_freshness(
            {"probed": True, "verdict": "CONNECTED",
             "probed_at": now + 60}, now=now)
        self.assertEqual(v, "CONNECTED")

    def test_nan_inf_bool_probe_never_probed(self):
        for at in (math.nan, math.inf, True):
            v, _ = connectors.probe_freshness(
                {"probed": True, "verdict": "CONNECTED",
                 "probed_at": at})
            self.assertEqual(v, "NEVER_PROBED", at)

    def test_future_probe_demotes_health(self):
        r = enabled()
        r.last_probe = {
            "probed": True, "verdict": "CONNECTED",
            "probed_at": time.time() + 365 * 86400}
        self.assertEqual(r.health()["verdict"],
                         "STALE_PROBE")
        kind, msg = connectors.route_decision("demo", [r])
        self.assertEqual(kind, "connector")
        self.assertIn("re-probe", msg)


class ProofExpiryHardening(unittest.TestCase):
    def _all(self):
        return {s: True for s, _, _ in
                miniagent.PROOF_STEPS}

    def test_future_dated_proof_is_stale(self):
        now = time.time()
        at = {s: now + 365 * 86400 for s in self._all()}
        board = miniagent.proof_checklist(
            self._all(), now=now, observed_at=at)
        self.assertFalse(board["proven"])
        self.assertEqual(board["stale"],
                         len(miniagent.PROOF_STEPS))

    def test_nan_proof_timestamp_is_stale(self):
        now = time.time()
        at = {s: math.nan for s in self._all()}
        board = miniagent.proof_checklist(
            self._all(), now=now, observed_at=at)
        self.assertFalse(board["proven"])
        self.assertEqual(board["passed"], 0)

    def test_small_skew_proof_still_proves(self):
        now = time.time()
        at = {s: now + 60 for s in self._all()}
        board = miniagent.proof_checklist(
            self._all(), now=now, observed_at=at)
        self.assertTrue(board["proven"])


if __name__ == "__main__":
    unittest.main()
