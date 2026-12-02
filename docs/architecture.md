# Architecture — Automated Testing Toolkit

The toolkit adds an execution boundary and structured reporting around Python's standard unittest framework. It does not replace test assertions, fixture lifecycle or discovery with a new framework. Runtime dependencies are standard library only; the bounded pipe implementation targets macOS and Linux.

## Components

| Component | Responsibility |
| --- | --- |
| `safety.py` | Explicit-directory checks, safe filename patterns, finite limits and bounded terminal-safe text |
| `worker.py` | `TestLoader.discover`, a small `TestResult` extension and streaming outcome events |
| `runner.py` | Subprocess lifecycle, bounded pipe draining, timeout handling and final/partial report assembly |
| `reporting.py` | Stable text/JSON rendering and separate captured-output display |
| `cli.py` | Required trust acknowledgment, command arguments and exit codes |

The standard library supplies discovery and test execution. The result callbacks distinguish success, assertion failure, error, skip, expected failure, unexpected success and subtests. Class/module fixtures can produce errors without any individual method starting. See the official [unittest documentation](https://docs.python.org/3.12/library/unittest.html).

## Execution flow

1. Reject execution unless `--trust-tests` was explicitly supplied. Validate the selected directory, ownership, file/depth limits, filename pattern and timeout.
2. Start `sys.executable -I -B -u -m testkit.worker` using structured arguments and no shell. `-I` isolates Python startup paths/environment; `-B` prevents automatic bytecode writes; neither is a security sandbox.
3. The worker discovers a suite and sends a plan event with its discovered count and import-error count. A suite above 1000 cases stops before execution.
4. The custom result emits start, outcome, subtest, fixture and completion events. It records durations using a monotonic clock and avoids retaining unittest's full failure traceback strings.
5. The parent continuously drains three pipes: stdout, stderr and a dedicated structured-event pipe. It keeps bounded prefixes of stdout/stderr while discarding excess bytes. Report bytes have a separate hard cap.
6. The parent assembles a report from complete received events. A timeout, abrupt exit or malformed/truncated report remains a non-success with honest partial counts.

A dedicated report descriptor prevents a test's `print` or `os.write(1, ...)` from corrupting the protocol. It does not prevent deliberately malicious trusted code from discovering or modifying its own process descriptors. The toolkit's trust boundary is the operator's decision to execute the suite.

## Bounded output and subprocess management

`Popen` is used instead of an unbounded `capture_output=True` call for arbitrary selected suites. Nonblocking reads and a selector continuously drain output. Each stdout/stderr buffer retains at most 16 KiB; excess bytes are counted and discarded. Captured output is never spooled to an unbounded file. Structured events are capped at 2 MiB; exceeding that limit terminates the worker group and produces `limit`.

The process is started in a new POSIX session. On timeout or protocol-size overflow the parent terminates that process group, waits for cleanup and closes the pipes. If a descendant keeps a pipe open after the worker exits, the parent has a short bounded drain grace rather than waiting forever. Detached descendants are not contained; trusted tests must clean up their own child processes.

The default execution timeout is 30 seconds, configurable from 0.1 to 300 seconds. Process startup and cleanup can add overhead, so this is not a hard real-time deadline. Python's [subprocess documentation](https://docs.python.org/3.12/library/subprocess.html) explains process creation, pipes and timeout behavior.

## Counting semantics

`discovered` is the loaded suite's `countTestCases`, including a unittest placeholder for an import failure. It does not claim to know how many methods an unimportable module would have contained. When discovery never completes, discovered and unexecuted remain null.

`executed` counts start events. A completed method has one outcome; a started method without a completion event is unfinished. Method outcomes are mutually exclusive, using error before failure before unexpected success before expected failure before skip before pass when multiple callbacks affect one method.

Subtests have their own counters and records. They do not increase the number of executed methods. A method with an error subtest is an error; one with an assertion-failing subtest is failed; passing/skipped subtests alone do not fail the parent method.

Class/module fixture errors and skips have separate records/counters. A failed class setup can leave several discovered methods unexecuted while generating one fixture error. A class skip can likewise leave methods unexecuted without failing the run. Test-level setup, teardown and cleanup errors remain method errors with a phase label.

`unexecuted` is discovered minus executed when discovery completed. A missing completion event does not reduce executed; it increases unfinished. In particular, unittest calls `stopTest` from a `finally` block during KeyboardInterrupt. The result suppresses a completion event while an exception is propagating, preventing an interrupted method from being falsely counted as passed.

## Reports, privacy and determinism

Results preserve unittest's discovery/execution order. Summary keys and classification names have fixed order. Deterministic reporting means the same result records produce the same output; timestamps and measured durations naturally vary between runs.

JSON stdout is a single valid report object. Raw test stdout/stderr is never written there. The CLI sends captured, sanitized test output to stderr; JSON retains the same bounded text in explicitly named diagnostic fields. Text reports include outcome and fixture/subtest diagnostic details.

Diagnostic formatting limits lengths, removes ANSI sequences and replaces unsafe controls. It does not capture local variables or fetch source lines, but exception strings may include assertion values, source excerpts or other sensitive data. Sanitization is not secret redaction; inspect reports before sharing them.

## Failure and safety boundaries

The tool requires an explicit user-owned directory and a trust flag. It never downloads tests, installs their dependencies, modifies their source, instruments their coverage or uploads results. The worker runs with the user's privileges, inherited environment and network access. Trusted test code can still perform those actions itself; a subprocess is not a sandbox or an OS memory/CPU limit.

Directory checks reject symlinks and special entries and bound traversal to 8 levels, 5000 entries, 500 Python files and 5 MiB of Python source. They prevent accidental broad selection; they do not protect against hostile concurrent filesystem changes. The path should remain under the operator's control throughout execution.

The `--failfast` learner challenge is intentionally absent. It should eventually use unittest's stop mechanism while preserving discovered, executed, unfinished and unexecuted semantics.
