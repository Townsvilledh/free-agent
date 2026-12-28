"""Presentation bar (27 Dec): v1/v2/v3 graded trash by
Ethuram; no proof presented until musical at
Suno/reference standard. Blind calibration must reject
v1-v3, produce() gate-fail carries no presentable file
path and leaves no artefact, ears failure fails closed,
reference dimensions documented. Canonical dimensions
(groove pocket, drum weight, bass lock, harmonic
movement audible, arrangement dynamics, humanisation,
mix bands) fail by name; Ethuram grade outranks the
rubric; ACE-Step/HeartMuLa companion audio is labelled
never Lille synthesis. Render/ears are mocked: these
tests generate no track."""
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
        for dim in pe.PRESENTATION_DIMENSIONS:
            self.assertIn(dim, documented)
        self.assertEqual(
            pe.PRESENTATION_DIMENSIONS,
            ("groove_pocket", "drum_weight", "bass_lock",
             "harmonic_movement_audible",
             "arrangement_dynamics", "humanisation",
             "mix_bands"))
        for d in ears.REFERENCE_DIMENSIONS:
            self.assertTrue(d["source"] and d["unit"]
                            and d["means"], d)

    def test_presentation_bar_documented(self):
        bar = producer.PRESENTATION_BAR
        self.assertIn("Suno/reference", bar["standard"])
        self.assertEqual(bar["dimensions"],
                         list(pe.PRESENTATION_DIMENSIONS))
        self.assertIn("blind_calibration",
                      bar["calibration"])
        self.assertIn("file=None", bar["on_fail"])
        self.assertIn("presentable=False", bar["on_fail"])
        self.assertIn("outranks", bar["ethuram_grade"])
        self.assertIn("never Lille",
                      bar["companion"])


def _quality(gate_pass=True):
    dims = {}
    for name in ("groove_pocket", "drum_weight",
                 "bass_lock", "humanisation", "mix_bands"):
        failed = not gate_pass and name == "mix_bands"
        dims[name] = {
            "status": "fail" if failed else "pass",
            "pass": not failed,
            "problems": (["hollow mids: 2.0% 500Hz-2kHz "
                          "(v1 fault)"] if failed
                         else []),
            "measured": {}}
    return {"pass": gate_pass,
            "problems": ([] if gate_pass else
                         ["hollow mids: 2.0% 500Hz-2kHz "
                          "(v1 fault)"]),
            "dimensions": dims,
            "failed_dimensions": ([] if gate_pass
                                  else ["mix_bands"])}


def _fake_render(gate_pass=True):
    def render(plan, out_wav):
        with open(out_wav, "wb") as fh:
            fh.write(b"RIFF" + b"\0" * 4 + b"WAVEfmt ")
        return {"bpm": 91, "title": "internal",
                "wav": os.path.basename(out_wav),
                "presentable": False,
                "gate": _quality(gate_pass)}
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
            self.assertIn("mix_bands: hollow mids",
                          " ".join(payload["problems"]))
            self.assertIn("mix_bands",
                          payload["failed_dimensions"])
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
            self.assertIn("arrangement_dynamics",
                          payload["failed_dimensions"])
            self.assertIn(
                "arrangement_dynamics:",
                " ".join(payload["problems"]))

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
            self.assertIn("harmonic_movement_audible",
                          payload["failed_dimensions"])
            self.assertIn("arrangement_dynamics",
                          payload["failed_dimensions"])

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
            self.assertTrue(
                payload["presentation_gate"]["pass"])
            self.assertEqual(
                payload["presentation_gate"]
                ["failed_dimensions"], [])
            for dim in pe.PRESENTATION_DIMENSIONS:
                self.assertEqual(
                    payload["presentation_gate"]
                    ["dimensions"][dim]["status"],
                    "pass", dim)
            self.assertTrue(
                payload["provenance"]["lille_synthesis"])
            self.assertEqual(payload["wav"], "take.wav")
            self.assertTrue(
                payload["blind_calibration"]["pass"])
            self.assertTrue(os.path.exists(
                os.path.join(d, "take.wav")))
            self.assertTrue(os.path.exists(
                os.path.join(d, "PROVENANCE.json")))



V1_PLAN = {
    # v1-style: tempo/swing out of pocket, snare off
    # beats 2+4, kick colliding with snare and missing
    # the downbeat, bass roots out of register with
    # bass disabled, two-chord stasis.
    "bpm": 120, "swing": 0.5,
    "kick_steps": [2, 4, 8, 12], "snare_steps": [4, 10],
    "chords": [[65, 69, 72], [62, 65, 69]],
    "bass_roots": [65, 69],
    "sections": [{"name": "verse", "bars": 16,
                  "drums": 1, "bass": 0, "loop": 1,
                  "extra": 0}],
}


