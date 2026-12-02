import json
import os
import unittest

from testkit.runner import assemble_report
from testkit.worker import EventWriter, ReportingResult, diagnostic, execute


def test_worker_emits_standard_unittest_events_with_injected_clock():
    events = []
    ticks = iter([0, 0.25])
    result = ReportingResult(
        lambda kind, **fields: events.append({"kind": kind, **fields}),
        lambda: next(ticks),
    )

    class Case(unittest.TestCase):
        def runTest(self):
            with self.subTest(number=1):
                self.assertTrue(True)

    Case().run(result)
    assert [event["kind"] for event in events] == ["start", "subtest", "stop"]
    assert events[-1]["duration_ms"] == 250
    assert events[-1]["outcome"] == "passed"


def test_event_writer_handles_partial_writes(monkeypatch):
    recorded = bytearray()

    def write(fd, data):
        assert fd == 123
        chunk = bytes(data[:3])
        recorded.extend(chunk)
        return len(chunk)

    monkeypatch.setattr(os, "write", write)
    EventWriter(123)("end")
    assert json.loads(recorded) == {"kind": "end"}


def test_bad_exception_string_is_safe():
    class BadMessage(Exception):
        def __str__(self):
            raise RuntimeError("do not reveal")

    result = diagnostic((BadMessage, BadMessage(), None))
    assert "unavailable" in result
    assert "do not reveal" not in result


def test_real_loader_and_result_in_process(suite_dir):
    directory = suite_dir(
        """
    import unittest
    class Cases(unittest.TestCase):
        def test_a_fail(self): self.fail("synthetic failure")
        def test_b_error(self): raise RuntimeError("synthetic error")
        @unittest.expectedFailure
        def test_c_expected(self): self.fail("expected")
        @unittest.expectedFailure
        def test_d_unexpected(self): pass
        @unittest.skip("skip")
        def test_e_skip(self): pass
        def test_f_subtests(self):
            with self.subTest(number=1): self.fail("subtest")
            with self.subTest(number=2): self.skipTest("subskip")
    """,
        name="test_unique_worker_protocol.py",
    )
    events = []
    assert (
        execute(
            directory,
            "test_*.py",
            lambda kind, **fields: events.append({"kind": kind, **fields}),
        )
        == 0
    )
    assert events[0] == {"kind": "plan", "discovered": 6, "discovery_errors": 0}
    assert events[-1] == {"kind": "end"}
    assert len([e for e in events if e["kind"] == "stop"]) == 6


def test_malformed_or_missing_worker_report_is_non_success():
    for data in [b"invalid json", b'{"kind":"unknown"}\n', b"{}\n", b"[]\n", b""]:
        captured = {
            "buffers": {
                "report": bytearray(data),
                "stdout": bytearray(),
                "stderr": bytearray(),
            },
            "totals": {"stdout": 0, "stderr": 0},
            "reason": None,
            "returncode": 0,
            "duration_ms": 1.0,
        }
        report = assemble_report(captured, "2026-12-02T12:00:00+00:00")
        assert report["status"] == "worker_error"
        assert report["summary"]["discovered"] is None
