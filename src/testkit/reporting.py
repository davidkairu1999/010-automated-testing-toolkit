"""Deterministic views; captured test output belongs to stderr, not report stdout."""

import json


def render(report, output_format):
    if output_format == "json":
        return json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
    summary = report["summary"]
    lines = [
        f"Result: {report['status'].upper()}",
        f"Checked: {report['checked_at']} | duration: {report['duration_ms']:.3f} ms",
    ]
    for test in report["tests"]:
        lines.append(f"{test['outcome'].upper()} {test['id']}")
        for diagnostic in test["diagnostics"]:
            lines.append(
                f"  {diagnostic['phase']}: "
                f"{diagnostic['detail'] or diagnostic['outcome']}"
            )
        for subtest in test["subtests"]:
            lines.append(f"  SUBTEST {subtest['outcome'].upper()} {subtest['id']}")
            if subtest["diagnostic"]:
                lines.append("    " + subtest["diagnostic"])
    for fixture in report["fixtures"]:
        lines.append(f"FIXTURE {fixture['outcome'].upper()} {fixture['id']}")
        if fixture["diagnostic"]:
            lines.append("  " + fixture["diagnostic"])
    lines.append(
        "Counts: "
        + "; ".join(
            f"{key}={value}" for key, value in summary.items() if key != "subtests"
        )
    )
    lines.append(
        "Subtests: "
        + "; ".join(f"{key}={value}" for key, value in summary["subtests"].items())
    )
    if report["detail"]:
        lines.append(report["detail"])
    if report["worker_detail"]:
        lines.append(report["worker_detail"])
    return "\n".join(lines)


def captured_output(report):
    lines = []
    for stream in ("stdout", "stderr"):
        output = report["diagnostics"][stream]
        if output["bytes_received"]:
            suffix = " [truncated]" if output["truncated"] else ""
            lines.append(f"Captured test {stream}{suffix}:\n{output['text']}")
    return "\n".join(lines)
