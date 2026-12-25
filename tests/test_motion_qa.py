import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import motion_qa, skills


def frame_with_block(x, size=40, block=10, value=200):
    rows = []
    for r in range(size):
        row = bytearray(size)
        if 15 <= r < 15 + block:
            for c in range(x, min(size, x + block)):
                row[c] = value
        rows.append(bytes(row))
    return rows


class MotionQaTest(unittest.TestCase):
    def test_keyframe_swap_fails(self):
        a, b = frame_with_block(2), frame_with_block(28)
        seq = [a, a, a, b, b, b]  # held stills, one jump: switching
        verdict = motion_qa.assess_motion(seq)
        self.assertFalse(verdict["passed"], verdict)

    def test_eased_inbetweens_pass(self):
        pos = motion_qa.timing_chart(13)
        seq = [frame_with_block(round(2 + 26 * p)) for p in pos]
        verdict = motion_qa.assess_motion(seq)
        self.assertTrue(verdict["passed"], verdict)

    def test_identical_stills_fail(self):
        a = frame_with_block(5)
        self.assertFalse(motion_qa.assess_motion([a] * 6)["passed"])

    def test_flicker_fails(self):
        seq = [frame_with_block(5, value=200 if i % 2 else 60) for i in range(8)]
        # widen block so mean luminance swings hard
        seq = [[bytes([200 if i % 2 else 40] * 40)] * 40 for i in range(8)]
        verdict = motion_qa.assess_motion(seq)
        self.assertFalse(verdict["passed"])
        self.assertTrue(any("flicker" in r for r in verdict["reasons"]), verdict)

    def test_timing_chart_eases(self):
        pos = motion_qa.timing_chart(9)
        gaps = [b - a for a, b in zip(pos, pos[1:])]
        self.assertLess(gaps[0], gaps[4])   # slow out of the key
        self.assertLess(gaps[-1], gaps[4])  # slow into the next key
        self.assertEqual((pos[0], pos[-1]), (0.0, 1.0))

    def test_inbetween_plan_covers_keys(self):
        plan = motion_qa.inbetween_plan(["A", "B", "C"], fps=24, seconds_per_key=0.5)
        self.assertEqual(plan[0], (0, 0.0, 0))
        self.assertEqual(plan[-1][0], 2)
        self.assertGreater(len(plan), 20)

    def test_video_motion_skill_loads_and_selects(self):
        packs, refused = skills.discover([skills.default_roots()[0]])
        self.assertEqual(refused, [])
        names = {p["name"] for p in packs}
        self.assertIn("video-motion", names)
        for task in ("make this music video clip move smoothly",
                     "animate between these keyframes",
                     "why does the diffusion video flicker"):
            picked = [p["name"] for p in skills.select_skills(task)]
            self.assertIn("video-motion", picked, task)
        text = {p["name"]: p for p in packs}["video-motion"]["text"]
        self.assertIn("keyframe switching is not animation", text.lower())
        self.assertIn("temporal attention", text.lower())


if __name__ == "__main__":
    unittest.main()
