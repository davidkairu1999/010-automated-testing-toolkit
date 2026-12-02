import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testkit.cli import main
from testkit.reporting import captured_output, render
from testkit.runner import run_suite
from testkit.safety import (
    ToolkitError,
    sanitize,
    validate_directory,
    validate_pattern,
    validate_timeout,
)


def test_missing_trust_never_imports_selected_test(suite_dir, capsys):
    directory = suite_dir("raise RuntimeError('must never execute')")
    with pytest.raises(ToolkitError, match="trust-tests"):
        run_suite(directory)
    assert main(["run", str(directory)]) == 2
    out, error = capsys.readouterr()
    assert out == ""
    assert "trust-tests" in error
    assert "must never execute" not in error


@pytest.mark.parametrize(
    "pattern",
    [
        "../*.py",
        "tests/*.py",
        "test_[ab].py",
        "test_*.txt",
        "",
        "a" * 101 + ".py",
        "test_\n*.py",
        "test_\\*.py",
    ],
)
def test_bad_patterns(pattern):
    with pytest.raises(ToolkitError):
        validate_pattern(pattern)


@pytest.mark.parametrize("pattern", ["test_*.py", "spec_?.py", "one_test.py", "*.py"])
def test_allowed_patterns(pattern):
    assert validate_pattern(pattern) == pattern


@pytest.mark.parametrize(
    "timeout", [0, 0.09, 301, math.nan, math.inf, True, None, "5", 10**1000]
)
def test_bad_timeouts(timeout):
    with pytest.raises(ToolkitError):
        validate_timeout(timeout)


def test_timeout_bounds():
    assert validate_timeout(0.1) == 0.1
    assert validate_timeout(300) == 300.0


def test_directory_path_safety(tmp_path):
    with pytest.raises(ToolkitError):
        validate_directory(tmp_path / "absent")
    with pytest.raises(ToolkitError):
        validate_directory(tmp_path / "..")
    with pytest.raises(ToolkitError):
        validate_directory(Path("/"))
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ToolkitError, match="symlinks"):
        validate_directory(link)
    link.unlink()
    file_link = target / "test_link.py"
    file_link.symlink_to(tmp_path / "absent.py")
    with pytest.raises(ToolkitError, match="symlinks"):
        validate_directory(target)
    file_link.unlink()
    fifo = target / "fifo"
    os.mkfifo(fifo)
    with pytest.raises(ToolkitError, match="nonregular"):
        validate_directory(target)


def test_source_size_and_depth_bounds(tmp_path):
    big = tmp_path / "test_big.py"
    big.write_bytes(b" " * (5 * 1024 * 1024 + 1))
    with pytest.raises(ToolkitError, match="5 MiB"):
        validate_directory(tmp_path)
    big.unlink()
    directory = tmp_path
    for index in range(9):
        directory /= str(index)
        directory.mkdir()
    with pytest.raises(ToolkitError, match="8 directory"):
        validate_directory(tmp_path)


def test_terminal_sanitization_is_bounded():
    text = sanitize("\x1b[31mred\x1b[0m\x00\r\n\t\u202e" + "x" * 3000)
    assert "\x1b" not in text and "\x00" not in text and "\u202e" not in text
    assert "\n\t" in text
    assert len(text) <= 2070
    assert text.endswith("[truncated]")


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["run"],
        ["run", "x", "--trust-tests", "--failfast"],
        ["run", "x", "--timeout", "private-invalid-value"],
    ],
)
def test_invalid_usage_and_reserved_flag(args, capsys):
    with pytest.raises(SystemExit) as result:
        main(args)
    assert result.value.code == 2
    out, error = capsys.readouterr()
    assert out == ""
    assert "private-invalid-value" not in error


def test_cli_reports_exit_codes_and_deterministic_format(suite_dir, capsys):
    directory = suite_dir("""
    import unittest
    class Cases(unittest.TestCase):
        def test_ok(self): pass
    """)
    assert main(["run", str(directory), "--trust-tests", "--format", "json"]) == 0
    stdout, stderr = capsys.readouterr()
    assert stderr == ""
    report = json.loads(stdout)
    assert render(report, "json") == render(report, "json")
    assert render(report, "text") == render(report, "text")
    assert "PASSED test_synthetic.Cases.test_ok" in render(report, "text")
    assert captured_output(report) == ""
    directory.joinpath("test_synthetic.py").write_text(
        "import unittest\nclass Cases(unittest.TestCase):\n"
        " def test_fail(self): self.fail('synthetic')\n"
    )
    assert main(["run", str(directory), "--trust-tests"]) == 1
    assert "FAILED" in capsys.readouterr().out
    assert (
        main(["run", str(directory), "--trust-tests", "--pattern", "absent*.py"]) == 1
    )
    assert "NO_TESTS" in capsys.readouterr().out


def test_installed_console_and_module_entry_points(suite_dir):
    directory = suite_dir(
        "import unittest\nclass Cases(unittest.TestCase):\n def test_ok(self): pass\n"
    )
    console = Path(sys.executable).parent / "testkit"
    for command in [[str(console)], [sys.executable, "-I", "-m", "testkit"]]:
        run = subprocess.run(
            [*command, "run", str(directory), "--trust-tests", "--format", "json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert run.returncode == 0
        assert run.stderr == ""
        assert json.loads(run.stdout)["summary"]["passed"] == 1
        version = subprocess.run(
            [*command, "--version"], capture_output=True, text=True, timeout=10
        )
        assert version.returncode == 0
        assert version.stdout == "testkit 1.0.0\n"
