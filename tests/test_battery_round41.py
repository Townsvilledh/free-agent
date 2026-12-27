"""Round-41 classes + v1.0.56: engine per-ABI
download pack + JNI probe glue, research-b latency
economy early two-source close, browser-a carried
field-complete finish. Dummy secrets only; manifest
guard keep-list (no .so/models in APK)."""
import os
import time
import unittest

from free_agent import loop, miniagent, selffacts

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


class EnginePackTest(unittest.TestCase):
    def test_arm64_first_and_abi_match(self):
        pack = miniagent.engine_pack_for(
            ["armeabi-v7a", "arm64-v8a"])
        self.assertEqual(pack["abi"], "arm64-v8a")
        pack = miniagent.engine_pack_for(["armeabi-v7a"])
        self.assertEqual(pack["abi"], "armeabi-v7a")
        self.assertIsNone(
            miniagent.engine_pack_for(["x86_64"]))

    def test_measured_sizes(self):
        sizes = {p["abi"]: p["bytes"]
                 for p in miniagent.ENGINE_PACKS}
        self.assertEqual(sizes["arm64-v8a"], 3283849)
        self.assertEqual(sizes["armeabi-v7a"], 2963849)

    def test_gates(self):
        # No matching ABI.
        ok, line = miniagent.engine_pack_gate(
            ["x86_64"], 10**10, False, True)
        self.assertFalse(ok)
        self.assertIn("No engine pack matches", line)
        # Unpinned checksum refuses even with consent.
        pack = miniagent.ENGINE_PACKS[0]
        saved = pack["sha256"]
        try:
            pack["sha256"] = ""
            ok, line = miniagent.engine_pack_gate(
                ["arm64-v8a"], 10**10, False, True)
            self.assertFalse(ok)
            self.assertIn("not pinned", line)
            pack["sha256"] = "a" * 64
            # No download consent.
            ok, line = miniagent.engine_pack_gate(
                ["arm64-v8a"], 10**10, False, False)
            self.assertFalse(ok)
            self.assertIn("explicit consent", line)
            # Space.
            ok, line = miniagent.engine_pack_gate(
                ["arm64-v8a"], 1024, False, True)
            self.assertFalse(ok)
            self.assertIn("free", line)
            # Metered without metered consent.
            ok, line = miniagent.engine_pack_gate(
                ["arm64-v8a"], 10**10, True, True)
            self.assertFalse(ok)
            self.assertIn("metered", line)
            # All gates pass.
            ok, line = miniagent.engine_pack_gate(
                ["arm64-v8a"], 10**10, True, True,
                metered_consent=True)
            self.assertTrue(ok)
            self.assertIn("SHA-256 is verified", line)
            # Verify exact checksum only.
            self.assertTrue(miniagent.engine_pack_verify(
                pack, "A" * 64))
            self.assertFalse(miniagent.engine_pack_verify(
                pack, "b" * 64))
        finally:
            pack["sha256"] = saved

    def test_wording_and_no_so_in_apk(self):
        self.assertFalse(miniagent.ENGINE_SHIPPED)
        line = miniagent.status_line(4, 2 * 1024**3)
        self.assertIn("download pack", line)
        self.assertIn("9701564", line)
        self.assertIn("phone-unproven", line)
        self.assertIn("no local model", line)
        self.assertIn("download pack",
                      selffacts.facts_block())
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/EnginePack.kt")
        self.assertIn("liblille_engine_probe.so", kt)
        self.assertIn("nativeVersion", kt)
        self.assertIn("nativeSelfTest", kt)
        self.assertIn("checksum", kt)
        cpp = read("android/app/src/main/cpp/"
                   "engine_probe.cpp")
        self.assertIn(miniagent.LLAMA_COMMIT, cpp)
        self.assertIn(miniagent.WHISPER_COMMIT, cpp)
        wf = read(".forgejo/workflows/native-lane.yml")
        self.assertIn("engine_probe.cpp", wf)
        self.assertIn("sha256sum", wf)
        for base, _dirs, files in os.walk(
                os.path.join(ROOT, "android")):
            for f in files:
                self.assertFalse(f.endswith(".so"), f)


def _tool_obs(name, content, cid):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid, "function":
                             {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


def _figure_state():
    msgs = []
    msgs += _tool_obs(
        "browser_open",
        "BROWSER_OK opened https://coinmarketcap.com/"
        "currencies/bitcoin/ TEXT: Bitcoin $97,100.00",
        "c1")
    msgs += _tool_obs(
        "web_search",
        "Top results: $97,000.00 Bitcoin Price - "
        "https://www.binance.com/en/price/bitcoin",
        "c2")
    steps = [{"n": i + 1, "kind": "tool",
              "tool": t, "result_full": ""}
             for i, t in enumerate(
                 ("browser_open", "web_search"))]
    return steps, msgs


class ResearchLatencyTest(unittest.TestCase):
    TASK = ("What is the price of Bitcoin in USD "
            "right now? Check more than one source "
            "and tell me both numbers.")

    def test_early_two_source_close_under_latency(self):
        steps, msgs = _figure_state()
        state = {"task_text": self.TASK,
                 "steps": steps, "messages": msgs,
                 "started_at": time.time() - 200}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("coinmarketcap.com", cand[0])
        self.assertIn("binance.com", cand[0])

    def test_early_wall_still_steers_first(self):
        steps, msgs = _figure_state()
        state = {"task_text": self.TASK,
                 "steps": steps, "messages": msgs,
                 "started_at": time.time() - 10}
        self.assertIsNone(
            loop._research_honest_candidate(
                state, earned_only=True))


class BrowserCarriedTest(unittest.TestCase):
    TASK = ("Open the Wikipedia article for Lagos "
            "and tell me the population figure it "
            "gives, and which census/estimate year "
            "it belongs to.")

    def _state(self, page):
        steps = [
            {"n": 1, "kind": "tool",
             "tool": "browser_open",
             "args_summary":
             "https://en.wikipedia.org/wiki/Lagos",
             "result_full": page},
            {"n": 2, "kind": "tool",
             "tool": "browser_read",
             "result_full": page},
            {"n": 3, "kind": "tool",
             "tool": "browser_read",
             "result_full": page},
        ]
        return {"task_text": self.TASK, "steps": steps,
                "messages": [],
                "started_at": time.time() - 130}

    def test_field_complete_carried_close(self):
        page = (
            "FETCH_OK fetched "
            "https://en.wikipedia.org/wiki/Lagos\n"
            "URL: https://en.wikipedia.org/wiki/Lagos\n"
            "Population 15,946,000 (2023 estimate) "
            "for Lagos city")
        cand = loop._held_evidence_candidate(
            self._state(page), earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("15,946,000", cand[0])
        self.assertIn("2023", cand[0])

    def test_missing_year_earns_nothing(self):
        page = (
            "FETCH_OK fetched "
            "https://en.wikipedia.org/wiki/Lagos\n"
            "URL: https://en.wikipedia.org/wiki/Lagos\n"
            "Population 15,946,000 for Lagos city")
        self.assertIsNone(
            loop._held_evidence_candidate(
                self._state(page), earned_only=True))


class VersionTest(unittest.TestCase):
    def test_v156(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 102", gradle)
        self.assertIn('versionName "1.0.79"', gradle)


if __name__ == "__main__":
    unittest.main()
