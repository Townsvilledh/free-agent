"""Presentation bar (27 Dec): v1/v2/v3 graded trash by
Ethuram; no proof presented until musical at
Suno/reference standard. Blind calibration must reject
v1-v3, produce() gate-fail carries no presentable file
path and leaves no artefact, ears failure fails closed,
reference dimensions documented. Render/ears are mocked:
these tests generate no track."""
import json
import os
import tempfile
import unittest
from unittest import mock

from free_agent import ears, producer, producer_engine as pe


def _payload(out):
    return json.loads(out.split(" ", 1)[1])


class BlindCalibration(unittest.TestCase):
    def test_rejects_v1_v2_v3_passes_references(self):
        cal = ears.blind_calibration()
        self.assertTrue(cal["pass"], cal["verdicts"])
        by = {v["fixture"]: v for v in cal["verdicts"]}
        for name in ("rejected-v1", "rejected-v2",
                     "rejected-v3"):
            self.assertFalse(by[name]["gate_pass"], name)
            self.assertTrue(by[name]["problems"], name)
        for name in ("reference-townsville-treep",
                     "reference-fire-instrumental"):
            self.assertTrue(by[name]["gate_pass"], name)

    def test_fixtures_carry_no_label_for_the_gate(self):
        for label, _should, report in ears.CALIBRATION_FIXTURES:
            blob = json.dumps(report).lower()
            self.assertNotIn("rejected", blob)
            self.assertNotIn("reference", blob)
            self.assertNotIn(label.lower(), blob)

    def test_unmeasured_dynamics_fail_closed(self):
        report = dict(ears.CALIBRATION_FIXTURES[3][2])
        report["loudness"] = {"integrated_lufs": -14.0}
        gate = ears.producer_gate(report)
        self.assertFalse(gate["pass"])
        self.assertFalse(gate["presentable"])
        self.assertIn("unmeasured",
                      " ".join(gate["problems"]))

    def test_short_loop_and_stub_rejected(self):
        loop = ears._calibration_report(
            6.0, 9.0, ["Am7", "Dm7"], 10, dur=45)
        self.assertFalse(ears.producer_gate(loop)["pass"])
        stub = ears._calibration_report(
            6.0, 9.0, ["Am7", "Dm7", "Fmaj7", "G7"], 8,
            dur=15)
        gate = ears.producer_gate(stub)
        self.assertFalse(gate["pass"])
        self.assertIn("too short",
                      " ".join(gate["problems"]))


class ReferenceDimensions(unittest.TestCase):
    def test_every_compare_dimension_documented(self):
        def report():
            return {
                "path": "x", "bands": {
                    b: {"energy_pct": 10.0,
                        "db_rel_total": -10.0}
                    for b, _lo, _hi in ears.BANDS},
                "loudness": {"integrated_lufs": -14.0},
                "crest_db": 12.0,
                "spectral_centroid_hz": 2000.0,
                "stereo": {"width_side_pct": 20.0},
                "tempo": {"bpm": 91.0},
                "key": {"key": "D minor"}}
        documented = {d["dimension"]
                      for d in ears.REFERENCE_DIMENSIONS}
        emitted = {d["dimension"] for d in
                   ears.compare(report(), report())["diffs"]}
        self.assertLessEqual(emitted, documented)
        for dim in ("loudness_range_lu", "rms_spread_db",
                    "distinct_chords", "chord_changes",
                    "sections", "groove_grid", "bands_pct",
                    "bar_corr_mean", "hat_velocity_cv"):
            self.assertIn(dim, documented)
        for d in ears.REFERENCE_DIMENSIONS:
            self.assertTrue(d["source"] and d["unit"]
                            and d["means"], d)

    def test_presentation_bar_documented(self):
        bar = producer.PRESENTATION_BAR
        self.assertIn("Suno/reference", bar["standard"])
        self.assertIn("blind_calibration",
                      bar["calibration"])
        self.assertIn("file=None", bar["on_fail"])
        self.assertIn("presentable=False", bar["on_fail"])


def _fake_render(gate_pass=True):
    def render(plan, out_wav):
        with open(out_wav, "wb") as fh:
            fh.write(b"RIFF" + b"\0" * 4 + b"WAVEfmt ")
        return {"bpm": 91, "title": "internal",
                "wav": os.path.basename(out_wav),
                "gate": {"pass": gate_pass,
                         "problems": ([] if gate_pass
                                      else ["hollow mids"])}}
    return render


