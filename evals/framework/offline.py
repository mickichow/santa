"""Run a pinned Django checkout in a disposable macOS sandbox. No production adapters."""

import re

from runtime.isolated import sandbox

BASE = "4f382ca672f86dd4a1e4d071c91d0caad0e124b3"


def suite(src, labels):
    result = sandbox(src, ["tests/runtests.py", "--parallel", "1", "--verbosity", "0", *labels])
    match = re.search(r"^Ran (\d+) tests? in", result.stderr, re.M)
    return result.returncode, int(match[1]) if match else None
