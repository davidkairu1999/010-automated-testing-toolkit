"""Install a built wheel and exercise it from outside the source checkout."""

import os
import subprocess
import venv
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheels = list((root / "dist").glob("*.whl"))
assert len(wheels) == 1, "Expected exactly one built wheel"
qa = root / ".qa"
qa.mkdir(exist_ok=True)
environment = qa / "wheel-env"
venv.EnvBuilder(with_pip=True, clear=True).create(environment)
python = environment / "bin/python"
external_cwd = Path(os.environ.get("RUNNER_TEMP", str(root.parent))).resolve()
assert not external_cwd.is_relative_to(root), "Run wheel checks outside checkout"
env = os.environ.copy()
env.pop("PYTHONPATH", None)
subprocess.run(
    [str(python), "-m", "pip", "install", "--no-deps", str(wheels[0])],
    check=True,
    cwd=external_cwd,
    env=env,
)
subprocess.run(
    [str(python), "-m", "pip", "check"], check=True, cwd=external_cwd, env=env
)
subprocess.run(
    [
        str(python),
        "-I",
        "-c",
        "from pathlib import Path; "
        "from importlib.metadata import requires; import sys, testkit; "
        "module = Path(testkit.__file__).resolve(); "
        "assert module.is_relative_to(Path(sys.prefix).resolve()); "
        "assert not requires('project100-automated-testing-toolkit'); "
        "print('PASS: wheel-only imports and zero runtime dependencies')",
    ],
    check=True,
    cwd=external_cwd,
    env=env,
)
subprocess.run(
    [str(python), "-I", "-m", "testkit", "--help"],
    check=True,
    cwd=external_cwd,
    env=env,
)
subprocess.run(
    [
        str(python),
        "-I",
        str(root / "scripts" / "demo.py"),
        "--output",
        str(qa / "wheel-demo.txt"),
    ],
    check=True,
    cwd=external_cwd,
    env=env,
)
print("PASS: clean wheel outside checkout, both entry points and synthetic suites")
