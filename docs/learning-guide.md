# Learning Guide — Project 010

Implementation is verified engineering work. Personal documentation review, a code walkthrough and an independently implemented change remain pending.

## Concepts introduced here

* **Discovery imports code.** Finding tests is not merely listing filenames: importing a selected module may execute its top-level statements. That is why the trust gate precedes discovery.
* **A runner is different from a test framework.** unittest still owns assertions, fixtures and execution. This project observes standard callbacks and adds a subprocess/reporting boundary.
* **Result counts need definitions.** A class setup error can block several methods without starting them; a method can contain multiple subtests. Counting every callback as an executed test would be misleading.
* **Output is a resource.** Reading an entire noisy child-process output into memory is unsafe even when execution has a timeout. Continuous bounded draining prevents the output itself from growing without limit.
* **Separate channels protect structure.** Raw test stdout must not mix with JSON. A dedicated event pipe remains separate even when tests write directly to file descriptors.
* **Process isolation is not a sandbox.** The worker has the same privileges as the user. Timeout and output caps are useful operational controls, not protection from untrusted code.

## Source reading order

1. `cli.py`: find the trust flag, input-error path and result exit codes.
2. `safety.py`: explain the directory, pattern, timeout and text limits.
3. `worker.py`: follow TestLoader discovery, result callbacks and the emitted event sequence for one passing test.
4. `runner.py`: locate subprocess arguments, the three bounded pipes, the timeout and partial-report assembly.
5. `reporting.py`: compare text output with the same JSON records and separate stderr diagnostics.
6. `tests/test_execution.py`: read the synthetic suites before their assertions. Trace class fixtures, subtests, timeout and abrupt exit.
7. `scripts/verify_wheel.py`: explain why wheel import checks and an outside-checkout working directory matter.

## Prediction exercises

Write the expected counts before running the corresponding synthetic fixture:

1. Two methods are discovered, but class setup raises an exception. What are discovered, executed, unexecuted and fixture_errors?
2. One method has two passing subtests and one failed subtest. How many methods executed, and which outcome does the method receive?
3. A class is intentionally skipped before any method starts. Can the completed run still pass while unexecuted is nonzero?
4. The first method is interrupted, and a second method never starts. Which counter distinguishes unfinished from unexecuted?
5. A test writes 100,000 bytes directly to stdout. How much is retained, and where does it appear in JSON mode?
6. A module sleeps during import until timeout. Why should discovered and unexecuted be null rather than zero?
7. An expected-failure test unexpectedly passes. Should the toolkit exit successfully?

## Debugging exercises

Use only the owned synthetic fixtures and keep deliberately broken variants separate from working code.

* Remove the trust flag and confirm no selected module is imported. Add a synthetic marker write at import time to demonstrate the boundary in a disposable scratch directory.
* Replace the bounded reader with an unlimited capture in a disposable copy. Explain why a timeout alone does not limit retained output; restore the bounded implementation without creating enormous files.
* Send arbitrary text to file descriptor 1 in a test and confirm that JSON stdout still parses. Identify the descriptor used for protocol events.
* Temporarily make `stopTest` always report pass when no outcome callback occurred. Use the KeyboardInterrupt regression test to explain the false completion claim.
* Trigger a setup error and a teardown error. Compare their phase labels and method durations.
* Change a fixture to sleep during import rather than during a method. Compare the available discovery and execution evidence after timeout.

## Interview questions

1. Why can test discovery itself have side effects?
2. What does extending TestResult provide compared with replacing unittest execution?
3. How do method counts differ from subtest and class/module fixture counts?
4. Why should unfinished methods be distinguished from unexecuted methods?
5. How can a process block when output pipes are not continuously drained?
6. Why is `shell=False` with structured arguments preferable for this worker?
7. What does `-I` isolate, and what does it not protect?
8. Which threats remain after a timeout, output cap and subprocess boundary?
9. Why can an import-failure placeholder not reveal the actual method count of an unimportable module?
10. What makes a report deterministic even though its timings vary?

## Reserved independent challenge — `--failfast`

Add an optional `--failfast` switch using unittest's existing stopping mechanism. The current release does not expose this flag.

Acceptance criteria:

* Define qualifying failures, including assertion failures, errors, unexpected successes and relevant subtest outcomes; preserve skip/expected-failure semantics.
* Stop after the first qualifying failure when requested, and preserve current behavior when omitted.
* Keep discovered, executed, unfinished and unexecuted counts truthful, including class/module setup failures and subtests.
* Maintain bounded output, protocol-size limits, timeout behavior and the explicit trust gate.
* Add focused synthetic tests that prove later methods do not execute while their unexecuted count remains visible.
* Update both report formats, exit-code documentation and a small synthetic demonstration.

Only record documentation review, personal walkthrough and an independent change after you actually complete them. Do not mark the project Completed solely because the implementation was published.