class V1StylePlanFailsByName(unittest.TestCase):
    def test_every_canonical_dimension_named(self):
        import numpy as np
        plan = pe.validate_plan(V1_PLAN)
        quality = pe.quality_gate(
            np.zeros((44100 * 30, 2)), plan,
            [0.5] * 16, 2.0)
        ears_gate = ears.producer_gate(
            ears.CALIBRATION_FIXTURES[0][2])  # v1 shape
        gate = pe.presentation_gate(
            V1_PLAN, quality=quality,
            ears_gate=ears_gate)
        self.assertFalse(gate["pass"])
        self.assertFalse(gate["presentable"])
        for dim in pe.PRESENTATION_DIMENSIONS:
            self.assertIn(dim, gate["failed_dimensions"],
                          dim)
            self.assertEqual(
                gate["dimensions"][dim]["status"],
                "fail", dim)
            self.assertIn(dim + ":",
                          " ".join(gate["problems"]), dim)

    def test_produce_refuses_v1_plan_before_render(self):
        with tempfile.TemporaryDirectory() as d:
            render = mock.Mock(side_effect=AssertionError(
                "must not render a below-bar plan"))
            with mock.patch.object(pe, "render", render):
                out = pe.produce(
                    d, {"out": "take.wav",
                        "plan": V1_PLAN})
            render.assert_not_called()
            self.assertTrue(
                out.startswith("PRODUCE_GATE_FAIL"), out)
            payload = _payload(out)
            self.assertFalse(payload["presentable"])
            self.assertIsNone(payload["file"])
            for dim in ("groove_pocket", "drum_weight",
                        "bass_lock", "humanisation"):
                self.assertIn(
                    dim, payload["failed_dimensions"],
                    dim)
            self.assertFalse(os.path.exists(
                os.path.join(d, "take.wav")))

    def test_unmeasured_dimensions_fail_closed(self):
        gate = pe.presentation_gate({})
        self.assertFalse(gate["pass"])
        for dim in pe.PRESENTATION_DIMENSIONS:
            self.assertIn(dim, gate["failed_dimensions"],
                          dim)
        self.assertIn("unmeasured",
                      " ".join(gate["problems"]))


class EthuramGradeOutranksRubric(unittest.TestCase):
    def _passing_gate(self, **kw):
        ears_gate = ears.producer_gate(
            ears.CALIBRATION_FIXTURES[3][2])
        return pe.presentation_gate(
            {}, quality=_quality(True),
            ears_gate=ears_gate, **kw)

    def test_discard_overrides_rubric_pass(self):
        self.assertTrue(self._passing_gate()["pass"])
        gate = self._passing_gate(grade="trash")
        self.assertFalse(gate["pass"])
        self.assertFalse(gate["presentable"])
        self.assertTrue(gate["grade_override"])
        self.assertIn("ethuram_grade",
                      gate["failed_dimensions"])
        for dim in pe.PRESENTATION_DIMENSIONS:
            self.assertEqual(
                gate["dimensions"][dim]["status"],
                "pass", dim)

    def test_keep_never_rescues_below_bar(self):
        ears_gate = ears.producer_gate(
            ears.CALIBRATION_FIXTURES[0][2])  # v1
        gate = pe.presentation_gate(
            {}, quality=_quality(True),
            ears_gate=ears_gate, grade="keep")
        self.assertFalse(gate["pass"])
        self.assertFalse(gate["grade_override"])
        self.assertIn("arrangement_dynamics",
                      gate["failed_dimensions"])

    def test_produce_discard_refuses_before_render(self):
        with tempfile.TemporaryDirectory() as d:
            render = mock.Mock(side_effect=AssertionError(
                "must not render a discarded take"))
            with mock.patch.object(pe, "render", render):
                out = pe.produce(
                    d, {"out": "take.wav",
                        "ethuram_grade": "discard"})
            render.assert_not_called()
            payload = _payload(out)
            self.assertIn("ethuram_grade",
                          payload["failed_dimensions"])
            self.assertIn("outranks",
                          " ".join(payload["problems"]))


class CompanionNeverLilleSynthesis(unittest.TestCase):
    def test_classify_companion_engines(self):
        for source, engine in (
                ("ACE-Step 1.5", "ACE-Step"),
                ("acestep-v15-xl-turbo", "ACE-Step"),
                ("HeartMuLa-oss-3B", "HeartMuLa"),
                ("heartlib companion", "HeartMuLa")):
            got = pe.classify_source(source)
            self.assertEqual(got["kind"],
                             "companion_rendering", source)
            self.assertEqual(got["engine"], engine)
            self.assertFalse(got["lille_synthesis"])
            self.assertIn("never Lille synthesis",
                          got["label"])

    def test_companion_fails_provenance_dimension(self):
        ears_gate = ears.producer_gate(
            ears.CALIBRATION_FIXTURES[3][2])
        gate = pe.presentation_gate(
            {}, quality=_quality(True),
            ears_gate=ears_gate, source="ACE-Step")
        self.assertFalse(gate["pass"])
        self.assertFalse(
            gate["presentable_as_lille_synthesis"])
        self.assertIn("provenance_label",
                      gate["failed_dimensions"])
        self.assertIn("Companion rendering (ACE-Step)",
                      " ".join(gate["problems"]))

    def test_unknown_source_fails_closed(self):
        gate = pe.presentation_gate(
            {}, quality=_quality(True),
            ears_gate=ears.producer_gate(
                ears.CALIBRATION_FIXTURES[3][2]),
            source="MysterySongAI v9")
        self.assertFalse(gate["pass"])
        self.assertIn("provenance_label",
                      gate["failed_dimensions"])

    def test_produce_companion_refused_labelled(self):
        with tempfile.TemporaryDirectory() as d:
            render = mock.Mock(side_effect=AssertionError(
                "must not render companion as Lille"))
            with mock.patch.object(pe, "render", render):
                out = pe.produce(
                    d, {"out": "take.wav",
                        "source": "HeartMuLa"})
            render.assert_not_called()
            payload = _payload(out)
            self.assertIn("provenance_label",
                          payload["failed_dimensions"])
            self.assertEqual(
                payload["provenance"]["kind"],
                "companion_rendering")
            self.assertIn(
                "never Lille synthesis",
                payload["provenance"]["label"])
            self.assertFalse(os.path.exists(
                os.path.join(d, "take.wav")))

    def test_provenance_label_companion(self):
        label = producer.provenance_label(
            "ACE-Step companion rendering",
            "Lille wrote the plan and lyrics")
        self.assertIn("Companion rendering (ACE-Step)",
                      label)
        self.assertIn("never Lille synthesis", label)
        self.assertNotIn("code-driven DSP only", label)


if __name__ == "__main__":
    unittest.main()
