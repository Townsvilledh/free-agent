"""Legal/video competence gate (Ethuram 2026-12-20):
generic legal finishes and video finishes without the
final-sketch stage fail deterministically."""
import unittest

from free_agent.loop import _legal_video_finish_defect


def state(task):
    return {"task_text": task}


class LegalVideoGate(unittest.TestCase):
    def test_generic_legal_fails(self):
        d = _legal_video_finish_defect(
            state("audit the legal risk of this wallet"),
            "Legal matters are complex and regulations "
            "vary. You should consult a qualified lawyer "
            "for advice tailored to your situation and "
            "ensure compliance with all applicable laws "
            "and requirements in your area before "
            "proceeding with any launch plans at all.")
        self.assertIsNotNone(d)
        self.assertIn("legal finish missing", d)

    def test_specific_legal_passes(self):
        d = _legal_video_finish_defect(
            state("audit the legal risk of this wallet"),
            "Nigeria: CBN payment-system rules, section "
            "9.1, make an operated custodial wallet "
            "licence required; the pure-software leg "
            "survives with no licence, the custody leg "
            "is cut. Primary source checked directly, "
            "verdict per leg stated with exact rule, "
            "jurisdiction and consequence named here.")
        self.assertIsNone(d)

    def test_video_without_final_sketch_fails(self):
        d = _legal_video_finish_defect(
            state("make a trailer video scene"),
            "I made a nice video with scenes and music "
            "and it looks great and professional and "
            "ready to post everywhere for everyone to "
            "enjoy right away without any further work "
            "or checks needed from anyone at all today.")
        self.assertIsNotNone(d)
        self.assertIn("video finish missing", d)

    def test_video_complete_passes(self):
        d = _legal_video_finish_defect(
            state("make a trailer video scene"),
            "Script and storyboard locked, sketch frames "
            "drawn per scene, final sketch redraw is "
            "Lille's own ending stage. Lip-sync checked "
            "on the sung word, beat timing verified in "
            "seconds per frame. This cut is proof only, "
            "watermark present, not commercial-safe "
            "until licence clears for release use.")
        self.assertIsNone(d)

    def test_unrelated_task_untouched(self):
        self.assertIsNone(_legal_video_finish_defect(
            state("summarise this article"),
            "Short summary here. " * 20))


if __name__ == "__main__":
    unittest.main()
