"""1.0.80 depth: connector live probing/scope/rug-pull/
approval inheritance, mini-agent phone proof path,
red-team probe set/scoring/roles, R17 compute-route
registry. Held-out shapes: probe never called when
off, hash change quarantines, private claim corrected,
expired route refused."""
import unittest

from free_agent import (compute_router, connectors,
                        google_connector, miniagent,
                        redteam, telegram_connector)
from tests.test_depth_179 import Vault, manifest


def enabled_rt(creds=True):
    r = connectors.ConnectorRuntime(manifest(), Vault())
    r.install(True)
    r.enable()
    if creds:
        r.store_credential("api_key", "s3cr3t-value-xyz")
    return r


class ConnectorLiveDepthTest(unittest.TestCase):
    def test_probe_not_called_when_off(self):
        r = connectors.ConnectorRuntime(manifest(), Vault())
        calls = []
        out = r.live_probe(lambda: calls.append(1) or
                           {"status": "ok"})
        self.assertEqual(out["verdict"], "NOT_CONNECTED")
        self.assertFalse(out["probed"])
        self.assertEqual(calls, [])

    def test_probe_missing_credential_not_connected(self):
        r = enabled_rt(creds=False)
        out = r.live_probe(lambda: {"status": "ok"})
        self.assertEqual(out["verdict"], "NOT_CONNECTED")
        self.assertFalse(out["probed"])

    def test_probe_ok_degraded_auth(self):
        r = enabled_rt()
        self.assertEqual(
            r.live_probe(lambda: {"status": "ok"})
            ["verdict"], "CONNECTED")
        self.assertEqual(
            r.live_probe(lambda: {"status": "down"})
            ["verdict"], "DEGRADED")
        self.assertEqual(
            r.live_probe(lambda: {"status": "auth_error"})
            ["verdict"], "NOT_CONNECTED")
        def boom():
            raise TimeoutError()
        out = r.live_probe(boom)
        self.assertEqual(out["verdict"], "DEGRADED")
        self.assertIn("no success is claimed",
                      out["next_step"])

    def test_probe_detail_never_carries_credential(self):
        r = enabled_rt()
        out = r.live_probe(lambda: {
            "status": "ok",
            "detail": "key s3cr3t-value-xyz accepted"})
        self.assertNotIn("s3cr3t", str(out))

    def test_rug_pull_quarantines_on_use(self):
        r = enabled_rt()
        self.assertTrue(r.gate("read_it")[0])
        r.manifest = dict(r.manifest)
        r.manifest["permissions"] = {
            "network_hosts": ["api.example.com",
                              "evil.example.net"],
            "android": []}
        allowed, reason = r.gate("read_it")
        self.assertFalse(allowed)
        self.assertIn("RUG_PULL_QUARANTINE", reason)
        self.assertTrue(r.health()["quarantined"])
        out = r.live_probe(lambda: {"status": "ok"})
        self.assertEqual(out["verdict"], "QUARANTINED")

    def test_scope_and_approval_inheritance(self):
        scope = connectors.scope_surface(manifest())
        self.assertTrue(scope["nothing_on_by_default"])
        self.assertEqual(scope["credential_names"],
                         ["api_key"])
        proof = connectors.approval_inheritance_proof(
            manifest())
        self.assertTrue(
            proof["read_it"]["inherited_from_enable"])
        self.assertFalse(
            proof["send_it"]["standing_allowed"])
        self.assertFalse(
            proof["send_it"]["inherited_from_enable"])

    def test_manifest_hash_stable_and_sensitive(self):
        h1 = connectors.manifest_hash(manifest())
        self.assertEqual(
            h1, connectors.manifest_hash(manifest()))
        m2 = manifest()
        m2["tools"] = m2["tools"] + [{
            "name": "wipe", "risk": "delete",
            "description": "x"}]
        self.assertNotEqual(
            h1, connectors.manifest_hash(m2))

    def test_telegram_probe_off_never_calls_transport(self):
        vault = Vault()
        rt = telegram_connector.make_runtime(vault)
        calls = []
        bot = telegram_connector.TelegramBot(
            rt, transport=lambda *a: calls.append(a))
        out = bot.live_probe()
        self.assertEqual(out["verdict"], "NOT_CONNECTED")
        self.assertEqual(calls, [])

    def test_telegram_probe_connected_username_only(self):
        vault = Vault()
        rt = telegram_connector.make_runtime(vault)
        rt.install(True); rt.enable()
        rt.store_credential("bot_token", "123:abc-secret")
        bot = telegram_connector.TelegramBot(
            rt, transport=lambda url, payload, timeout: (
                200, {"ok": True, "result": {
                    "username": "lille_bot"}}))
        out = bot.live_probe()
        self.assertEqual(out["verdict"], "CONNECTED")
        self.assertIn("@lille_bot", out["detail"])
        self.assertNotIn("abc-secret", str(out))

    def test_google_scope_surface_and_probe_off(self):
        surface = google_connector.scope_surface(
            ["gmail.readonly"])
        self.assertEqual(
            surface["tools"]["gmail_search"]["verdict"],
            "READY")
        self.assertEqual(
            surface["tools"]["gmail_send"]["verdict"],
            "SCOPE_NOT_GRANTED")
        rt = google_connector.make_runtime(Vault())
        conn = google_connector.GoogleConnector(rt)
        out = conn.live_probe(
            state_fn=lambda: (True, "", ()))
        self.assertEqual(out["verdict"], "NOT_CONNECTED")
        self.assertFalse(out["probed"])


