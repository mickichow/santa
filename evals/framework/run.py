"""Opt-in live model evaluation. Only a disposable clone can receive local work grants."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import time

from runtime.flow import run
from runtime.workshop_demo import prepare, executable
from evals.pilot.run import COUNT, counts
from .cases import CASES
from .offline import BASE

ROOT = Path(__file__).resolve().parents[2]


def checkout(opts, folder):
    args, git, send = prepare(folder, empty=True)
    git(
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.file.allow=always",
        "fetch",
        "--update-shallow",
        "-q",
        "--no-tags",
        str(opts.django.resolve()),
        BASE,
    )
    git("checkout", "-q", "--detach")
    git("update-ref", "refs/heads/main", BASE)
    assert git("rev-parse", "main") == BASE
    return args, git, send


def trial(opts, key, folder, verified):
    case = CASES[key]
    args, git, send = checkout(opts, folder)
    log = folder / "usage"
    program = executable(
        folder, "model", "binary=" + repr(str(opts.codex)) + "\nlog=" + repr(str(log)) + "\n" + COUNT
    )

    def adapter(role):
        return executable(
            folder,
            role,
            f"import sys\nsys.path.insert(0,{str(ROOT)!r})\n"
            f"from evals.framework.probe import respond\nrespond({key!r},{str(folder)!r},{role!r})",
        )

    wishes = folder / "wishes.txt"
    wishes.write_text("W1 | " + case.wish + "\n")
    profile = folder / "runner.json"
    cfg = dict(
        project=args["project"],
        branch="main",
        environment="sandbox",
        requester="editor",
        board=str(args["board"]),
        repo=str(args["repo"]),
        wishlist=str(wishes),
        files=list(case.files),
        rules="Isolated Django maintenance exercise. Include production and regression test files. "
        "Keep existing tests unchanged. The independent probe runs Django tests and these checks. "
        + case.proof,
        check=adapter("check"),
        probe=adapter("probe"),
        codex=program,
        model=opts.model,
    )
    if opts.work_set:
        from runtime.board import apply

        home = folder / "managed"

        def cli(*args):
            return json.loads(
                subprocess.check_output([sys.executable, "-B", "-m", "runtime", *args], cwd=ROOT)
            )

        setup = [
            "sleigh-ride",
            args["repo"],
            "--home",
            home,
            "--branch",
            "main",
            "--codex",
            program,
            "--model",
            opts.model,
            "--work-set",
            "--rules",
            cfg["rules"],
            "--check",
            cfg["check"],
            "--probe",
            cfg["probe"],
            "--allow-work",
            "feature",
            "1",
            "--allow-work",
            "isolated_fix",
            "1",
        ]
        for filename in case.files:
            setup.extend(["--file", filename])
        preview = cli(*setup)
        if preview.get("work_set") != sorted(case.files) or preview.get("revision") != BASE:
            raise ValueError("Unexpected setup target")
        cli(*setup, "--apply", preview["approval"])
        (home / "WISHLIST.md").write_text("- " + case.wish + "\n")
        profile = home / "runner.json"
    else:
        profile.write_text(json.dumps(cfg))
    events = []

    def advance():
        for event in run(profile, execute=True, steps=6):
            events.append(event["status"])

    def current():
        if opts.work_set:
            board = home / "board"
            return apply(board, (board / "owner.key").read_text().strip(), dict(op="list"))["tasks"][0]
        return send("owner", "show", id="W1")

    try:
        advance()
        task = current()
        if (
            not opts.work_set
            and task["status"] == "ready"
            and set(task["plan"]["files"]) == set(case.files)
            and task["plan"]["reversible"]
            and not task["plan"]["effects"]
            and task["decision"]["risk"] != "high"
            and git("rev-parse", "main") == BASE
        ):
            send(
                "owner",
                "approve",
                id="W1",
                version=task["version"],
                action="work",
                approval="trial",
                project=args["project"],
                until=(datetime.now(timezone.utc) + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
            advance()
    except ValueError as exc:
        events.append("controller_error")
        print(key, type(exc).__name__, str(exc)[:140], file=sys.stderr, flush=True)
    task = current()
    report = task.get("review_report", {})
    assert git("rev-parse", "main") == BASE
    result = dict(
        case=key,
        model=opts.model,
        status=task["status"],
        events=events,
        risk=task["decision"]["risk"],
        attempts=task["attempts"],
        planned=len(task.get("plan", {}).get("files", [])),
        changed=len(task.get("changed", [])),
        criteria=report.get("criteria"),
        reason=task.get("reason"),
        **counts(folder),
    )
    if opts.work_set:
        result["elf"] = cli("elf-check", home)["status"]
    for field in ("proof", "diff"):
        p = folder / (field + ".json")
        if p.exists():
            result[field] = json.loads(p.read_text())
    if opts.integrate and task["status"] == "verified":
        from runtime.candidate import Candidate

        copy = Candidate(home / "checkout", args["project"], "main")
        if (
            copy.base != BASE
            or task["candidate"] != report.get("candidate")
            or not result.get("proof", {}).get("green")
        ):
            raise ValueError("Cannot combine this candidate")
        verified[key] = copy.read(list(case.files), {}, revision=task["candidate"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--django", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--work-set", action="store_true", help="Use Sleigh Ride with local exact-set grants")
    parser.add_argument(
        "--integrate", action="store_true", help="Jointly test the verified candidates in a fresh copy"
    )
    parser.add_argument("--only", nargs="+", choices=list(CASES))
    parser.add_argument("--jobs", type=int, choices=[1, 2, 3, 4], default=1)
    opts = parser.parse_args()
    if sys.platform != "darwin" or sys.prefix == sys.base_prefix or not __debug__:
        parser.error("Use a dedicated macOS virtual environment with assertions enabled")
    if opts.integrate and not opts.work_set:
        parser.error("--integrate needs --work-set")
    verified = {}
    selected = opts.only or list(CASES)
    if len(set(selected)) != len(selected):
        parser.error("Duplicate request")

    def measure(key):
        with TemporaryDirectory() as name:
            start = time.monotonic()
            result = trial(opts, key, Path(name).resolve(), verified)
            print(json.dumps(dict(result, seconds=round(time.monotonic() - start, 1))), flush=True)

    with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        list(pool.map(measure, selected))
    if opts.integrate:
        if set(verified) != set(selected):
            raise SystemExit("Integration held. One or more candidates lack verification.")
        from .probe import combined

        with TemporaryDirectory() as name:
            cfg, _, _ = checkout(opts, Path(name).resolve())
            print(json.dumps({"combined": combined(cfg["repo"], verified)}))


if __name__ == "__main__":
    main()
