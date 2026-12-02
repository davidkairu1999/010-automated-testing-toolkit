"""Actual installed commands against small, owned synthetic unittest suites."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MIXED = """import unittest
class Demo(unittest.TestCase):
    def test_a_pass(self): self.assertEqual(2 + 2, 4)
    def test_b_fail(self): self.assertEqual(1, 2, "synthetic mismatch")
    @unittest.skip("synthetic skip")
    def test_c_skip(self): pass
    @unittest.expectedFailure
    def test_d_expected(self): self.fail("expected synthetic failure")
    def test_e_subtests(self):
        with self.subTest(value=1): self.assertTrue(True)
        with self.subTest(value=2): self.skipTest("synthetic subtest skip")
"""
PASSING = """import unittest
class Demo(unittest.TestCase):
    def test_pass(self): self.assertTrue(True)
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    parent = root / ".qa"
    parent.mkdir(exist_ok=True)
    fixtures = Path(tempfile.mkdtemp(prefix="demo-suites-", dir=parent))
    mixed = fixtures / "mixed"
    passing = fixtures / "passing"
    mixed.mkdir()
    passing.mkdir()
    (mixed / "test_demo.py").write_text(MIXED)
    (passing / "test_demo.py").write_text(PASSING)
    executable = Path(sys.executable).parent / "testkit"
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    commands = [
        ([str(executable), "run", str(mixed), "--trust-tests"], 1),
        (
            [
                sys.executable,
                "-I",
                "-m",
                "testkit",
                "run",
                str(passing),
                "--trust-tests",
                "--format",
                "json",
            ],
            0,
        ),
        ([sys.executable, "-I", "-m", "testkit", "--version"], 0),
    ]
    transcript = [
        "PROJECT 010 — ACTUAL SYNTHETIC TERMINAL DEMONSTRATION",
        "Only owned, generated unittest fixtures were executed; no external tests.",
        "Temporary fixture paths below are normalized to <synthetic-suite>.",
        "Timestamps and durations are actual observations, not benchmarks.",
        "",
    ]
    for command, expected in commands:
        console = command[0] == str(executable)
        display = ["testkit"] if console else ["python", "-I", "-m", "testkit"]
        display += command[1:] if console else command[4:]
        shown = " ".join(display).replace(str(fixtures), "<synthetic-suite>")
        result = subprocess.run(
            command, text=True, capture_output=True, timeout=15, env=env
        )
        assert result.returncode == expected, result.stderr
        assert result.stderr == "", result.stderr
        if "json" in command:
            report = json.loads(result.stdout)
            assert report["summary"]["passed"] == 1
            assert report["status"] == "passed"
        transcript.extend(
            ["$ " + shown, result.stdout.rstrip(), f"Exit: {result.returncode}", ""]
        )
    args.output.write_text("\n".join(transcript), encoding="utf-8")
    print("PASS: actual console/module executions, mixed unittest outcomes and JSON")


if __name__ == "__main__":
    main()
