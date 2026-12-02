import json

from testkit.cli import main
from testkit.runner import run_suite

MIXED = """
import unittest
class Cases(unittest.TestCase):
    def test_pass(self): self.assertEqual(2 + 2, 4)
    def test_failure(self): self.assertEqual(1, 2)
    def test_error(self): raise ValueError("synthetic error")
    @unittest.skip("synthetic skip")
    def test_skip(self): pass
    @unittest.expectedFailure
    def test_expected_failure(self): self.fail("expected")
    @unittest.expectedFailure
    def test_unexpected_success(self): pass
    def test_subtests(self):
        with self.subTest(value="pass"): self.assertTrue(True)
        with self.subTest(value="failure"): self.fail("subtest assertion")
        with self.subTest(value="error"): raise RuntimeError("subtest error")
        with self.subTest(value="skip"): self.skipTest("subtest skip")
"""


def test_mixed_outcomes_and_subtest_counting(suite_dir):
    report = run_suite(suite_dir(MIXED), trust_tests=True)
    summary = report["summary"]
    assert report["status"] == "failed"
    assert summary["discovered"] == summary["executed"] == 7
    assert summary["unexecuted"] == summary["unfinished"] == 0
    assert {
        name: summary[name]
        for name in [
            "passed",
            "failed",
            "errors",
            "skipped",
            "expected_failures",
            "unexpected_successes",
        ]
    } == {
        "passed": 1,
        "failed": 1,
        "errors": 2,
        "skipped": 1,
        "expected_failures": 1,
        "unexpected_successes": 1,
    }
    assert summary["subtests"] == {"passed": 1, "failed": 1, "errors": 1, "skipped": 1}
    assert [t["id"] for t in report["tests"]] == sorted(
        t["id"] for t in report["tests"]
    )
    assert all(t["duration_ms"] >= 0 for t in report["tests"])


def test_setup_teardown_cleanup_and_class_fixture_errors(suite_dir):
    directory = suite_dir("""
    import unittest
    class Setup(unittest.TestCase):
        def setUp(self): raise RuntimeError("setup")
        def test_case(self): pass
    class Teardown(unittest.TestCase):
        def tearDown(self): raise RuntimeError("teardown")
        def test_case(self): pass
    class Cleanup(unittest.TestCase):
        def test_case(self):
            def cleanup(): raise RuntimeError("cleanup")
            self.addCleanup(cleanup)
    class ClassSetup(unittest.TestCase):
        @classmethod
        def setUpClass(cls): raise RuntimeError("class setup")
        def test_one(self): pass
        def test_two(self): pass
    class ClassTeardown(unittest.TestCase):
        @classmethod
        def tearDownClass(cls): raise RuntimeError("class teardown")
        def test_case(self): pass
    class ClassSkip(unittest.TestCase):
        @classmethod
        def setUpClass(cls): raise unittest.SkipTest("class skip")
        def test_case(self): pass
    """)
    report = run_suite(directory, trust_tests=True)
    summary = report["summary"]
    assert summary["discovered"] == 7
    assert summary["executed"] == 4
    assert summary["unexecuted"] == 3
    assert summary["errors"] == 3
    assert summary["passed"] == 1
    assert summary["fixture_errors"] == 2
    assert summary["fixture_skips"] == 1
    phases = {d["phase"] for test in report["tests"] for d in test["diagnostics"]}
    assert phases == {"setup", "teardown", "cleanup"}
    assert report["status"] == "failed"


def test_module_setup_error_leaves_methods_unexecuted(suite_dir):
    directory = suite_dir("""
    import unittest
    def setUpModule(): raise RuntimeError("module setup")
    class Cases(unittest.TestCase):
        def test_case(self): pass
    """)
    report = run_suite(directory, trust_tests=True)
    assert report["summary"]["fixture_errors"] == 1
    assert report["summary"]["executed"] == 0
    assert report["summary"]["unexecuted"] == 1
    assert report["status"] == "failed"


def test_import_failure_is_a_discovered_error_placeholder(suite_dir):
    report = run_suite(
        suite_dir("raise ImportError('synthetic import failure')"), trust_tests=True
    )
    assert report["status"] == "failed"
    assert report["summary"]["discovery_errors"] == 1
    assert report["summary"]["errors"] == 1
    assert report["summary"]["discovered"] == report["summary"]["executed"] == 1
    assert report["tests"][0]["diagnostics"][0]["phase"] == "import"


def test_no_tests_is_non_success(tmp_path):
    report = run_suite(tmp_path, trust_tests=True)
    assert report["status"] == "no_tests"
    assert report["summary"]["discovered"] == report["summary"]["executed"] == 0
    assert "No unittest" in report["detail"]


def test_pattern_selection_and_no_bytecode_source_changes(suite_dir):
    directory = suite_dir(
        """
    import unittest
    class Cases(unittest.TestCase):
        def test_pass(self): pass
    """,
        name="spec_synthetic.py",
    )
    (directory / "test_excluded.py").write_text(
        "raise RuntimeError('must not execute')"
    )
    original = {p.name: p.read_bytes() for p in directory.iterdir()}
    report = run_suite(directory, trust_tests=True, pattern="spec_*.py")
    assert report["status"] == "passed"
    assert report["summary"]["executed"] == 1
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == original