class ProducePresentationBar(unittest.TestCase):
    def _seed_stale(self, d):
        for name in ("take.mp3", "PROVENANCE.json"):
            with open(os.path.join(d, name), "w") as fh:
                fh.write("stale")

    def _assert_no_artefact(self, d, out):
        self.assertTrue(
            out.startswith("PRODUCE_GATE_FAIL"), out)
        payload = _payload(out)
        self.assertFalse(payload["presentable"])
        self.assertIsNone(payload["file"])
        self.assertNotIn("take.wav", out)
        self.assertNotIn("take.mp3", out)
        for name in ("take.wav", "take.mp3",
                     "PROVENANCE.json"):
            self.assertFalse(
                os.path.exists(os.path.join(d, name)), name)
        return payload

    def test_quality_gate_fail_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self._seed_stale(d)
            with mock.patch.object(
                    pe, "render", _fake_render(False)):
                out = pe.produce(d, {"out": "take.wav"})
            payload = self._assert_no_artefact(d, out)
            self.assertIn("hollow mids",
                          payload["problems"])
            self.assertTrue(
                payload["blind_calibration"]["pass"])

    def test_ears_gate_fail_on_v2_shape(self):
        heard = ears.CALIBRATION_FIXTURES[1][2]  # v2
        heard = dict(heard, tempo={"bpm": 91},
                     key={"key": "D minor"},
                     loudness={"integrated_lufs": -14.0,
                               "loudness_range_lu": 1.9})
        with tempfile.TemporaryDirectory() as d:
            self._seed_stale(d)
            with mock.patch.object(
                    pe, "render", _fake_render(True)), \
                    mock.patch.object(
                        ears, "listen", return_value=heard):
                out = pe.produce(d, {"out": "take.wav"})
            payload = self._assert_no_artefact(d, out)
            self.assertFalse(
                payload["producer_gate"]["pass"])

    def test_ears_unavailable_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            self._seed_stale(d)
            with mock.patch.object(
                    pe, "render", _fake_render(True)), \
                    mock.patch.object(
                        ears, "listen",
                        side_effect=RuntimeError("no ear")):
                out = pe.produce(d, {"out": "take.wav"})
            payload = self._assert_no_artefact(d, out)
            self.assertIn("ears unavailable",
                          " ".join(payload["problems"]))

    def test_broken_calibration_renders_nothing(self):
        broken = {"pass": False, "verdicts": []}
        with tempfile.TemporaryDirectory() as d:
            self._seed_stale(d)
            with open(os.path.join(d, "take.wav"), "w") as fh:
                fh.write("stale")
            render = mock.Mock(side_effect=AssertionError(
                "must not render"))
            with mock.patch.object(pe, "render", render), \
                    mock.patch.object(
                        ears, "blind_calibration",
                        return_value=broken):
                out = pe.produce(d, {"out": "take.wav"})
            render.assert_not_called()
            self._assert_no_artefact(d, out)

    def test_all_gates_pass_is_presentable(self):
        heard = dict(ears.CALIBRATION_FIXTURES[3][2],
                     tempo={"bpm": 91},
                     key={"key": "D minor"},
                     loudness={"integrated_lufs": -14.0,
                               "loudness_range_lu": 6.2})
        no_ffmpeg = mock.Mock(
            return_value=mock.Mock(stdout=""))
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(
                    pe, "render", _fake_render(True)), \
                    mock.patch.object(
                        ears, "listen", return_value=heard), \
                    mock.patch.object(
                        pe.subprocess, "run", no_ffmpeg):
                out = pe.produce(d, {"out": "take.wav"})
            self.assertTrue(out.startswith("PRODUCE_OK"), out)
            payload = _payload(out)
            self.assertTrue(payload["presentable"])
            self.assertEqual(payload["wav"], "take.wav")
            self.assertTrue(
                payload["blind_calibration"]["pass"])
            self.assertTrue(os.path.exists(
                os.path.join(d, "take.wav")))
            self.assertTrue(os.path.exists(
                os.path.join(d, "PROVENANCE.json")))


if __name__ == "__main__":
    unittest.main()
