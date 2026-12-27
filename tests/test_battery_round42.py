"""Round-42 classes + v1.0.57: research latency
(parallel opens, early dated/two-source/one-source
close, latency budget naming), self-improve probe
grounding (canonical B tool, off-topic bounce),
engine inference glue (dlopen/dlsym llama/whisper
from pack, model catalogue consent/checksum, honest
unavailable, host fake-.so). Dummy secrets only."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from free_agent import loop, miniagent, selfimprove
from free_agent import tasktools

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


def tool_obs(name, content, cid):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid, "function": {
                 "name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


TRACKER = (
    "BROWSER_OK opened https://grants.example/open\n"
    "URL: https://grants.example/open\n"
    "Title: Open Grants | Grant Tracker\nTEXT:\n"
    "42 days left\n☆\nSave\nHarbour Lights Grant\n\n"
    "Online · Harbour Trust\n\nDates:\n"
    "Mar 1, 2027 – Apr 12, 2027\n\n"
    "18 days left\n☆\nSave\nPier Workshop Fund\n\n"
    "Online · Pier Co\n\nDates:\n"
    "Closes Feb 20, 2027\n")


class ResearchLatencyTest(unittest.TestCase):
    def test_parallel_safe_calls(self):
        self.assertTrue(loop.parallel_safe_calls([
            {"name": "browser_open",
             "args": {"url": "https://a.example/x"}},
            {"name": "browser_open",
             "args": {"url": "https://b.example/y"}}]))
        self.assertTrue(loop.parallel_safe_calls([
            {"name": "web_search",
             "args": {"query": "btc price"}},
            {"name": "browser_open",
             "args": {"url": "https://a.example"}}]))
        # Dependent / duplicate / finish never batch.
        self.assertFalse(loop.parallel_safe_calls([
            {"name": "browser_open",
             "args": {"url": "https://a.example"}},
            {"name": "browser_click",
             "args": {"ref": "1"}}]))
        self.assertFalse(loop.parallel_safe_calls([
            {"name": "browser_open",
             "args": {"url": "https://a.example"}},
            {"name": "browser_open",
             "args": {"url": "https://a.example"}}]))
        self.assertIn("parallel", loop.SYSTEM_PROMPT)
        self.assertIn("Latency budget",
                      loop.SYSTEM_PROMPT)

    def test_early_dated_close(self):
        listing = ("1. Open grants — "
                   "https://grants.example/open")
        steps = [
            {"n": 1, "kind": "tool", "tool": "web_search",
             "result_full": listing},
            {"n": 2, "kind": "tool",
             "tool": "browser_open",
             "args_summary":
                 "url='https://grants.example/open'",
             "result_full": TRACKER},
        ]
        state = {
            "task_text": "Find grants open right now; "
                         "give deadlines still ahead.",
            "steps": steps,
            "messages": tool_obs("browser_open",
                                 TRACKER, "b"),
            "started_at": time.time() - 130}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("Harbour Lights Grant", cand[0])
        self.assertIn("Apr 12, 2027", cand[0])
        self.assertIn("Latency budget", cand[0])
        # Early gathering still earns nothing.
        state["started_at"] = time.time() - 10
        self.assertIsNone(
            loop._research_honest_candidate(
                state, earned_only=True))

    def test_early_two_source_close(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://coinmarketcap.com/"
            "currencies/bitcoin/ TEXT: Bitcoin $97,100.00",
            "c1") + tool_obs(
            "web_search",
            "Top results: $97,000.00 Bitcoin Price - "
            "https://www.binance.com/en/price/bitcoin",
            "c2")
        steps = [{"n": i + 1, "kind": "tool", "tool": t,
                  "result_full": ""}
                 for i, t in enumerate(
                     ("browser_open", "web_search"))]
        state = {
            "task_text": "What is the price of Bitcoin "
                         "in USD? Check more than one "
                         "source, both numbers.",
            "steps": steps, "messages": msgs,
            "started_at": time.time() - 130}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("Latency budget", cand[0])
        state["started_at"] = time.time() - 10
        self.assertIsNone(
            loop._research_honest_candidate(
                state, earned_only=True))


class SelfImproveProbeTest(unittest.TestCase):
    TASK = ("Explain how you learn from a failed task: "
            "what gets distilled, what gate it must "
            "pass, and what never auto-promotes. Use "
            "your self-improve status tool.")

    def test_canonical_tool(self):
        self.assertIn("self_improve_status",
                      tasktools.task_tool_names(self.TASK))
        out = tasktools.execute(
            "self_improve_status", {}, ROOT)
        self.assertTrue(
            out.startswith("SELF_IMPROVE_STATUS:"))
        self.assertIn("anti-skills", out)
        self.assertIn("held-out", out)
        self.assertIn("never auto-promote", out)
        self.assertEqual(
            out, "SELF_IMPROVE_STATUS: "
            + selfimprove.description())

    def test_off_topic_bounce(self):
        state = {"task_text": self.TASK, "steps": []}
        defect = loop._selfimprove_finish_defect(
            state, "The weather in Lagos is warm and "
                   "the market is busy today.")
        self.assertIsNotNone(defect)
        self.assertIn("self_improve_status", defect)
        good = selfimprove.description()
        state["steps"] = [{
            "n": 1, "kind": "tool",
            "tool": "self_improve_status",
            "result_full": good}]
        self.assertIsNone(
            loop._selfimprove_finish_defect(state, good))
        # Non-self-improve tasks never judged here.
        self.assertIsNone(loop._selfimprove_finish_defect(
            {"task_text": "Draft a post", "steps": []},
            "anything"))


class EngineInferenceTest(unittest.TestCase):
    def test_model_catalogue_gate(self):
        model = dict(miniagent.MODELS[1], url="", sha256="")
        ok, line = miniagent.model_gate(
            model, 4, 10**10, False, True)
        self.assertFalse(ok)
        self.assertIn("not pinned", line)
        pinned = dict(model, url="https://example.invalid/m",
                      sha256="a" * 64)
        self.assertFalse(miniagent.model_gate(
            pinned, 4, 10**10, False, False)[0])
        self.assertFalse(miniagent.model_gate(
            pinned, 4, 10**10, True, True)[0])
        self.assertTrue(miniagent.model_gate(
            pinned, 4, 10**10, True, True,
            metered_consent=True)[0])
        self.assertTrue(miniagent.model_verify(
            pinned, "A" * 64))
        self.assertFalse(miniagent.model_verify(
            pinned, "b" * 64))

    def test_inference_status_honest(self):
        self.assertIn("ENGINE_UNAVAILABLE",
                      miniagent.inference_status(
                          False, False))
        self.assertIn("ENGINE_UNAVAILABLE",
                      miniagent.inference_status(
                          True, False))
        line = miniagent.inference_status(
            True, False,
            llama_symbols=["llama_tokenize"])
        self.assertIn("no checksum-verified model", line)
        line = miniagent.inference_status(
            True, True,
            llama_symbols=["llama_tokenize"],
            whisper_symbols=["whisper_full"])
        self.assertIn("ENGINE_UNPROVEN", line)
        self.assertIn("phone-unproven", line)
        self.assertFalse(miniagent.ENGINE_SHIPPED)
        self.assertIn("liblille_engine_inference.so",
                      miniagent.ENGINE_PACK_FILES)
        self.assertEqual(miniagent.ENGINE_PACK_VERSION,
                         "1.0.57")

    def test_glue_sources_and_workflow(self):
        cpp = read("android/app/src/main/cpp/"
                   "engine_inference.cpp")
        core = read("android/app/src/main/cpp/"
                    "engine_inference_core.h")
        for needle in ("dlopen", "dlsym",
                       "llama_model_load_from_file",
                       "whisper_init_from_file",
                       "ENGINE_UNAVAILABLE",
                       "ENGINE_UNPROVEN"):
            self.assertIn(needle, cpp + core)
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/EnginePack.kt")
        self.assertIn("liblille_engine_inference.so", kt)
        self.assertIn("nativeInferenceStatus", kt)
        wf = read(".forgejo/workflows/native-lane.yml")
        self.assertIn("engine_inference.cpp", wf)
        self.assertIn("liblille_engine_inference.so", wf)
        for base, _dirs, files in os.walk(
                os.path.join(ROOT, "android")):
            for f in files:
                self.assertFalse(f.endswith(".so"), f)

    @unittest.skipUnless(shutil.which("g++") or
                         shutil.which("c++"),
                         "host C++ compiler absent")
    def test_host_fake_so(self):
        cxx = shutil.which("g++") or shutil.which("c++")
        with tempfile.TemporaryDirectory() as td:
            fake = os.path.join(td, "fake.cpp")
            with open(fake, "w") as f:
                f.write(
                    'extern "C" int llama_tokenize()'
                    '{return 0;}\n'
                    'extern "C" int llama_decode()'
                    '{return 0;}\n'
                    'extern "C" int whisper_full()'
                    '{return 0;}\n')
            llama = os.path.join(td, "libllama.so")
            whisper = os.path.join(td, "libwhisper.so")
            subprocess.run(
                [cxx, "-shared", "-fPIC", fake,
                 "-o", llama], check=True)
            subprocess.run(
                [cxx, "-shared", "-fPIC", fake,
                 "-o", whisper], check=True)
            main = os.path.join(td, "main.cpp")
            with open(main, "w") as f:
                f.write(
                    '#include "engine_inference_core.h"\n'
                    '#include <cstdio>\n'
                    'int main(int argc, char** argv) {\n'
                    '  auto line = lille_engine::'
                    'inference_status(argv[1], argv[2],'
                    ' argc > 3);\n'
                    '  std::printf("%s\\n",'
                    ' line.c_str());\n'
                    '  return 0;\n}\n')
            exe = os.path.join(td, "probe")
            subprocess.run(
                [cxx, "-std=c++17", main,
                 "-I" + os.path.join(
                     ROOT, "android/app/src/main/cpp"),
                 "-o", exe, "-ldl"], check=True)
            out = subprocess.run(
                [exe, llama, whisper], check=True,
                capture_output=True, text=True).stdout
            self.assertIn("llama_tokenize", out)
            self.assertIn("ENGINE_UNAVAILABLE", out)
            out = subprocess.run(
                [exe, llama, whisper, "model"],
                check=True, capture_output=True,
                text=True).stdout
            self.assertIn("ENGINE_UNPROVEN", out)
            out = subprocess.run(
                [exe, os.path.join(td, "missing.so"),
                 os.path.join(td, "missing2.so")],
                check=True, capture_output=True,
                text=True).stdout
            self.assertIn("no llama/whisper symbols", out)


class VersionTest(unittest.TestCase):
    def test_v157(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 111", gradle)
        self.assertIn('versionName "1.0.88"', gradle)


if __name__ == "__main__":
    unittest.main()