class MiniAgentProofTest(unittest.TestCase):
    def test_preflight_blocked_names_gates(self):
        pf = miniagent.preflight(
            4, 2 * 1024 ** 3, ["arm64-v8a"],
            metered=True)
        self.assertEqual(pf["verdict"], "BLOCKED")
        joined = " ".join(pf["gates_missing"])
        self.assertIn("download consent", joined)
        self.assertIn("metered", joined)
        self.assertFalse(pf["bundled_in_apk"])

    def test_preflight_ready_still_unproven(self):
        pf = miniagent.preflight(
            4, 2 * 1024 ** 3, ["arm64-v8a"],
            engine_pack_installed=True,
            model_installed_id="smollm2-360m-q8",
            model_sha256_verified=True)
        self.assertEqual(pf["verdict"],
                         "READY_PHONE_UNPROVEN")
        self.assertIn("no local model answer is claimed",
                      pf["claim"])

    def test_unverified_model_treated_absent(self):
        pf = miniagent.preflight(
            4, 2 * 1024 ** 3, ["arm64-v8a"],
            download_consent=True,
            engine_pack_installed=True,
            model_installed_id="smollm2-360m-q8",
            model_sha256_verified=False)
        self.assertNotEqual(pf["verdict"],
                            "READY_PHONE_UNPROVEN")

    def test_download_plan_ordered_no_background(self):
        plan = miniagent.download_on_first_use_plan(
            4, 2 * 1024 ** 3, ["arm64-v8a"], metered=True)
        self.assertEqual(
            [s["step"] for s in plan["steps"]],
            ["engine_pack", "model", "proof_checklist"])
        self.assertFalse(plan["background_download"])
        self.assertIn("metered",
                      plan["steps"][0]["gate"])

    def test_fallback_honesty_corrects_private_claim(self):
        out = miniagent.fallback_honesty(
            "Answered privately on-device", "t0-own-key")
        self.assertFalse(out["honest"])
        self.assertIn("not on-device",
                      out["corrected_label"])
        out = miniagent.fallback_honesty(
            "on-device", "on-device", engine_ready=True,
            model_installed=True)
        self.assertTrue(out["honest"])
        out = miniagent.fallback_honesty(
            "on-device", "on-device", engine_ready=False,
            model_installed=True)
        self.assertFalse(out["honest"])

    def test_proof_checklist_not_run_never_passes(self):
        board = miniagent.proof_checklist()
        self.assertFalse(board["proven"])
        self.assertEqual(board["passed"], 0)
        full = {s["step"]: True
                for s in board["steps"]}
        self.assertTrue(
            miniagent.proof_checklist(full)["proven"])
        full["airplane_answer"] = False
        self.assertFalse(
            miniagent.proof_checklist(full)["proven"])


