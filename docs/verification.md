# Verification — Project 010

Verified on **2026-12-02**, using Python 3.12.2 and a project-local virtual environment. The results below were actually observed locally. Publication ownership, the exact released commit and its matching GitHub Actions run require separate release-coordinator verification.

| Check | Observed result |
| --- | --- |
| Ruff lint | PASS — `ruff check .` |
| Ruff formatting | PASS — `ruff format --check .` |
| Automated tests | PASS — **52 tests** |
| Statement coverage | **372 / 433, 85.91%** |
| Branch coverage | **126 / 160, 78.75%** |
| Combined coverage | **498 / 593, 83.98%** |
| Dependency consistency | PASS — no broken requirements |
| Vulnerability audit | PASS — **0 known vulnerabilities across 39 pinned development dependencies** |
| Source distribution | PASS — `project100_automated_testing_toolkit-1.0.0.tar.gz` |
| Wheel | PASS — `project100_automated_testing_toolkit-1.0.0-py3-none-any.whl` |
| Clean wheel verification | PASS — installed package only, no runtime dependencies, both entry points and synthetic suites |
| Actual synthetic demonstration | PASS — installed console/module output in `docs/demo.txt` |
| External test suites | Not downloaded or executed |

Coverage comes directly from `coverage.json`. The pytest process measures in-process paths; child worker paths and module entry points are also exercised by real subprocess tests but are **not** silently added to that coverage measurement. The toolkit itself does not instrument the user's selected tests. No arbitrary coverage target or invented test count was used.

## Reproduce

Create and activate `.venv`, install `requirements-dev.txt`, then install the project with `python -m pip install --no-build-isolation -e .`.

```sh
ruff check .
ruff format --check .
pytest -q --cov=testkit --cov-branch --cov-report=term-missing --cov-report=json --cov-report=xml
python -m pip check
pip-audit --disable-pip --no-deps -r requirements-dev.txt
python -m build --no-isolation
python scripts/verify_wheel.py
```

Pytest creates its own top-level `.pytest-tmp` directory, so a fresh checkout does not depend on an existing ignored `.qa` parent. The development dependency file pins the full dependency set. The `--no-deps` audit checks those explicitly listed versions without resolving another dependency graph. Audit results describe known advisories at that time, not future vulnerability absence.

## Test evidence

Synthetic unittest fixtures exercised passing methods, assertion failures, errors, skips, expected failures, unexpected successes, and passing/failing/error/skipped subtests. Separate fixtures exercised test setup/teardown/cleanup errors, class setup/teardown errors, class skips and module setup errors.

Import failures are represented as unittest error placeholders and counted separately through `discovery_errors`. Empty discovery returns `no_tests`. Pattern selection excludes unmatched files. Trust-gate tests prove execution does not start without acknowledgment. Directory tests cover symlinks, special entries, source-size/depth limits and malformed patterns/timeouts.

Actual worker tests cover a timeout during a method, timeout during discovery, abrupt `os._exit`, custom-loader interruption and KeyboardInterrupt during a method. The interruption regression verifies that a started method remains unfinished rather than being falsely counted as passed through unittest's final `stopTest` callback.

A direct file-descriptor noise fixture writes over 100,000 bytes to each standard stream. The report retains bounded prefixes, records truncation, sanitizes unsafe controls and keeps JSON stdout parseable. A reduced injected report-byte cap verifies that oversized event streams stop safely. Protocol tests cover malformed/missing data and partial writes. A deterministic result test injects the monotonic clock.

Text/JSON rendering, process exit codes, reserved-flag rejection, no automatic bytecode/source changes, and installed console/module entry points were verified. All development suites were generated from synthetic code under the authorized project scratch directory.

## Clean installation and demonstration

The verifier creates `.qa/wheel-env`, installs only the built wheel with `--no-deps`, checks package imports are located inside that environment and verifies there are no runtime dependencies. Commands run from outside the checkout: the Project100 parent directory locally and `RUNNER_TEMP` in GitHub Actions. Python uses `-I`; `PYTHONPATH` is removed from verification subprocess environments. Generated local fixtures and transcripts remain inside this project's `.qa` directory.

The installed commands execute a small mixed-outcome suite and a passing JSON suite. Expected failure outcomes in the synthetic demo are deliberate fixtures, not failing quality checks. `docs/demo.txt` contains the actual observed output with only temporary fixture paths normalized to `<synthetic-suite>` in displayed commands. Durations and UTC timestamps are real observations, not benchmarks.

Ignored local evidence is stored in `.qa/evidence.json`, `.qa/audit.json`, `.qa/build.log` and `.qa/wheel-verification.log`. CI uploads coverage files, built distributions and the installed-wheel transcript.

## Limits of verification

The test suite does not prove the tool is a sandbox, establish that selected third-party code is safe, measure production throughput or guarantee detached-child containment. POSIX process-group behavior is used on macOS/Linux. Public release, portfolio deployment and master-index synchronization are recorded by the batch coordinator. Personal learning completion remains pending.
