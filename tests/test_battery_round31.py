"""Round-31 fix classes (v1.0.46): contradiction pair
lead-in, bounce recovery by offence signature,
waiting-route in-run recovery, repair-step economy,
criteria-met held close, and the lightweight size
guards (minified release, no bundled models)."""
import os
import unittest

from free_agent import loop as loop_mod
from free_agent.loop import (
    TaskLoop, WaitingRouteError, _assertion_segments,
    number_contradiction)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def state_with(task, produced_texts):
    return {
        "task_text": task,
        "messages": [
            {"role": "assistant", "content": t}
            for t in produced_texts],
        "steps": [],
    }


class PairLeadIn(unittest.TestCase):
    TASK = ("A pot of $100 is split into 14 equal "
            "shares; half of each share is guaranteed "
            "and half is claimable. How much is "
            "guaranteed per share, to the cent?")
    WORKING = ("The calculation:\n"
               "- Total pot: $100\n"
               "- 14 equal shares \u2192 $100 \u00f7 14 = "
               "$7.142857\u2026 per share\n"
               "- Half guaranteed \u2192 $7.142857\u2026 "
               "\u00f7 2 = $3.5714285\u2026 per share\n"
               "- Rounded to the cent: **$3.57**")

    def test_numbers_b_shape_no_contradiction(self):
        st = state_with(self.TASK, [self.WORKING])
        self.assertIsNone(
            number_contradiction(self.WORKING, st))

    def test_standalone_mapping_still_asserts(self):
        segs = _assertion_segments("0 gives 99", [])
        self.assertTrue(any(
            a == "0" and r == "99"
            for a, r, _n, _t in segs))

    def test_mapping_bounces_against_equation(self):
        st = state_with("Convert 0 degrees.",
                        ["0 = 32 in Fahrenheit."])
        bad = number_contradiction(
            "0 gives 99 in Fahrenheit.", st)
        self.assertIsNotNone(bad)


class BounceRecovery(unittest.TestCase):
    def _loop(self):
        return TaskLoop(
            model_call=lambda m, t: {"content": "x",
                                     "tool_calls": []},
            workspace_root="/tmp")

    def test_same_offence_parks_new_offence_bounces(self):
        # Drive _check_finish's contradiction ledger via
        # two summaries contradicting different anchors.
        lp = self._loop()
        st = state_with(
            "Convert amounts.",
            ["0 = 32 and 100 = 212."])
        st.update({
            "task_dir": "/tmp", "task_id": "t",
            "steps": [], "plan": [],
            "consistency_bounces": 0})
        # First offence bounces.
        r1 = lp._check_finish(st, {"summary": "0 gives 99."})
        self.assertIsNotNone(r1[0])
        # Same offence again earns one more bounded
        # repair bounce (1.0.88 planning-a: verbatim
        # repeat parked after a single bounce); the
        # third identical offence parks — a contradicted
        # finish still never lands.
        r2 = lp._check_finish(st, {"summary": "0 gives 99."})
        self.assertIsNotNone(r2[0])
        self.assertIsNone(r2[2])
        r2b = lp._check_finish(st, {"summary": "0 gives 99."})
        self.assertIsNotNone(r2b[2])
        # A different offence earns its own bounce.
        st2 = dict(st)
        st2["consistency_bounces"] = 1
        st2["consistency_bounce_sigs"] = list(
            st.get("consistency_bounce_sigs") or [])
        r3 = lp._check_finish(st2, {"summary": "100 gives 999."})
        self.assertIsNotNone(r3[0])
        self.assertIsNone(r3[2])


class WaitingRouteRecovery(unittest.TestCase):
    def test_waits_in_run_then_succeeds(self):
        calls = {"n": 0}
        now = [1000.0]
        slept = []

        def model(messages, tools):
            calls["n"] += 1
            if calls["n"] == 1:
                raise WaitingRouteError(now[0] + 60)
            return {"content": "ok", "tool_calls": []}

        lp = TaskLoop(model_call=model,
                      workspace_root="/tmp",
                      clock=lambda: now[0])
        lp._sleep = lambda s: slept.append(s)
        out = lp._call_model(
            [{"role": "user", "content": "hi"}])
        self.assertEqual("ok", out["content"])
        self.assertEqual([61.0], slept)

    def test_long_cooldown_parks_as_before(self):
        def model(messages, tools):
            raise WaitingRouteError(1000.0 + 3600)

        lp = TaskLoop(model_call=model,
                      workspace_root="/tmp",
                      clock=lambda: 1000.0)
        lp._sleep = lambda s: self.fail("must not sleep")
        with self.assertRaises(WaitingRouteError):
            lp._call_model(
                [{"role": "user", "content": "hi"}])


class RepairStepEconomy(unittest.TestCase):
    def test_repair_iterations_do_not_consume_budget(self):
        # Model: plan_note, finish-rejected shape is
        # hard to script; use text nudges + plan_note
        # then a real finish within a 2-step budget.
        replies = [
            {"content": "thinking aloud",
             "tool_calls": []},
            {"content": "still thinking",
             "tool_calls": []},
            {"content": None, "tool_calls": [{
                "id": "2", "name": "finish",
                "args": {"summary": "The answer is 42.",
                         "outputs": []}}]},
        ]
        it = iter(replies)
        lp = TaskLoop(
            model_call=lambda m, t: next(it),
            workspace_root="/tmp", max_steps=1)
        result = lp.run("What is the answer?",
                        task_id="economy-test")
        self.assertEqual("done", result.status)


class LightweightGuards(unittest.TestCase):
    def _read(self, rel):
        with open(os.path.join(ROOT, rel)) as f:
            return f.read()

    def test_release_minified_and_shrunk(self):
        gradle = self._read("android/app/build.gradle")
        self.assertIn("minifyEnabled true", gradle)
        self.assertIn("shrinkResources true", gradle)
        self.assertIn("verifyNoBundledModels", gradle)
        self.assertIn('versionName "1.0.93"', gradle)
        self.assertIn("versionCode 116", gradle)

    def test_no_bundled_model_weights(self):
        model_exts = {".gguf", ".ggml", ".onnx",
                      ".tflite", ".safetensors", ".pt",
                      ".pth", ".mlmodel", ".pb"}
        for base in ("android/app/src/main/assets",
                     "android/app/src/main/res/raw"):
            path = os.path.join(ROOT, base)
            if not os.path.isdir(path):
                continue
            for dirpath, _dirs, files in os.walk(path):
                for name in files:
                    ext = os.path.splitext(name)[1].lower()
                    self.assertNotIn(ext, model_exts, name)
                    size = os.path.getsize(
                        os.path.join(dirpath, name))
                    self.assertLessEqual(size, 512 * 1024,
                                         name)

    def test_mascot_ships_once(self):
        self.assertFalse(os.path.exists(os.path.join(
            ROOT,
            "android/app/src/main/assets/"
            "lille-mascot-jacket.webp")))
        for rel in (
                "android/app/src/main/res/drawable/"
                "lille_mascot.webp",
                "android/app/src/main/res/drawable/"
                "mascot_pose_cap.webp",
                "android/app/src/main/res/drawable/"
                "mascot_pose_working.webp"):
            size = os.path.getsize(os.path.join(ROOT, rel))
            self.assertLess(size, 100 * 1024, rel)

    def test_inter_subset_bounded(self):
        total = 0
        for name in ("inter_regular.ttf",
                     "inter_semibold.ttf"):
            total += os.path.getsize(os.path.join(
                ROOT, "android/app/src/main/res/font",
                name))
        self.assertLess(total, 256 * 1024)


if __name__ == "__main__":
    unittest.main()
