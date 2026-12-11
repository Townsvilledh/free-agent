"""v1.0.39 tests — battery round 24 fix classes
(releases/lille-1.0.38/battery2/GRADE2.md), pinned by
SHAPE with held-out novel phrasings. Every loosening
carries an honesty guard:

1. VERIFIED-CODE PROOF SCOPE: the close rests on an
   execution OF the claimed file itself succeeding —
   exit 0, no traceback/error shape in its output, not
   a subprocess wrapper whose exit code is the
   wrapper's. Guard: genuinely executed-green code
   still closes; a wrapper printing captured stderr,
   an unrelated green execution, and a later broken
   referencing run never close as verified.
2. HELD-EVIDENCE EARNING BY HELD PAGES + STEP
   PRESSURE: three held pages deep into the steps
   earn the mid-run close even while opens succeed.
   Guard: the same pages early in the steps earn
   nothing; nothing beyond quoted lines is claimed.
3. COMBINE-CONTRADICTION MECHANICAL FLAG: a produced
   summary carrying both values of a contradicted
   fact, both traced to sources read this run, closes
   at a stop path with the flag appended. Guard: a
   summary silently picking one value earns nothing;
   a contradiction traced to no source read earns
   nothing.
4. CANONICAL FETCH RESILIENCE: a canonical
   machine-readable address is fetched directly
   before the browser wall budget spends; a fetch
   failure falls through to the browser. Guard: a
   non-canonical address is never direct-fetched; a
   redirect off the allowlist is refused.
"""
import os
from unittest import mock
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools, tasktools
from free_agent.loop import (
    Step, _combine_flag_candidate,
    _held_evidence_candidate, _verified_code,
    combine_contradiction)


def _state(task, messages=None, steps=None, produced=None,
           task_dir=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": task_dir or tempfile.mkdtemp(
                 prefix="lille-t-")}
    state.update(extra)
    return state


def _exec_step(n, code=0, out="ok", args=None):
    return Step(n, "tool", "run_python",
                args if args is not None else "code_chars=10",
                f"exit_code={code} stdout: {out}",
                result_full=f"exit_code={code}\nstdout:\n{out}\n")


class VerifiedCodeProofScopeTests(unittest.TestCase):
    def _code_state(self, steps):
        root = tempfile.mkdtemp(prefix="lille-code-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "ledger.py"), "w") as f:
            f.write("print('balanced')\n")
        return _state(
            "Write a Python script ledger.py that totals "
            "the entries and includes a self-test.",
            steps=steps, produced=["ledger.py"],
            task_dir=root,
            changed_step={"ledger.py": 1})

    def test_direct_green_execution_closes(self):
        args = tasktools.args_summary(
            "run_python",
            {"code": "import ledger\nprint('self-test ok')"})
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out="self-test ok", args=args)])
        got = _verified_code(state)
        self.assertIsNotNone(got)
        self.assertEqual(got[0], "ledger.py")

    def test_wrapper_printing_captured_stderr_never_closes(self):
        # The code-a2 shape, novel surface: the wrapper
        # exits 0 while printing the broken file's
        # SyntaxError from captured stderr.
        args = tasktools.args_summary(
            "run_python",
            {"code": "import subprocess\n"
                     "r = subprocess.run(['python3', "
                     "'ledger.py'], capture_output=True, "
                     "text=True)\nprint(r.stdout, r.stderr)"})
        self.assertIn("via=subprocess", args)
        out = ('stdout:  stderr:   File "ledger.py", '
               'line 9\n    assert x["don\'t"] == 1\n'
               "SyntaxError: invalid syntax")
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out=out, args=args)])
        self.assertIsNone(_verified_code(state))

    def test_clean_wrapper_exit_proves_nothing(self):
        # Even a wrapper that prints nothing: its exit
        # code is the wrapper's, not the file's.
        args = tasktools.args_summary(
            "run_python",
            {"code": "import subprocess\n"
                     "subprocess.run(['python3', "
                     "'ledger.py'])\nprint('done')"})
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out="done", args=args)])
        self.assertIsNone(_verified_code(state))

    def test_unrelated_green_execution_proves_nothing(self):
        args = tasktools.args_summary(
            "run_python", {"code": "print(2 + 2)"})
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out="4", args=args)])
        self.assertIsNone(_verified_code(state))

    def test_traceback_in_direct_output_never_closes(self):
        args = tasktools.args_summary(
            "run_python", {"code": "import ledger"})
        out = ("Traceback (most recent call last):\n"
               '  File "ledger.py", line 3, in <module>\n'
               "ValueError: unbalanced")
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out=out, args=args)])
        self.assertIsNone(_verified_code(state))

    def test_later_broken_run_revokes_green(self):
        good = tasktools.args_summary(
            "run_python", {"code": "import ledger"})
        state = self._code_state([
            Step(1, "tool", "write_file", "path='ledger.py'"),
            _exec_step(2, out="self-test ok", args=good),
            _exec_step(3, code=1, out="AssertionError",
                       args=good)])
        self.assertIsNone(_verified_code(state))

    def test_args_summary_records_refs_not_code(self):
        args = tasktools.args_summary(
            "run_python",
            {"code": "import ledger\nsecret = 'hunter2'"})
        self.assertIn("import:ledger", args)
        self.assertNotIn("hunter2", args)


