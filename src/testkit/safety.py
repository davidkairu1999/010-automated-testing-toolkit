"""Conservative input checks and bounded terminal-safe diagnostic text."""

import math
import os
import re
import stat
from pathlib import Path

MAX_CASES = 1000
MAX_PROTOCOL_BYTES = 2 * 1024 * 1024
OUTPUT_LIMIT = 16 * 1024
MAX_DIAGNOSTIC = 2048
MAX_IDENTIFIER = 512
DEFAULT_TIMEOUT = 30.0


class ToolkitError(Exception):
    """A fixed safe input error suitable for display to the operator."""


def sanitize(value, limit=MAX_DIAGNOSTIC):
    # Slice before processing: bounded retained text even for very noisy tests.
    value = str(value)
    truncated = len(value) > limit
    value = value[:limit]
    value = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", value)
    value = "".join(c if c.isprintable() or c in "\n\t" else "?" for c in value)
    return value + ("…[truncated]" if truncated else "")


def validate_pattern(pattern):
    if (
        not isinstance(pattern, str)
        or not 1 <= len(pattern) <= 100
        or ".." in pattern
        or not re.fullmatch(r"[A-Za-z0-9_.*?-]+\.py", pattern)
    ):
        raise ToolkitError(
            "Pattern must be a safe Python filename glob, e.g. test_*.py."
        )
    return pattern


def validate_timeout(timeout):
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (float, int))
        or not 0.1 <= timeout <= 300
        or not math.isfinite(timeout)
    ):
        raise ToolkitError("Timeout must be a finite number from 0.1 to 300 seconds.")
    return float(timeout)


def validate_directory(directory):
    if os.name != "posix":
        raise ToolkitError("This MVP requires macOS or Linux for bounded worker pipes.")
    path = Path(directory)
    if ".." in path.parts:
        raise ToolkitError("Test directory must not contain parent traversal.")
    path = path.absolute()
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            current /= part
            if current.is_symlink():
                raise ToolkitError("Test directory parents must not be symlinks.")
        if not path.is_dir() or path == Path(path.anchor):
            raise ToolkitError("Select an existing explicit test directory.")
        if path.stat().st_uid != os.getuid():
            raise ToolkitError(
                "The selected test directory must be owned by this user."
            )
        count = 0
        python_files = 0
        python_bytes = 0
        pending = [(path, 0)]
        while pending:
            parent, depth = pending.pop()
            for item in parent.iterdir():
                count += 1
                if count > 5000:
                    raise ToolkitError("Test tree exceeds 5000 entries.")
                info = item.lstat()
                if stat.S_ISLNK(info.st_mode):
                    raise ToolkitError("Test tree must not contain symlinks.")
                if item.name.startswith(".") or item.name == "__pycache__":
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if depth >= 8:
                        raise ToolkitError("Test tree exceeds 8 directory levels.")
                    if info.st_uid != os.getuid():
                        raise ToolkitError("Test directories must be user-owned.")
                    pending.append((item, depth + 1))
                elif not stat.S_ISREG(info.st_mode):
                    raise ToolkitError("Test tree contains a nonregular entry.")
                elif item.suffix == ".py":
                    python_files += 1
                    python_bytes += info.st_size
                    if info.st_uid != os.getuid():
                        raise ToolkitError("Python test files must be user-owned.")
                    if python_files > 500 or python_bytes > 5 * 1024 * 1024:
                        raise ToolkitError(
                            "Test tree exceeds 500 Python files "
                            "or 5 MiB of Python source."
                        )
    except OSError:
        raise ToolkitError(
            "Unable to inspect the selected test directory safely."
        ) from None
    return path
