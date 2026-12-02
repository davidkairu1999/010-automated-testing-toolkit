# Project 010 — Automated Testing Toolkit

`testkit` runs explicitly trusted, user-owned `unittest.TestCase` suites in a separate Python worker and produces deterministic text or JSON reports. It reports test identifiers, durations, failures, errors, skips, expected failures, unexpected successes, subtests and fixture errors.

**A subprocess is not a security sandbox.** Trusted tests execute with your privileges and can read files, use the network, change their own files or spawn processes. Only select suites you own, understand and trust. The required `--trust-tests` flag is an acknowledgment, not a security guarantee.

## Installation

Python 3.12 and macOS or Linux are supported by this MVP. Runtime dependencies are entirely standard library.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install --no-build-isolation -e .
testkit --help
python -m testkit --version
```

Development and build dependencies are pinned. No global package changes are needed. A built wheel can be installed into a clean environment with `python -m pip install path/to/project100_automated_testing_toolkit-1.0.0-py3-none-any.whl`.

## Commands

```sh
testkit run .qa/synthetic-tests --trust-tests
testkit run .qa/synthetic-tests --trust-tests --pattern 'test_*.py'
testkit run .qa/synthetic-tests --trust-tests --format json
testkit run .qa/synthetic-tests --trust-tests --timeout 5
python -m testkit run .qa/synthetic-tests --trust-tests
```

Use only a directory you have explicitly selected and inspected. Patterns are filename-only globs using letters, digits, underscore, period, hyphen, `*` and `?`, ending in `.py`. Path separators, parent traversal and bracket expressions are refused. Nested test packages follow standard unittest discovery rules, including `__init__.py` requirements.

## Results and counting

The JSON object contains `status`, `checked_at`, `duration_ms`, `summary`, `tests`, `fixtures`, bounded `diagnostics`, `detail`, `worker_detail` and `worker_exit_code`. Test records preserve unittest discovery/execution order. Identical records produce identical reports; real timestamps and durations naturally vary.

* `discovered` counts test cases in the loaded suite, including unittest import-failure placeholder cases. `discovery_errors` separately identifies those failures. If discovery never completes, discovered/unexecuted are `null`, not guessed.
* `executed` counts test methods whose `startTest` callback occurred. `unexecuted = discovered - executed`. Class/module setup failures and class skips can leave discovered methods unexecuted.
* Each executed method has exactly one final outcome: passed, failed, errors, skipped, expected_failures or unexpected_successes. A started method without a completion event is `unfinished`, for example after timeout or `os._exit`.
* Subtests have separate passed/failed/errors/skipped counters. They do not inflate the executed-method count. A method with failing/error subtests becomes failed/errors; errors take precedence if both occur. A method with only passing/skipped subtests can pass.
* Class/module fixture errors and skips have separate counters and records; they are not fabricated as executed test methods. Test-level setup, teardown and cleanup errors identify their phase in diagnostics.
* An expected failure or skip does not fail a completed run. A failure, error, unexpected success, unfinished method or fixture error does. Zero discovered tests is explicitly `no_tests`, a non-success.

Exit **0** means the run passed, **1** means a non-successful run (including timeout, empty discovery, worker failure or limits), and **2** means invalid input or missing trust acknowledgment. Help/version exit 0. JSON stdout contains only valid JSON; captured test stdout/stderr are printed separately to stderr and also retained as bounded fields inside the JSON report.

## Bounds and safety

The worker uses `sys.executable` with structured arguments, `-I`, `-B` and no shell. It does not download tests, install dependencies, rewrite source, instrument coverage or upload results. Bytecode writes are disabled for the worker. The tool itself does not modify the selected suite; trusted tests may still perform their own side effects.

The explicit directory and Python files must be user-owned. Symlinks and special entries are rejected; directory depth is capped at 8, total entries at 5000, Python files at 500 and total Python-source bytes at 5 MiB. Hidden entries and `__pycache__` are excluded from traversal. These checks reduce accidental broad selection and are not hostile-filesystem containment.

The worker timeout defaults to 30 seconds and accepts finite values from 0.1 to 300 seconds. On timeout or excessive report data the worker process group is terminated. Startup and process cleanup add a small overhead. Tests must clean up their own child processes; detached descendants are not contained by this tool.

Each stdout/stderr pipe retains at most 16 KiB and discards further bytes while continuously draining, avoiding unbounded memory and output files. Direct file-descriptor writes are handled too. Structured events use a dedicated inherited pipe, capped at 2 MiB; discovery is capped at 1000 test cases. Exceeding either limit produces a non-success. No captured-output temporary files are written.

Diagnostic text is length-limited and ANSI/control-character sanitized. The formatter does not capture traceback locals or fetch source lines, although exception messages can themselves contain source excerpts. It can still contain assertion values or sensitive test output. Review reports before sharing them. This is not secret detection or redaction. Malicious trusted code can consume resources or tamper with process state; the worker is not a sandbox or an OS resource-limit mechanism.

## Architecture and learning

`worker.py` uses `unittest.TestLoader` and a custom `TestResult` to stream events. `runner.py` manages the subprocess, bounded pipes and honest partial reports. `safety.py` validates inputs and sanitizes diagnostics. `reporting.py` and `cli.py` format results and enforce the trust gate.

See [architecture](docs/architecture.md), [learning guide](docs/learning-guide.md), [verification](docs/verification.md), [actual synthetic demo](docs/demo.txt) and [project report](docs/project-report.md).

The independent learner challenge **`--failfast`** is reserved and absent. Personal documentation review, walkthrough and independently implemented change remain pending.

## Verification

```sh
ruff check .
ruff format --check .
pytest --cov=testkit --cov-branch --cov-report=term-missing --cov-report=json --cov-report=xml
python -m pip check
pip-audit --disable-pip --no-deps -r requirements-dev.txt
python -m build --no-isolation
python scripts/verify_wheel.py
```

All development suites are synthetic and local. CI never downloads or executes remote tests. Package installation and advisory auditing require access to package infrastructure. MIT licensed.
