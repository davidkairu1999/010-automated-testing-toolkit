"""Explicit trust gate and predictable command-line exit codes."""

import argparse
import sys

from testkit import __version__
from testkit.reporting import captured_output, render
from testkit.runner import run_suite
from testkit.safety import DEFAULT_TIMEOUT, ToolkitError


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "testkit: Invalid command usage; use --help for syntax.\n")


def parser():
    command = SafeParser(
        prog="testkit",
        description="Run explicitly trusted unittest suites in a bounded worker.",
    )
    command.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = command.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Discover and run user-owned trusted tests")
    run.add_argument("directory")
    run.add_argument(
        "--trust-tests",
        action="store_true",
        help="Acknowledge execution with your user privileges",
    )
    run.add_argument(
        "--pattern", default="test_*.py", help="Safe filename glob (default: test_*.py)"
    )
    run.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Worker timeout 0.1–300 seconds (default: 30)",
    )
    run.add_argument("--format", choices=("text", "json"), default="text")
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        report = run_suite(
            args.directory,
            trust_tests=args.trust_tests,
            pattern=args.pattern,
            timeout=args.timeout,
        )
    except ToolkitError as error:
        print(f"testkit: {error}", file=sys.stderr)
        return 2
    print(render(report, args.format))
    output = captured_output(report)
    if output:
        print(output, file=sys.stderr)
    return 0 if report["status"] == "passed" else 1
