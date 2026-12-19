"""Isolated Django regression tests and independent acceptance evidence."""

import ast
import difflib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .cases import CASES
from .offline import BASE, sandbox, suite

HEADER = """
from django.conf import settings
settings.configure(USE_I18N=False, USE_TZ=True, DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}, SECRET_KEY="synthetic")
import django
django.setup()
"""
LABELS = {
    "behavior": ("outcome", "Run the requested API examples on base and candidate"),
    "existing": ("preserve", "Run the selected upstream tests before and after the code change"),
    "regression": ("proof", "New tests fail on the original code and pass with the change"),
}


def compare(folder, case, request):
    if request["base"] != BASE or any(set(request[k]) != set(case.files) for k in ("before", "after")):
        raise ValueError("Unexpected scope")
    delta = {}
    for path in case.files:
        a, b = (request[k][path] for k in ("before", "after"))
        changes = list(difflib.unified_diff(a.splitlines(), b.splitlines(), n=0))[2:]
        delta[path] = [sum(row.startswith(sig) for row in changes) for sig in ("+", "-")]
    (folder / "diff.json").write_text(json.dumps(delta))
    for path in case.files:
        before, after = (request[k][path] for k in ("before", "after"))
        if before == after or len(after) > len(before) + 8000:
            raise ValueError("Expected a bounded change to each requested file")
        ast.parse(after)
        if path.startswith("tests/"):

            def existing(text):
                return {
                    (node.name, child.name): ast.dump(child)
                    for node in ast.parse(text).body
                    if isinstance(node, ast.ClassDef)
                    for child in node.body
                    if isinstance(child, ast.FunctionDef)
                }

            if not existing(before).items() <= existing(after).items():
                raise ValueError("Existing test changed")


def observe(folder, case, after):
    with TemporaryDirectory() as name:
        src = Path(name).resolve()
        subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "--work-tree=" + str(src),
                "restore",
                "--worktree",
                "--source=" + BASE,
                "--",
                "django",
                "tests",
            ],
            cwd=folder / "checkout",
            check=True,
            capture_output=True,
        )
        proof = src / "examples.py"
        proof.write_text(HEADER + case.check)

        def examples():
            reply = sandbox(src, ["examples.py"])
            return reply.returncode == 0

        old, n = suite(src, case.labels)
        if old or not n or examples():
            raise ValueError("Invalid baseline")
        tests = case.files[-1]
        (src / tests).write_text(after[tests])
        failed, red = suite(src, case.labels)
        (src / tests).write_bytes(
            subprocess.check_output(["git", "show", BASE + ":" + tests], cwd=folder / "checkout")
        )
        for path in case.files[:-1]:
            (src / path).write_text(after[path])
        original, m = suite(src, case.labels)
        changed = examples()
        (src / tests).write_text(after[tests])
        code, green = suite(src, case.labels)
        if None in (red, m, green):
            raise ValueError("A test invocation produced no usable counts")
        data = dict(
            baseline=n,
            existing=m,
            expanded=green,
            red=bool(failed and red > n),
            green=bool(not code and green == red and green > n),
            behavior=changed,
            stable=bool(not original and m == n),
        )
        (folder / "proof.json").write_text(json.dumps(data))
        return data


def respond(key, path, role):
    d = json.load(sys.stdin)
    folder = Path(path)
    case = CASES[key]
    if role == "probe" and d.get("op") == "catalog":
        print(
            json.dumps(
                dict(
                    cases=[
                        dict(id=k, criterion=c, description=v, required=True) for k, (c, v) in LABELS.items()
                    ]
                )
            )
        )
        return
    compare(folder, case, d)
    if role == "check":
        print('{"effects":[]}')
        return
    result = observe(folder, case, d["after"])
    rows = {}

    def row(name, passed, description):
        rows[name] = dict(
            status="verified" if passed else "failed",
            observation=("Passed. " if passed else "Failed. ") + description,
        )

    row("behavior", result["behavior"], "Base failed. Candidate tested. " + case.proof)
    row(
        "existing",
        result["stable"],
        f"Django runner. Original {result['baseline']} tests. "
        f"Same unmodified tests with candidate code {result['existing']}.",
    )
    row(
        "regression",
        result["red"] and result["green"],
        f"Expanded suite fails on base: {result['red']}. "
        f"Passes on candidate: {result['green']}. Total tests {result['expanded']}.",
    )
    print(json.dumps(dict(run=d["run"], candidate=d["candidate"], observations=rows)))


def combined(source, changes):
    """Run unchanged neighboring tests and all expanded tests on one source tree."""
    import re

    labels = [
        "forms_tests.field_tests",
        "template_tests.filter_tests",
        "utils_tests.test_duration",
        "utils_tests.test_dateparse",
        "utils_tests.test_timesince",
        "utils_tests.test_text",
        "pagination",
    ]
    with TemporaryDirectory() as name:
        src = Path(name).resolve()
        subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "--work-tree=" + str(src),
                "restore",
                "--worktree",
                "--source=" + BASE,
                "--",
                "django",
                "tests",
            ],
            cwd=source,
            check=True,
            capture_output=True,
        )

        def run():
            reply = sandbox(src, ["tests/runtests.py", "--parallel", "1", "--verbosity", "0", *labels])
            match = re.search(r"^Ran (\d+) tests? in", reply.stderr, re.M)
            skips = re.search(r"skipped=(\d+)", reply.stderr)
            if not match or reply.returncode:
                raise ValueError("Combined suite did not pass")
            return dict(ran=int(match[1]), skipped=int(skips[1]) if skips else 0)

        before = run()
        paths = set()
        for key, edits in changes.items():
            if set(edits) != set(CASES[key].files) or paths.intersection(edits):
                raise ValueError("Expected distinct complete changes")
            paths.update(edits)
            for path, body in edits.items():
                if path.startswith("django/"):
                    (src / path).write_text(body)
        preserved = run()
        if before != preserved:
            raise ValueError("Changed original suite counts")
        for key, edits in changes.items():
            for path, body in edits.items():
                if path.startswith("tests/"):
                    (src / path).write_text(body)
            proof = src / "examples.py"
            proof.write_text(HEADER + CASES[key].check)
            if sandbox(src, ["examples.py"]).returncode:
                raise ValueError("Integrated example failed")
        after = run()
        if after["ran"] < before["ran"] + len(changes) or after["skipped"] != before["skipped"]:
            raise ValueError("Missing regressions or unexpected skips")
        return dict(
            cases=sorted(changes), files=len(paths), baseline=before, original=preserved, expanded=after
        )
