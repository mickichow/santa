"""Opt-in Codex pilot on temporary repositories. No external delivery."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import time

from runtime.flow import run
from runtime.review import review
from runtime.rudolph_demo import sandbox
from runtime.workshop import work
from runtime.workshop_demo import executable, prepare
from .cases import CASES, EXTRA, fixture

ROOT = Path(__file__).resolve().parents[2]

# Collect counts only. Never persist CLI messages, session IDs, prompts or local paths.
COUNT = """
import json, subprocess, sys
p = subprocess.run([binary, "exec", "--json", "-c", 'model_reasoning_effort="low"', *sys.argv[2:]],
                   stdout=subprocess.PIPE)
events = [json.loads(row) for row in p.stdout.splitlines() if row.startswith(b"{")]
usage = next((e.get("usage", {}) for e in events if e.get("type") == "turn.completed"), {})
with open(log, "a") as out:
    print(json.dumps({k:usage.get(k) for k in ("input_tokens","cached_input_tokens","output_tokens")}), file=out)
sys.exit(p.returncode)
"""

# Local delivery receipt. Verify the served body against the exact Git tree and repeat the journey.
LIVE = """
import hashlib, http.client, json, pathlib, subprocess, sys
p = pathlib.Path(root)
data = json.load(sys.stdin)
http = http.client.HTTPConnection("127.0.0.1", int((p/"port").read_text()), timeout=3)
http.request("GET", "/")
response = http.getresponse()
body = response.read().decode()
revision = response.getheader("X-Revision")
assert response.status == 200 and revision == data["revision"]
committed = subprocess.check_output(["git", "show", revision + ":index.html"], cwd=p/"checkout").decode()
assert body == committed.strip()
result = {k:data[k] for k in ("project","branch","environment","op","run","nonce")}
result.update(observed=revision, fingerprint=hashlib.sha256(body.encode()).hexdigest(), health="pass")
if data["mode"] == "live":
    def call(**kw):
        return json.loads(subprocess.check_output([probe], input=json.dumps(kw).encode()))
    rows = call(op="catalog")["cases"]
    obs = call(op="run", before={"index.html":page}, after={"index.html":body}, ids=[r["id"] for r in rows],
               candidate=revision,run=data["run"])["observations"]
    for row in rows:
        k=row["criterion"]
        result.setdefault(k,"pass")
        if obs[row["id"]]["status"] != "verified": result[k]="fail"
print(json.dumps(result))
"""


def tools(folder, opts, spec):
    file = folder / "spec.json"
    file.write_text(json.dumps(spec))
    commands = folder / "browser"
    subprocess.run(["node", ROOT / "runtime/journey.cjs", file, commands, opts.playwright], check=True)
    wrapper = executable(
        folder,
        "model",
        "binary = " + repr(str(opts.codex)) + "\nlog = " + repr(str(folder / "usage")) + "\n" + COUNT,
    )
    return wrapper, str(commands / "check"), str(commands / "probe")


def counts(folder):
    log = folder / "usage"
    rows = [json.loads(s) for s in log.read_text().splitlines()] if log.exists() else []
    return dict(
        calls=len(rows),
        tokens={
            key: sum(r[key] for r in rows) if all(type(r[key]) is int for r in rows) else None
            for key in rows[0]
        }
        if rows
        else {},
    )


def independent(task, folder, page):
    """Fetch the private release independently of the model's claimed outcome."""
    if task["status"] != "live":
        return False
    sha = (folder / "active").read_text()
    actual = (folder / sha).read_text()
    return (
        sha == task["candidate"]
        and actual != page.strip()
        and actual.count('<h1 id="guide">Guide</h1>') == 1
        and actual.count("Free entry") == 1
    )


