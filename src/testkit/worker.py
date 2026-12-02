"""Internal unittest worker. Trusted tests still run with the user's privileges."""

import argparse
import json
import os
import sys
import time
import unittest
from collections import deque
from pathlib import Path

from testkit.safety import MAX_CASES, MAX_IDENTIFIER, sanitize


class EventWriter:
    def __init__(self, descriptor):
        self.descriptor = descriptor

    def __call__(self, kind, **fields):
        encoded = (
            json.dumps({"kind": kind, **fields}, ensure_ascii=True, allow_nan=False)
            + "\n"
        ).encode()
        remaining = memoryview(encoded)
        while remaining:
            written = os.write(self.descriptor, remaining)
            remaining = remaining[written:]


def identifier(test):
    return sanitize(test.id(), MAX_IDENTIFIER)


def diagnostic(error):
    exception_type, exception, traceback = error
    try:
        message = sanitize(str(exception), 1024)
    except Exception:
        message = "[exception message unavailable]"
    frames = deque(maxlen=8)
    while traceback is not None:
        code = traceback.tb_frame.f_code
        frames.append(
            f"{Path(code.co_filename).name}:{traceback.tb_lineno} in {code.co_name}"
        )
        traceback = traceback.tb_next
    return sanitize(f"{exception_type.__name__}: {message}\n" + "\n".join(frames))


def error_phase(test, error):
    if type(test).__name__ == "_FailedTest":
        return "import"
    traceback = error[2]
    names = []
    while traceback is not None:
        names.append(traceback.tb_frame.f_code.co_name)
        traceback = traceback.tb_next
    for method, phase in [
        ("_callSetUp", "setup"),
        ("_callTearDown", "teardown"),
        ("_callCleanup", "cleanup"),
    ]:
        if method in names:
            return phase
    return "test"


class ReportingResult(unittest.TestResult):
    """Emit bounded messages rather than retaining unittest's full tracebacks."""

    def __init__(self, emit, monotonic=time.monotonic):
        super().__init__()
        self.emit = emit
        self.monotonic = monotonic
        self.current_test = None
        self.started_at = None
        self.outcomes = set()

    def startTest(self, test):
        super().startTest(test)
        self.current_test = test
        self.started_at = self.monotonic()
        self.outcomes = set()
        self.emit("start", sequence=self.testsRun, id=identifier(test))

    def _outcome(self, test, outcome, detail=None, phase="test"):
        if self.current_test is None:
            self.emit(
                "fixture",
                id=identifier(test),
                outcome=outcome,
                diagnostic=detail,
                phase="fixture",
            )
        else:
            self.outcomes.add(outcome)
            self.emit(
                "outcome",
                sequence=self.testsRun,
                outcome=outcome,
                diagnostic=detail,
                phase=phase,
            )

    def addSuccess(self, test):
        self.outcomes.add("passed")

    def addFailure(self, test, err):
        self._outcome(test, "failed", diagnostic(err), error_phase(test, err))

    def addError(self, test, err):
        self._outcome(test, "errors", diagnostic(err), error_phase(test, err))

    def addSkip(self, test, reason):
        if (
            getattr(test, "test_case", None) is self.current_test
            and self.current_test is not None
        ):
            self.emit(
                "subtest",
                sequence=self.testsRun,
                id=identifier(test),
                outcome="skipped",
                diagnostic=sanitize(reason),
            )
        else:
            self._outcome(test, "skipped", sanitize(reason))

    def addExpectedFailure(self, test, err):
        self._outcome(test, "expected_failures", diagnostic(err))

    def addUnexpectedSuccess(self, test):
        self._outcome(test, "unexpected_successes")

    def addSubTest(self, test, subtest, err):
        if err is None:
            outcome = "passed"
            detail = None
        else:
            outcome = (
                "failed" if issubclass(err[0], test.failureException) else "errors"
            )
            self.outcomes.add(outcome)
            detail = diagnostic(err)
        self.emit(
            "subtest",
            sequence=self.testsRun,
            id=identifier(subtest),
            outcome=outcome,
            diagnostic=detail,
        )

    def stopTest(self, test):
        priority = (
            "errors",
            "failed",
            "unexpected_successes",
            "expected_failures",
            "skipped",
            "passed",
        )
        outcome = next((name for name in priority if name in self.outcomes), "passed")
        # unittest calls stopTest in finally even when KeyboardInterrupt escapes.
        # No completion event means the parent honestly retains "unfinished".
        if sys.exc_info()[0] is None:
            self.emit(
                "stop",
                sequence=self.testsRun,
                outcome=outcome,
                duration_ms=round(max(0, self.monotonic() - self.started_at) * 1000, 3),
            )
        self.current_test = None
        super().stopTest(test)


def execute(directory, pattern, emit):
    loader = unittest.TestLoader()
    suite = loader.discover(
        str(directory), pattern=pattern, top_level_dir=str(directory)
    )
    discovered = suite.countTestCases()
    emit("plan", discovered=discovered, discovery_errors=len(loader.errors))
    if discovered > MAX_CASES:
        emit(
            "fatal",
            category="limit",
            diagnostic=f"Discovery exceeded {MAX_CASES} test cases.",
        )
        return 2
    result = ReportingResult(emit)
    suite.run(result)
    emit("end")
    return 0


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--pattern", required=True)
    parser.add_argument("--report-fd", type=int, required=True)
    parser.add_argument("--trust-tests", action="store_true", required=True)
    args = parser.parse_args()
    emit = EventWriter(args.report_fd)
    try:
        return execute(args.directory, args.pattern, emit)
    except BaseException as error:
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            detail = "The trusted suite interrupted or exited the worker."
        else:
            detail = diagnostic((type(error), error, error.__traceback__))
        emit("fatal", category="worker_error", diagnostic=detail)
        return 2
    finally:
        os.close(args.report_fd)


if __name__ == "__main__":
    raise SystemExit(main())
