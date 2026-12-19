"""Opt-in local test adapter for an owner-reviewed, single-wish Python proposal."""

import ast
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import agent
from .candidate import Candidate
from .explore import blobs
from .isolated import sandbox
from .rules import Invalid, require

PROOF = "test_santa_acceptance.py"
DRIVER = "santa_private_runner.py"
RUN = """
import json, os, sys
os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
import pytest
seen = {}
class Results:
    def pytest_runtest_logreport(self, report):
        if report.when == "call":
            seen[report.nodeid] = report.outcome
rc = pytest.main(["-q", "-p", "no:cacheprovider", "-p", "no:logging", "-c", "pytest.ini",
                  "--rootdir=.", *sys.argv[1:]], plugins=[Results()])
print("SANTA_RESULT", json.dumps(seen))
sys.exit(rc)
"""


def wrapper(home, python, proposal):
    require(sys.platform == "darwin", "Use a trusted external check and probe outside macOS")
    require((Path(agent.executable(python)).parent.parent / "pyvenv.cfg").is_file()
            and not any(c.isspace() for c in sys.executable), "Choose a dedicated trusted pytest virtual environment")
    require(all(p.endswith(".py") for p in proposal["files"] + proposal["tests"]), "Use Python files only")
    try:
        tree = ast.parse(proposal["pytest"])
    except SyntaxError:
        raise Invalid("Invalid acceptance module") from None
    tests = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    require(len(tests) == 2 and {t.name for t in tests} == {"test_change", "test_control"}
            and all(not t.decorator_list and any(isinstance(n, ast.Assert) for n in ast.walk(t))
                    for t in tests), "Review two plain pytest functions with assertions")
    root = Path(__file__).resolve().parents[1]
    return (f"#!{sys.executable} -I\nimport sys\nsys.path.insert(0, {str(root)!r})\n"
            f"from runtime.pytest_proof import respond\nrespond({str(home)!r}, {python!r}, {proposal!r})\n").encode()


def run(root, python, *names):
    result = sandbox(root, [DRIVER, *names], python)
    require(result.returncode in (0, 1) and "SANTA_RESULT " in result.stdout, "Test environment unavailable")
    reports = json.loads(result.stdout.rsplit("SANTA_RESULT ", 1)[1])
    require(reports and all(s in ("passed", "failed") for s in reports.values())
            and (result.returncode == 0) == all(s == "passed" for s in reports.values()),
            "Missing tests or setup failure")
    return reports


def measure(source, python, proposal, data):
    require(source.base == data["base"] == proposal["revision"]
            and set(data["after"]) == set(proposal["files"])
            and data["before"] == source.read(proposal["files"], {}), "Wrong revision or scope")
    with TemporaryDirectory() as name:
        root = Path(name).resolve()
        for filename, _, value in blobs(source, []):
            if filename.endswith(".py"):
                dest = root / filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("x") as handle:
                    handle.write(value)
        for filename, code in (("pytest.ini", "[pytest]"), (PROOF, proposal["pytest"]), (DRIVER, RUN)):
            with (root / filename).open("x") as handle:
                handle.write(code)
        baseline = run(root, python, *proposal["tests"])
        old = run(root, python, PROOF)
        require(all(v == "passed" for v in baseline.values())
                and all(any(k.startswith(p + "::") for k in baseline) for p in proposal["tests"])
                and old == {PROOF + "::test_change": "failed", PROOF + "::test_control": "passed"},
                "Existing tests or proposed baseline did not establish the contract")
        for filename, content in data["after"].items():
            require((root / filename).read_bytes() == data["before"][filename].encode(), "Scope not materialized")
            (root / filename).write_text(content)
        actual = run(root, python, *proposal["tests"])
        new = run(root, python, PROOF)
        require(actual.keys() == baseline.keys() and old.keys() == new.keys(), "Collection changed")
        return {"change": new[PROOF + "::test_change"] == "passed",
                "control": new[PROOF + "::test_control"] == "passed",
                "suite": actual == baseline}, len(baseline)


def respond(home, python, proposal):
    data = json.load(sys.stdin)
    criteria = dict(change="outcome", control="preserve", suite="proof")
    if data.get("op") == "catalog":
        labels = dict(change="Approved test_change goes from failing to passing",
                      control="Approved test_control keeps passing", suite="Same existing tests pass on both revisions")
        print(json.dumps(dict(cases=[dict(id=k, criterion=v, required=True, description=labels[k])
                                     for k, v in criteria.items()])))
        return
    source = Candidate(Path(home) / "checkout", proposal["project"], proposal["branch"])
    passed, count = measure(source, python, proposal, data)
    if "op" not in data:
        require(all(passed.values()), "Proposed change failed preflight")
        print(json.dumps(dict(effects=[])))
        return
    labels = dict(change="Approved test_change failed on base", control="Approved test_control passed on base",
                  suite=f"All {count} original tests passed on base")
    observations = {}
    for key, ok in passed.items():
        detail = labels[key] + (", passed on candidate." if ok else ", failed on candidate.")
        if key == "suite":
            detail += " Same collected IDs in " + ", ".join(proposal["tests"])
        else:
            detail += " Test body in the approved evidence ran unchanged on both snapshots."
        observations[key] = dict(status="verified" if ok else "failed", observation=detail[:240])
    print(json.dumps(dict(observations=observations, candidate=data["candidate"], run=data["run"])))