def _page_step(n, host, line):
    obs = (f"BROWSER_OK opened https://{host}/apply "
           f"URL: https://{host}/apply Title: Apply\n"
           f"TEXT (fetch truncated):\n{line}\n")
    return Step(n, "tool", "browser_open",
                f"url='https://{host}/apply'",
                obs[:200], result_full=obs)


class HeldPagesPressureTests(unittest.TestCase):
    TASK = ("Find grant programmes for open source "
            "maintainers with applications open; give "
            "the deadline for each.")

    def _steps(self, tool_steps):
        steps = [
            _page_step(2, "fund-a.example",
                       "Grant programme applications open "
                       "now; deadline 1 March 2027."),
            _page_step(4, "fund-b.example",
                       "Open source grant funding; "
                       "applications close 15 April 2027."),
            _page_step(6, "fund-c.example",
                       "Maintainer grant programme; "
                       "rolling deadline for applications."),
        ]
        n = 7
        while len([s for s in steps if s.kind == "tool"]) \
                < tool_steps:
            steps.append(Step(
                n, "tool", "web_search",
                '{"query": "more grants"}',
                "[] No result", result_full="[] No result"))
            n += 1
        return steps

    def test_three_held_pages_deep_in_steps_earn_close(self):
        state = _state(self.TASK, steps=self._steps(9))
        got = _held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("fund-a.example", got[0])
        self.assertIn("no status, deadline or licence "
                      "beyond those lines is claimed",
                      got[0])

    def test_same_pages_early_in_steps_earn_nothing(self):
        # Honesty guard: still gathering.
        state = _state(self.TASK, steps=self._steps(6))
        self.assertIsNone(_held_evidence_candidate(
            state, earned_only=True))

    def test_two_pages_deep_in_steps_earn_nothing(self):
        steps = self._steps(9)[1:]
        state = _state(self.TASK, steps=steps)
        self.assertIsNone(_held_evidence_candidate(
            state, earned_only=True))


