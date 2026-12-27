"""1.0.85: produce_track tool wiring, table-append
verification, connector probe staleness, mini-agent
proof expiry. Held-out fixtures."""
import os
import tempfile
import time
import unittest

from free_agent import connectors, loop, miniagent
from free_agent import tasktools


class ProduceTool(unittest.TestCase):
    def test_allowlisted_and_dispatched(self):
        self.assertIn("produce_track", tasktools.ALLOWLIST)
        self.assertIn("produce_track", tasktools.HANDLERS)
        names = [t["function"]["name"]
                 for t in tasktools.TOOL_SCHEMAS]
        self.assertEqual(names.count("produce_track"), 1)

    def test_args_summary_no_plan_body(self):
        out = tasktools.args_summary(
            "produce_track",
            {"out": "x.wav", "plan": {"bpm": 94}})
        self.assertIn("x.wav", out)
        self.assertNotIn("94", out)

    def test_gate_fail_is_named_not_presented(self):
        with tempfile.TemporaryDirectory() as d:
            out = tasktools.HANDLERS["produce_track"](
                d, {"plan": {"bpm": 9999},
                    "out": "t.wav"})
            self.assertTrue(
                out.startswith(("PRODUCE_GATE_FAIL",
                                "error")), out[:120])

    def test_escape_refused(self):
        with tempfile.TemporaryDirectory() as d:
            out = tasktools.HANDLERS["produce_track"](
                d, {"plan": {}, "out": "../evil.wav"})
            self.assertIn("sandbox-relative", out)


class TableAppend(unittest.TestCase):
    GOOD = ["| Name | Chain |", "| --- | --- |",
            "| Ada | Solana |"]

    def test_real_table_verifies(self):
        self.assertTrue(loop.verified_table(self.GOOD))

    def test_header_only_fails(self):
        self.assertFalse(loop.verified_table(self.GOOD[:2]))

    def test_pipe_prose_fails(self):
        self.assertFalse(loop.verified_table(
            ["| not | a table |", "| just | pipes |",
             "| more | pipes |"]))

    def test_ragged_rows_fail(self):
        self.assertFalse(loop.verified_table(
            self.GOOD + ["| only |"]))

    def test_carried_only_verified(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "t.md"), "w") as f:
                f.write("\n".join(self.GOOD))
            state = {"task_dir": d, "produced": ["t.md"]}
            self.assertEqual(loop.carried_table(state),
                             "\n".join(self.GOOD))
            with open(os.path.join(d, "t.md"), "w") as f:
                f.write("| a |\n| b |\n")
            self.assertEqual(loop.carried_table(state), "")


class ProbeStaleness(unittest.TestCase):
    def test_never_probed_named(self):
        self.assertEqual(
            connectors.probe_freshness(None)[0],
            "NEVER_PROBED")
        self.assertEqual(connectors.probe_freshness(
            {"probed": True, "verdict": "CONNECTED"})[0],
            "NEVER_PROBED")

    def test_fresh_connected_stands(self):
        now = time.time()
        v, _ = connectors.probe_freshness(
            {"probed": True, "verdict": "CONNECTED",
             "probed_at": now - 3600}, now=now)
        self.assertEqual(v, "CONNECTED")

    def test_stale_connected_demotes(self):
        now = time.time()
        v, age = connectors.probe_freshness(
            {"probed": True, "verdict": "CONNECTED",
             "probed_at": now - 25 * 3600}, now=now)
        self.assertEqual(v, "STALE_PROBE")
        self.assertGreater(age, 24 * 3600)


class ProofExpiry(unittest.TestCase):
    def _all_pass(self):
        return {s: True for s, _, _ in
                miniagent.PROOF_STEPS}

    def test_fresh_passes_prove(self):
        now = time.time()
        at = {s: now - 60 for s in self._all_pass()}
        r = miniagent.proof_checklist(
            self._all_pass(), now=now, observed_at=at)
        self.assertTrue(r["proven"])

    def test_stale_passes_do_not_prove(self):
        now = time.time()
        at = {s: now - 31 * 24 * 3600
              for s in self._all_pass()}
        r = miniagent.proof_checklist(
            self._all_pass(), now=now, observed_at=at)
        self.assertFalse(r["proven"])
        self.assertTrue(all(
            row["state"] == "stale"
            for row in r["steps"]))

    def test_undated_pass_is_stale(self):
        r = miniagent.proof_checklist(
            self._all_pass(), observed_at={})
        self.assertFalse(r["proven"])


class Mp3Naming(unittest.TestCase):
    def test_wav_named_mp3_corrected(self):
        from free_agent import producer_engine as pe
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "x.mp3")
            with open(fake, "wb") as f:
                f.write(b"RIFF" + b"\0" * 4 + b"WAVE")
            self.assertEqual(pe.verify_format(fake), "wav")
            real = os.path.join(d, "y.mp3")
            with open(real, "wb") as f:
                f.write(b"ID3" + b"\0" * 9)
            self.assertEqual(pe.verify_format(real), "mp3")
            self.assertEqual(
                pe.verify_format(os.path.join(d, "no")),
                "unknown")

    def test_bad_extension_refused(self):
        with tempfile.TemporaryDirectory() as d:
            out = tasktools.HANDLERS["produce_track"](
                d, {"plan": {}, "out": "t.flac"})
            self.assertIn("must end .wav or .mp3", out)


class VersionPin(unittest.TestCase):
    def test_version(self):
        root = os.path.join(os.path.dirname(__file__),
                            "..")
        with open(os.path.join(
                root, "android/app/build.gradle")) as f:
            gradle = f.read()
        self.assertIn('versionName "1.0.86"', gradle)
        self.assertIn("versionCode 109", gradle)


if __name__ == "__main__":
    unittest.main()
