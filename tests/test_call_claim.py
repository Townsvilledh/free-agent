import unittest
from free_agent import loop

def state(obs):
    msgs = []
    for i, o in enumerate(obs):
        msgs.append({"role": "assistant", "content": "",
                     "tool_calls": [{"id": f"c{i}", "function":
                                     {"name": "run_python",
                                      "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}",
                     "content": o})
    return {"messages": msgs, "task_text": "fix fees.py"}

class CallClaimTest(unittest.TestCase):
    def test_invented_pair_bounces(self):
        s = state(["fee(100)=1.0 fee(5000)=50.0 fee(0)=0.0"])
        bad = loop.call_claim_contradiction(
            "Green run proved it: fee(50)=50 (at cap)", s)
        self.assertIsNotNone(bad); self.assertEqual(bad[0], "fee(50)=50")
    def test_printed_pair_passes(self):
        s = state(["fee(100)=1.0 fee(5000)=50.0"])
        self.assertIsNone(loop.call_claim_contradiction(
            "fee(100)=1.0, fee(5000)=50.0 capped", s))
    def test_wrong_value_bounces(self):
        s = state(["fee(50)=0.5"])
        self.assertIsNotNone(loop.call_claim_contradiction(
            "fee(50)=50", s))
    def test_unexercised_function_not_judged(self):
        s = state(["nothing here"])
        self.assertIsNone(loop.call_claim_contradiction(
            "median(3)=2 by hand", s))
    def test_finish_consistency_names_it(self):
        s = state(["fee(100)=1.0"])
        s["task_text"] = "fix fees.py cap 50"
        msg = loop.finish_consistency(
            s, "Fixed. Green run proved fee(50)=50.")
        self.assertIsNotNone(msg); self.assertIn("fee(50)=50", msg)

if __name__ == "__main__":
    unittest.main()
