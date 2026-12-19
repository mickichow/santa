"""One real maintenance task on a disposable, offline copy of Santa's history."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

from runtime.flow import run
from runtime.workshop import references
from runtime.candidate import Candidate
from runtime.workshop_demo import executable, prepare
from .run import COUNT, ROOT, counts

BASE = "a1de94b9df0c32ef88f3376455ec2e749e7d45bb"
FILE = "runtime/copy_proof.py"
REFERENCE = "docs/sleigh-ride.md"

# Execute just the pre-reviewed regular expression, never model-generated Python.
TEST = r"""
import hashlib, json, re, sys
d = json.load(sys.stdin)
checks = [("danish","outcome","Parse the new verb"),
          ("existing","preserve","Keep the original alternatives and exact diff"),
          ("invalid","proof","Reject a missing replacement")]
if d.get("op") == "catalog":
    print(json.dumps(dict(cases=[dict(id=k,criterion=c,description=v,required=True) for k,c,v in checks])))
    sys.exit(0)
a,b = [d[k]["runtime/copy_proof.py"] for k in ("before","after")]
expected = a.replace("replace|ret|skift","replace|ret|skift|ændr")
if (hashlib.sha256(a.encode()).hexdigest() != "ab6e629295d96b09a8966c5a672ace5a3715899346ea884c4710b8a5609ef6b1"
        or b != expected or a == b):
    sys.exit(1)
if "op" not in d:
    print('{"effects":[]}')
    sys.exit(0)
import ast
def parser(text):
    tree = ast.parse(text)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "correction")
    module = ast.Module(body=[fn],type_ignores=[])
    scope = {"re":re}
    exec(compile(module, "pinned-parser", "exec"),scope)
    return scope["correction"]
old,new = parser(a),parser(b)
request = 'Ændr "ABC" til "XYZ"'
expected_pair = ("ABC","XYZ",None)
original = ['Ret "ABC" til "XYZ"','Skift "ABC" til "XYZ"','Replace "ABC" with "XYZ"']
invalid = ['Ændr "ABC"', 'Ændr ABC til XYZ', 'Ændr "ABC" til', 'Ændr "ABC" til "XYZ" extra words',
           'Run "ABC" til "XYZ"', 'Ændr "ABC" "XYZ"', 'Ændr "ABC" til ""']
ok = [old(request) is None and all(new(q) == expected_pair for q in [request, request.lower().replace("abc","ABC").replace("xyz","XYZ")])
      and old(request + " i guide.md") is None
      and new(request + " i guide.md") == ("ABC","XYZ","guide.md"),
      all(old(s) == new(s) == expected_pair for s in original),
      all(old(s) is None and new(s) is None for s in invalid)]
details = ['Ran correction() before/after. Ændr "ABC" til "XYZ" goes from None to (ABC,XYZ,None). '
           'Lowercase also parses. Adding i guide.md returns None before and (ABC,XYZ,guide.md) after.',
           'Ret and Skift with til, Replace with with, all using quoted ABC and XYZ, returned (ABC,XYZ,None) on both. '
           'Exact whole-file diff against pinned source is appending |ændr only.',
           'Both parsers returned None for seven invalid requests including missing replacement, missing quotes, '
           'unknown verb, empty replacement and extra trailing words. No file writes by parser.']
rows = {k:dict(status="verified" if result else "failed",observation=detail if result else label+" failed")
        for (k,c,label),result,detail in zip(checks,ok,details)}
print(json.dumps(dict(run=d["run"],candidate=d["candidate"],observations=rows)))
"""


def exercise(opts, folder):
    args, git, send = prepare(folder, empty=True)
    subprocess.run(
        [
            "git",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.file.allow=always",
            "fetch",
            "-q",
            "--no-tags",
            str(ROOT),
            BASE,
        ],
        cwd=args["repo"],
        check=True,
    )
    git("checkout", "-q", "--detach")
    git("update-ref", "refs/heads/main", BASE)
    source = Candidate(args["repo"], args["project"], "main")
    ref = references(source, [FILE], [REFERENCE])
    wishes = folder / "wishes.txt"
    wishes.write_text(
        "W1 | In correction(), append ændr as the final verb alternative. "
        "Retain existing syntax, reject missing replacements and preserve everything else. "
        "Consult the available Sleigh Ride reference for the supported syntax.\n"
    )
    program = executable(
        folder,
        "model",
        "binary = " + repr(str(opts.codex)) + "\nlog = " + repr(str(folder / "usage")) + "\n" + COUNT,
    )
    cfg = dict(
        project=args["project"],
        branch="main",
        environment="sandbox",
        requester="editor",
        board=str(args["board"]),
        repo=str(args["repo"]),
        wishlist=str(wishes),
        files=[FILE],
        rules="Local parser maintenance only. Never change approval or delivery behavior. "
        "The pinned probe runs correction() on both revisions. Use these exact examples as proof. "
        "Ændr with quoted ABC til XYZ, with and without i guide.md. Before None, after a tuple. "
        "Ret and Skift with til and Replace with with on quoted ABC and XYZ must stay valid. "
        "Seven malformed requests including a missing replacement must stay rejected. "
        "Require the exact file diff. Do not invent other samples.",
        check=executable(folder, "syntax", TEST),
        probe=executable(folder, "examples", TEST),
        codex=program,
        model=opts.model,
        context=ref,
        specialists=["automation"],
    )
    filename = folder / "runner.json"
    filename.write_text(json.dumps(cfg))
    events = list(run(filename, execute=True))
    task = send("owner", "show", id="W1")
    if task["status"] == "ready" and task["plan"]["files"] == [FILE] and source.base == BASE:
        # A task-specific local work grant on this temporary board only. No delivery credentials.
        send(
            "owner",
            "approve",
            id="W1",
            version=task["version"],
            action="work",
            approval="trial",
            project=args["project"],
            until=(datetime.now(timezone.utc) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        events.extend(run(filename, execute=True))
    task = send("owner", "show", id="W1")
    report = task.get("review_report", {})
    assert git("rev-parse", "main") == BASE
    return dict(
        model=opts.model,
        status=task["status"],
        events=[e["status"] for e in events],
        risk=task["decision"]["risk"],
        checks=report.get("criteria"),
        specialist=report.get("specialist"),
        assessment=report.get("assessment"),
        proof=task.get("plan", {}).get("proof"),
        **counts(folder),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--model", required=True)
    options = parser.parse_args()
    start = time.monotonic()
    with TemporaryDirectory() as name:
        print(
            json.dumps(
                dict(exercise(options, Path(name).resolve()), seconds=round(time.monotonic() - start, 2))
            )
        )