def test_timeout_reports_started_unfinished_and_unexecuted(suite_dir):
    directory = suite_dir("""
    import time, unittest
    class Cases(unittest.TestCase):
        def test_a_hang(self): time.sleep(10)
        def test_b_later(self): pass
    """)
    report = run_suite(directory, trust_tests=True, timeout=1)
    assert report["status"] == "timeout"
    assert report["summary"]["discovered"] == 2
    assert report["summary"]["executed"] == 1
    assert report["summary"]["unfinished"] == 1
    assert report["summary"]["unexecuted"] == 1


def test_timeout_during_discovery_does_not_invent_counts(suite_dir):
    report = run_suite(
        suite_dir("import time; time.sleep(10)"), trust_tests=True, timeout=0.5
    )
    assert report["status"] == "timeout"
    assert report["summary"]["discovered"] is None
    assert report["summary"]["unexecuted"] is None
    assert report["summary"]["executed"] == 0


def test_abrupt_exit_preserves_partial_report(suite_dir):
    directory = suite_dir("""
    import os, unittest
    class Cases(unittest.TestCase):
        def test_a_exit(self): os._exit(7)
        def test_b_later(self): pass
    """)
    report = run_suite(directory, trust_tests=True)
    assert report["status"] == "worker_error"
    assert report["worker_exit_code"] == 7
    assert report["summary"]["unfinished"] == 1
    assert report["summary"]["unexecuted"] == 1


def test_system_exit_during_import_is_loader_error(suite_dir):
    report = run_suite(
        suite_dir("raise SystemExit('do-not-echo-this')"), trust_tests=True
    )
    assert report["status"] == "failed"
    assert report["summary"]["discovery_errors"] == 1
    assert report["tests"][0]["diagnostics"][0]["phase"] == "import"


def test_custom_loader_interrupt_is_safe_worker_error(suite_dir):
    report = run_suite(
        suite_dir(
            "def load_tests(loader, tests, pattern):\n"
            " raise KeyboardInterrupt('do-not-echo-this')\n"
        ),
        trust_tests=True,
    )
    assert report["status"] == "worker_error"
    assert "do-not-echo-this" not in report["worker_detail"]
    assert report["summary"]["discovered"] is None


def test_case_limit_preserves_discovered_count(suite_dir):
    directory = suite_dir("""
    import unittest
    class Sample(unittest.TestCase):
        def runTest(self): pass
    def load_tests(loader, tests, pattern):
        return unittest.TestSuite(Sample() for _ in range(1001))
    """)
    report = run_suite(directory, trust_tests=True)
    assert report["status"] == "limit"
    assert report["summary"]["discovered"] == report["summary"]["unexecuted"] == 1001
    assert report["summary"]["executed"] == 0


def test_report_pipe_limit_is_enforced(suite_dir, monkeypatch):
    from testkit import runner

    monkeypatch.setattr(runner, "MAX_PROTOCOL_BYTES", 1024)
    directory = suite_dir("""
    import unittest
    class Cases(unittest.TestCase):
        def test_subtests(self):
            for value in range(200):
                with self.subTest(value=value): self.assertTrue(True)
    """)
    report = run_suite(directory, trust_tests=True)
    assert report["status"] == "limit"


def test_direct_fd_noisy_output_is_bounded_sanitized_and_separate(suite_dir, capsys):
    directory = suite_dir("""
    import os, unittest
    class Cases(unittest.TestCase):
        def test_noise(self):
            os.write(1, b"\\x1b[31mRED\\x1b[0m\\x00" + b"x" * 100000)
            os.write(2, b"y" * 100000 + b"\\xff")
    """)
    assert main(["run", str(directory), "--trust-tests", "--format", "json"]) == 0
    stdout, stderr = capsys.readouterr()
    report = json.loads(stdout)
    assert report["status"] == "passed"
    for stream in ("stdout", "stderr"):
        output = report["diagnostics"][stream]
        assert output["truncated"]
        assert len(output["text"]) <= 16384 + 20
        assert output["bytes_received"] >= 100000
    assert "\x1b" not in stdout + stderr
    assert "\x00" not in stdout + stderr
    assert "Captured test stdout [truncated]" in stderr
    assert "Captured test stderr [truncated]" in stderr


def test_method_interruption_is_unfinished_not_passed(suite_dir):
    directory = suite_dir("""
    import unittest
    class Cases(unittest.TestCase):
        def test_a_interrupt(self): raise KeyboardInterrupt("synthetic interruption")
        def test_b_later(self): pass
    """)
    report = run_suite(directory, trust_tests=True)
    assert report["status"] == "worker_error"
    assert report["summary"]["executed"] == 1
    assert report["summary"]["unfinished"] == 1
    assert report["summary"]["unexecuted"] == 1
    assert report["summary"]["passed"] == 0
