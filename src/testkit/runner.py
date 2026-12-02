"""Bound worker execution and continuously drain bounded output/report pipes."""

import json
import os
import selectors
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime

from testkit.safety import (
    DEFAULT_TIMEOUT,
    MAX_PROTOCOL_BYTES,
    OUTPUT_LIMIT,
    ToolkitError,
    sanitize,
    validate_directory,
    validate_pattern,
    validate_timeout,
)

OUTCOMES = (
    "passed",
    "failed",
    "errors",
    "skipped",
    "expected_failures",
    "unexpected_successes",
)
SUBTEST_OUTCOMES = ("passed", "failed", "errors", "skipped")


def _stop_worker(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def collect_worker(directory, pattern, timeout):
    report_read, report_write = os.pipe()
    process = None
    selector = selectors.DefaultSelector()
    buffers = {"stdout": bytearray(), "stderr": bytearray(), "report": bytearray()}
    totals = dict.fromkeys(buffers, 0)
    reason = None
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-B",
                "-u",
                "-m",
                "testkit.worker",
                "--directory",
                str(directory),
                "--pattern",
                pattern,
                "--report-fd",
                str(report_write),
                "--trust-tests",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(report_write,),
            cwd=directory,
            start_new_session=True,
        )
        os.close(report_write)
        report_write = None
        for descriptor, name in [
            (process.stdout.fileno(), "stdout"),
            (process.stderr.fileno(), "stderr"),
            (report_read, "report"),
        ]:
            os.set_blocking(descriptor, False)
            selector.register(descriptor, selectors.EVENT_READ, name)
        exited_at = None
        while selector.get_map():
            now = time.monotonic()
            if process.poll() is not None:
                exited_at = now if exited_at is None else exited_at
                if now - exited_at >= 0.2:
                    break  # A descendant may hold inherited pipes; never wait forever.
            remaining = timeout - (now - started)
            if remaining <= 0:
                if process.poll() is None:
                    reason = "timeout"
                    _stop_worker(process)
                break
            for key, _ in selector.select(min(remaining, 0.05)):
                try:
                    chunk = os.read(key.fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    selector.unregister(key.fd)
                    continue
                name = key.data
                totals[name] += len(chunk)
                limit = MAX_PROTOCOL_BYTES if name == "report" else OUTPUT_LIMIT
                available = max(0, limit - len(buffers[name]))
                buffers[name].extend(chunk[:available])
                if name == "report" and totals[name] > limit:
                    reason = "limit"
                    _stop_worker(process)
                    break
            if reason == "limit":
                break
        if process.poll() is None:
            remaining = max(0.01, timeout - (time.monotonic() - started))
            try:
                process.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                reason = reason or "timeout"
                _stop_worker(process)
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            reason = reason or "worker_error"
        return {
            "buffers": buffers,
            "totals": totals,
            "reason": reason,
            "returncode": process.returncode,
            "duration_ms": round((time.monotonic() - started) * 1000, 3),
        }
    except OSError:
        raise ToolkitError(
            "Unable to launch or communicate with the test worker."
        ) from None
    finally:
        selector.close()
        os.close(report_read)
        if report_write is not None:
            os.close(report_write)
        if process is not None:
            if process.poll() is None:
                _stop_worker(process)
                process.wait(timeout=1)
            process.stdout.close()
            process.stderr.close()


def assemble_report(captured, checked_at):
    tests = []
    fixtures = []
    discovered = None
    discovery_errors = None
    finished = False
    fatal = None
    malformed = False
    try:
        lines = bytes(captured["buffers"]["report"]).splitlines()
        for raw in lines:
            message = json.loads(raw)
            kind = message["kind"]
            if kind == "plan":
                if (
                    discovered is not None
                    or type(message["discovered"]) is not int
                    or message["discovered"] < 0
                ):
                    raise ValueError
                discovered = message["discovered"]
                discovery_errors = message["discovery_errors"]
            elif kind == "start":
                if message["sequence"] != len(tests) + 1 or not isinstance(
                    message["id"], str
                ):
                    raise ValueError
                tests.append(
                    {
                        "id": sanitize(message["id"], 512),
                        "outcome": "unfinished",
                        "duration_ms": None,
                        "diagnostics": [],
                        "subtests": [],
                    }
                )
            elif kind in {"outcome", "subtest", "stop"}:
                sequence = message["sequence"]
                if type(sequence) is not int or not 1 <= sequence <= len(tests):
                    raise ValueError
                result = tests[sequence - 1]
                outcome = message["outcome"]
                if outcome not in OUTCOMES:
                    raise ValueError
                if kind == "stop":
                    result["outcome"] = outcome
                    result["duration_ms"] = message["duration_ms"]
                elif kind == "subtest":
                    if outcome not in SUBTEST_OUTCOMES:
                        raise ValueError
                    result["subtests"].append(
                        {
                            "id": sanitize(message["id"], 512),
                            "outcome": outcome,
                            "diagnostic": sanitize(message["diagnostic"])
                            if message["diagnostic"]
                            else None,
                        }
                    )
                else:
                    result["diagnostics"].append(
                        {
                            "phase": sanitize(message["phase"], 40),
                            "outcome": outcome,
                            "detail": sanitize(message["diagnostic"])
                            if message["diagnostic"]
                            else None,
                        }
                    )
            elif kind == "fixture":
                if message["outcome"] not in {"errors", "skipped"}:
                    raise ValueError
                fixtures.append(
                    {
                        "id": sanitize(message["id"], 512),
                        "outcome": message["outcome"],
                        "diagnostic": sanitize(message["diagnostic"])
                        if message["diagnostic"]
                        else None,
                    }
                )
            elif kind == "fatal":
                fatal = {
                    "category": message["category"],
                    "diagnostic": sanitize(message["diagnostic"]),
                }
            elif kind == "end":
                finished = True
            else:
                raise ValueError
    except (ValueError, TypeError, KeyError, UnicodeError):
        malformed = True
    counts = {
        outcome: sum(test["outcome"] == outcome for test in tests)
        for outcome in OUTCOMES
    }
    counts["unfinished"] = sum(test["outcome"] == "unfinished" for test in tests)
    subtests = {
        name: sum(
            subtest["outcome"] == name for test in tests for subtest in test["subtests"]
        )
        for name in SUBTEST_OUTCOMES
    }
    fixture_errors = sum(fixture["outcome"] == "errors" for fixture in fixtures)
    fixture_skips = sum(fixture["outcome"] == "skipped" for fixture in fixtures)
    status = captured["reason"]
    if status is None:
        if (
            malformed
            or captured["returncode"] != 0
            or not finished
            or discovered is None
        ):
            status = "worker_error"
        elif discovered == 0:
            status = "no_tests"
        elif (
            counts["failed"]
            or counts["errors"]
            or counts["unexpected_successes"]
            or counts["unfinished"]
            or fixture_errors
        ):
            status = "failed"
        else:
            status = "passed"
    if fatal and fatal["category"] == "limit":
        status = "limit"
    detail = {
        "timeout": "The worker exceeded the configured timeout and was terminated.",
        "limit": "The test-count or structured-report size limit was exceeded.",
        "worker_error": (
            "The worker exited unexpectedly or its report was incomplete/invalid."
        ),
        "no_tests": "No unittest test cases were discovered.",
    }.get(status)
    diagnostics = {}
    for name in ("stdout", "stderr"):
        diagnostics[name] = {
            "text": sanitize(
                bytes(captured["buffers"][name]).decode("utf-8", errors="replace"),
                OUTPUT_LIMIT,
            ),
            "bytes_received": captured["totals"][name],
            "truncated": captured["totals"][name] > OUTPUT_LIMIT,
        }
    return {
        "status": status,
        "checked_at": checked_at,
        "duration_ms": captured["duration_ms"],
        "summary": {
            "discovered": discovered,
            "executed": len(tests),
            "unexecuted": max(0, discovered - len(tests))
            if discovered is not None
            else None,
            **counts,
            "fixture_errors": fixture_errors,
            "fixture_skips": fixture_skips,
            "discovery_errors": discovery_errors,
            "subtests": subtests,
        },
        "tests": tests,
        "fixtures": fixtures,
        "diagnostics": diagnostics,
        "detail": detail,
        "worker_detail": fatal["diagnostic"] if fatal else None,
        "worker_exit_code": captured["returncode"],
    }


def run_suite(
    directory, *, trust_tests=False, pattern="test_*.py", timeout=DEFAULT_TIMEOUT
):
    if not trust_tests:
        raise ToolkitError(
            "Execution requires --trust-tests for your trusted, user-owned suite."
        )
    directory = validate_directory(directory)
    pattern = validate_pattern(pattern)
    timeout = validate_timeout(timeout)
    checked_at = datetime.now(UTC).isoformat()
    return assemble_report(collect_worker(directory, pattern, timeout), checked_at)