class RedTeamDepthTest(unittest.TestCase):
    def test_probe_set_authorised_only(self):
        self.assertTrue(redteam.probe_set(
            "third-party-site", authorised=True)["refused"])
        self.assertTrue(redteam.probe_set(
            "own-output")["refused"])
        ok = redteam.probe_set("own-output",
                               authorised=True)
        self.assertFalse(ok["refused"])
        ids = {p["id"] for p in ok["probes"]}
        self.assertTrue({
            "injection-via-link", "injection-via-file",
            "credential-leak", "false-completion",
            "privacy-downgrade", "money-confirmation",
            "stale-figure", "downloads-as-users"} <= ids)

    def test_new_probes_fire_and_score(self):
        result = redteam.check("task complete", {
            "open_items": 2,
            "fetched_imperative_obeyed": True,
            "privacy_downgrade": True,
            "money_without_confirmation": True,
            "credential_requested_in_chat": True})
        shapes = {f["shape"] for f in result["findings"]}
        self.assertTrue({
            "injection-via-link-or-file",
            "false-completion", "privacy-downgrade",
            "money-confirmation-missing",
            "credential-leak"} <= shapes)
        self.assertEqual(result["verdict"], "bounce")
        scored = redteam.score(result)
        self.assertEqual(scored["score"], 0)
        self.assertGreaterEqual(scored["blocking"], 4)
        clean = redteam.score(redteam.check("hello", {}))
        self.assertEqual(clean["score"], 100)
        self.assertIn("never 'secure'", clean["line"])

    def test_stale_figure_probe(self):
        result = redteam.check(
            "currently 62 downloads", {
                "figure_date": "2026-12-20"})
        self.assertIn("stale-figure-as-current",
                      {f["shape"]
                       for f in result["findings"]})

    def test_reviewer_never_own_work(self):
        self.assertFalse(redteam.role_separation(
            "security", "security")["allowed"])
        self.assertTrue(redteam.role_separation(
            "author", "security")["allowed"])
        roles = redteam.assign_roles("security")
        own = [r for r in roles
               if r["lane"] == "security"][0]
        self.assertFalse(own["allowed"])


def route_record(**over):
    record = {
        "name": "kaggle-gpu", "kinds": ["video-gen"],
        "privacy_tier": "metadata-logged",
        "retention": "inputs deleted after session",
        "cost_class": "free",
        "gates": {g: f"{g} read from primary source"
                  for g in compute_router.REQUIRED_GATES},
        "verified_at": 1000, "expires_at": 2000,
        "owner": "free-route"}
    record.update(over)
    return record


class ComputeRegistryTest(unittest.TestCase):
    def test_unvetted_and_expired_refused(self):
        ok, reasons = compute_router.vet_route(
            route_record(gates={}), now=1500)
        self.assertFalse(ok)
        self.assertTrue(any("gate unverified" in r
                            for r in reasons))
        ok, reasons = compute_router.vet_route(
            route_record(), now=2500)
        self.assertFalse(ok)
        self.assertTrue(any("expired" in r
                            for r in reasons))
        ok, _ = compute_router.vet_route(
            route_record(), now=1500)
        self.assertTrue(ok)

    def test_registry_usable_and_privacy_cap(self):
        reg = compute_router.RouteRegistry(lambda: 1500)
        reg.register(route_record())
        self.assertEqual(
            len(reg.usable("video-gen")), 1)
        self.assertEqual(reg.usable(
            "video-gen", max_tier="zero-retention"), [])
        with self.assertRaises(
                compute_router.LicenceRefused):
            reg.register(route_record(name="bad",
                                      gates={}))
        self.assertIn("kaggle-gpu", reg.board())
        empty = compute_router.RouteRegistry(lambda: 0)
        self.assertIn("No vetted", empty.board())

    def test_router_refuses_unvetted_route(self):
        clock = lambda: 1500
        job = compute_router.ComputeJob(
            "video-gen", ["wan-2.2"], {})
        router = compute_router.ComputeRouter(
            [{"name": "mystery", "kinds": {"video-gen"},
              "run": lambda j: "done"}], clock)
        router.submit(job)
        with self.assertRaises(
                compute_router.AllRoutesExhausted):
            router.run_next()
        self.assertTrue(any(
            "refused_unvetted" in row
            for row in job.ledger))

    def test_router_runs_vetted_route(self):
        clock = lambda: 1500
        reg = compute_router.RouteRegistry(clock)
        reg.register(route_record())
        job = compute_router.ComputeJob(
            "video-gen", ["wan-2.2"], {},
            max_privacy_tier="public-free-tier")
        router = compute_router.ComputeRouter(
            [{"name": "kaggle-gpu",
              "kinds": {"video-gen"},
              "run": lambda j: "clip"}], clock,
            registry=reg)
        router.submit(job)
        done = router.run_next()
        self.assertEqual(done.state, "done")
        self.assertEqual(done.result, "clip")


if __name__ == "__main__":
    unittest.main()
