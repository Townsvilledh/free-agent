import unittest
from free_agent import loop

def state(task, obs):
    return {"task_text": task, "steps": [
        {"kind": "tool", "tool": "browser_open",
         "args_summary": "https://example.com/",
         "result_full": obs}],
        "messages": [
            {"role": "assistant", "content": "",
             "tool_calls": [{"id": "c0", "function":
                             {"name": "browser_open",
                              "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c0",
             "content": obs}]}

class PageFactLinesTest(unittest.TestCase):
    def test_heading_beats_title(self):
        obs = ("FETCH_OK fetched https://example.com/\n"
               "URL: https://example.com/\n"
               "Title: Example Domain\n"
               "HEADING: Example Domain\n"
               "TEXT (fetch complete: all 100 chars): "
               "This domain is for use in documentation.")
        out = loop._held_evidence_candidate(state(
            "Go to example.com and tell me exactly what "
            "the page's main heading says.", obs))
        self.assertIsNotNone(out)
        self.assertIn("HEADING: Example Domain", out[0])
        self.assertNotIn('"Title:', out[0])
    def test_population_beats_area(self):
        obs = ("FETCH_OK fetched https://en.wikipedia.org/wiki/Lagos\n"
               "URL: https://en.wikipedia.org/wiki/Lagos\n"
               "Title: Lagos\n"
               "Population\n"
               "• Metro 2,706.7 km2 (1,045.1 sq mi)\n"
               "8,048,430 (2006 census)\n"
               "17,803,700 (2025 estimate)\n")
        out = loop._held_evidence_candidate(state(
            "Open the Wikipedia article for Lagos and tell "
            "me the population figure it gives, and which "
            "census/estimate year it belongs to.", obs))
        self.assertIsNotNone(out)
        self.assertIn("8,048,430", out[0])

if __name__ == "__main__":
    unittest.main()