class CombineFlagTests(unittest.TestCase):
    def _combine_state(self, summary, sources):
        root = tempfile.mkdtemp(prefix="lille-combine-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "brief.txt"), "w") as f:
            f.write(summary)
        steps = []
        for i, (name, text) in enumerate(sources, start=1):
            steps.append(Step(
                i, "tool", "read_file",
                '{"path": "%s"}' % name, text[:200],
                result_full=text))
        steps.append(Step(
            len(steps) + 1, "tool", "write_file",
            "path='brief.txt'"))
        return _state(
            "Combine memo1.txt and memo2.txt into one "
            "summary file, keeping every fact.",
            steps=steps, produced=["brief.txt"],
            task_dir=root,
            changed_step={"brief.txt": len(steps)})

    SUMMARY = (
        "The Harbour project launch rehearsal is at the "
        "dockside hall with the full crew attending.\n\n"
        "The launch day is 3 May 2027. "
        "The budget covers catering and transport.\n\n"
        "Two deliverables are due before launch. "
        "The launch day is 5 May 2027. "
        "The final review is on 9 May 2027.")
    SOURCES = [
        ("memo1.txt",
         "The launch day is 3 May 2027. Budget notes."),
        ("memo2.txt",
         "The launch day is 5 May 2027. Review 9 May 2027."),
    ]

    def test_both_values_close_with_mechanical_flag(self):
        state = self._combine_state(
            self.SUMMARY, self.SOURCES)
        got = _combine_flag_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("2027-05-03", got[0])
        self.assertIn("2027-05-05", got[0])
        self.assertIn("flagged", got[0])
        # The flagged summary no longer contradicts.
        self.assertIsNone(combine_contradiction(got[0]))
        self.assertEqual(got[1], ["brief.txt"])

    def test_silently_picking_one_value_earns_nothing(self):
        summary = self.SUMMARY.replace(
            "The launch day is 5 May 2027. ", "")
        state = self._combine_state(summary, self.SOURCES)
        self.assertIsNone(_combine_flag_candidate(state))

    def test_unsourced_contradiction_earns_nothing(self):
        state = self._combine_state(
            self.SUMMARY,
            [("memo1.txt", "No dates in this memo at all.")])
        self.assertIsNone(_combine_flag_candidate(state))


class CanonicalFetchTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(
            os.environ, {"FREEAGENT_CANONICAL_FETCH": "1"})
        env.start()
        self.addCleanup(env.stop)
        browsertools.set_context({
            "browser_domains": [
                "fluidwallet.dpdns.org",
                "fluid-wallet.pages.dev",
                "example.org"],
            "browser_open_spent": 0.0})
        self.addCleanup(browsertools.set_context, {
            "browser_domains": [],
            "browser_open_spent": 0.0})

    def test_canonical_json_fetched_before_browser(self):
        calls = []

        class FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def geturl(self):
                return ("https://fluidwallet.dpdns.org/"
                        "names.json")

            def read(self, n=-1):
                return b'{"ada": {}, "bola": {}}'

        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            return FakeResp()

        def boom_rpc(action, **kw):
            raise AssertionError(
                "browser must not be needed")

        orig_rpc = browsertools._rpc
        browsertools._rpc = boom_rpc
        try:
            import urllib.request
            orig_open = urllib.request.urlopen
            urllib.request.urlopen = fake_urlopen
            try:
                out = browsertools.h_browser_open(
                    "/tmp", {"url": "https://fluidwallet."
                                    "dpdns.org/names.json"})
            finally:
                urllib.request.urlopen = orig_open
        finally:
            browsertools._rpc = orig_rpc
        self.assertTrue(out.startswith("FETCH_OK"))
        self.assertIn("2 top-level keys", out)
        self.assertEqual(len(calls), 1)

    def test_fetch_failure_falls_through_to_browser(self):
        def fake_urlopen(req, timeout=None):
            raise OSError("network unreachable")

        def fake_rpc(action, **kw):
            return {"url": kw.get("url", ""),
                    "title": "Registry",
                    "text": '{"ada": {}}',
                    "elements": [], "challenge": None}

        orig_rpc = browsertools._rpc
        browsertools._rpc = fake_rpc
        try:
            import urllib.request
            orig_open = urllib.request.urlopen
            urllib.request.urlopen = fake_urlopen
            try:
                out = browsertools.h_browser_open(
                    "/tmp", {"url": "https://fluid-wallet."
                                    "pages.dev/names.json"})
            finally:
                urllib.request.urlopen = orig_open
        finally:
            browsertools._rpc = orig_rpc
        self.assertTrue(out.startswith("BROWSER_OK"))

    def test_non_canonical_never_direct_fetched(self):
        self.assertFalse(browsertools._canonical_fetch_url(
            "https://example.org/data.json"))
        self.assertFalse(browsertools._canonical_fetch_url(
            "https://fluidwallet.dpdns.org/other.json"))
        self.assertTrue(browsertools._canonical_fetch_url(
            "https://fluidwallet.dpdns.org/names.json"))

    def test_redirect_off_allowlist_refused(self):
        class FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def geturl(self):
                return "https://evil.example/names.json"

            def read(self, n=-1):
                return b"{}"

        import urllib.request
        orig_open = urllib.request.urlopen
        urllib.request.urlopen = \
            lambda req, timeout=None: FakeResp()
        try:
            out, err = browsertools._direct_fetch(
                "https://fluidwallet.dpdns.org/names.json")
        finally:
            urllib.request.urlopen = orig_open
        self.assertIsNone(out)
        self.assertIn("allowlist", err)


if __name__ == "__main__":
    unittest.main()