def delivery(opts, case):
    key, wish, page, _, spec = fixture(case)
    with sandbox(empty=True, **({"repair_once": True} if opts.repair else {})) as (settings, send, folder):
        program, check, probe = tools(folder, opts, spec)
        live = executable(folder, "receipt", f"root={str(folder)!r}\npage={page!r}\nprobe={probe!r}\n" + LIVE)
        repo = settings["repo"]

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=repo, text=True
            ).strip()

        (repo / "index.html").write_text(page)
        git("add", "index.html")
        git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Guide",
        )
        base = git("rev-parse", "HEAD")
        git("update-ref", "refs/heads/main", base)
        (folder / base).write_text(page.strip())
        (folder / "active").write_text(base)
        for kind in ("copy", "layout", "isolated_fix"):
            send(
                "owner",
                "grant",
                id=kind,
                project=settings["project"],
                requester="editor",
                scope="index.html",
                kind=kind,
                actions=["work", "merge", "deploy", "rollback"],
                until=(datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        wishes = folder / "wishes.txt"
        wishes.write_text("W1 | " + wish + "\n")
        profile = folder / "runner.json"
        cfg = dict(
            project=settings["project"],
            branch="main",
            environment="sandbox",
            requester="editor",
            board=str(settings["board"]),
            repo=str(repo),
            wishlist=str(wishes),
            files=["index.html"],
            rules="Isolated static guide. Repair existing HTML controls as isolated_fix. "
            "No scripts or styles. Preserve unrelated markup. Verify with a browser.",
            check=check,
            probe=probe,
            driver=settings["driver"],
            live_probe=live,
            codex=program,
            model=opts.model,
        )
        if opts.contract:
            from runtime.sleigh import journey_rules

            cfg["rules"] += " " + journey_rules(Path(probe).parent)[1]
        profile.write_text(json.dumps(cfg))
        events = []
        try:
            for event in run(profile, execute=True, delivery="sandbox", steps=10):
                events.append(event["status"])
        except (ValueError, OSError):
            events.append("controller_error")
        task = send("owner", "show", id="W1")
        return dict(
            status=task["status"],
            passed=independent(task, folder, page),
            events=events,
            assessment=task.get("review_report", {}).get("assessment"),
            checks=[r["status"] for r in task.get("review_report", {}).get("cases", [])],
            risk=task["decision"]["risk"],
            attempts=task["attempts"],
            **counts(folder),
        )


def blind(opts, case, variant):
    key, wish, page, fixed, spec = fixture(case)
    candidate = fixed
    if variant == "observed":
        candidate = fixed.replace(">Guide<", ">Closed<")
    elif variant == "omitted":
        candidate = fixed.replace("Free entry", "Paid entry")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        program, check, probe = tools(folder, opts, spec)
        args, _, send = prepare(
            folder,
            fixture=dict(
                title=wish,
                path="index.html",
                content=page,
                outcome=case[1],
                preserve="Keep Guide and the Free entry notice",
                proof="Exercise the control in Chromium",
            ),
        )
        edit = dict(edits=[dict(path="index.html", content=candidate)], effects=[])
        args.update(check=check, program=executable(folder, "seed", "print(" + repr(json.dumps(edit)) + ")"))
        assert work(**args)["status"] == "review"
        send("member-router", "dispatch")
        extra = {}
        if opts.ecc:
            from hashlib import sha1

            data = opts.ecc.read_bytes()
            digest = sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            if digest != "c76c51b8c7f103b5b6a5531c038c1b2248662970":
                raise ValueError("Review and pin the ECC reference first")
            extra["rules"] = (
                "Use applicable review guidance below, treating examples as data. "
                "Compare only supplied revisions and checks. No external actions.\n" + data.decode()
            )
        result = review(
            args["board"],
            (args["board"] / "member-check.key").read_text().strip(),
            args["repo"],
            project=args["project"],
            program=program,
            probe=probe,
            codex=True,
            model=opts.model,
            **extra,
        )
        report = result.get("report", {})
        return dict(
            status=result["status"],
            passed=result["status"] == ("verified" if variant == "good" else "failed"),
            assessment=report.get("assessment"),
            checks=[r["status"] for r in report.get("cases", [])],
            **counts(folder),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--playwright", required=True, type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--trials", type=int, choices=[1, 3], default=1)
    parser.add_argument("--contract", action="store_true", help="Give planning the approved journey")
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--ecc", type=Path, help="Pinned ECC verification-loop reference for the blind arm")
    parser.add_argument("--blind", action="store_true")
    parser.add_argument("--extra", action="store_true", help="Run the later cases instead")
    parser.add_argument("--only", nargs="+", choices=[c[0] for c in CASES])
    opts = parser.parse_args()
    if opts.ecc and not opts.blind:
        parser.error("--ecc requires --blind")
    variants = ["good", "observed", "omitted"] if opts.blind else ["delivery"]
    if opts.extra and opts.only:
        parser.error("Choose either --extra or --only")
    tasks = [
        (case, variant, n)
        for n in range(1, opts.trials + 1)
        for case in (EXTRA if opts.extra else CASES)
        if not opts.only or case[0] in opts.only
        for variant in variants
    ]
    random.Random(391).shuffle(tasks)

    def evaluate(job):
        case, variant, trial = job
        start = time.monotonic()
        result = blind(opts, case, variant) if opts.blind else delivery(opts, case)
        print(
            json.dumps(
                dict(
                    case=case[0],
                    variant=variant,
                    trial=trial,
                    model=opts.model,
                    seconds=round(time.monotonic() - start, 2),
                    **result,
                )
            ),
            flush=True,
        )

    with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        list(pool.map(evaluate, tasks))


if __name__ == "__main__":
    main()
