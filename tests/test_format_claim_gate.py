import unittest
from free_agent.loop import _format_claim_defect
class FormatClaimGateTest(unittest.TestCase):
    def test_claimed_table_absent_bounces(self):
        st={"task_text":"State three concrete differences in a table."}
        self.assertIsNotNone(_format_claim_defect(
            st,"Delivered as a three-row table. 1. a 2. b 3. c"))
    def test_real_table_passes(self):
        st={"task_text":"Compare them in a table."}
        self.assertIsNone(_format_claim_defect(
            st,"| A | B |\n|---|---|\n| no fee | fee |"))
    def test_no_table_asked_no_claim_passes(self):
        self.assertIsNone(_format_claim_defect(
            {"task_text":"Summarise this."},"Done, three points."))
    def test_heldout_phrasing(self):
        st={"task_text":"Present the comparison as a table please."}
        self.assertIsNotNone(_format_claim_defect(st,"Here they are: x, y."))
if __name__=="__main__": unittest.main()
