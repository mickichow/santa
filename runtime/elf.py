"""Read-only local diagnostics, explicit report recovery and bounded polling."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from . import autopilot, board, flow, migrations, wishlist
from .candidate import Candidate
from .review import StaleCandidate, pin
from .rules import Invalid, require, reversible
from .sleigh import inspect, program_hashes


def private(home):
    require(os.name == "posix" and home.is_dir() and not home.is_symlink()
            and home.stat().st_uid == os.getuid() and not home.stat().st_mode & 0o077,
            "Expected a private Santa home owned by the current user")


def running(root):
    import fcntl
    lock = root / "runner.lock"
    require(not lock.is_symlink(), "Invalid runner lock")
    if not lock.exists():
        return False
    with lock.open("r") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def snapshot(root):
    database = (root / "state.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database, uri=True)) as db:
        require(db.execute("PRAGMA quick_check").fetchone() == ("ok",), "Inspect the board backup")
        return json.loads(db.execute("SELECT body FROM board WHERE id=1").fetchone()[0])


def managed(home):
    private(home)
    for name in ("runner.json", "sleigh.json", "WISHLIST.md", "board", "checkout", "board/state.sqlite3",
                 "checkout/.git", "STATUS.md", "board/status.txt", "stop", "suspended", "remaining"):
        require(not (home / name).is_symlink(), "Unexpected link at " + name)
    for name in ("runner.json", "sleigh.json", "WISHLIST.md", "board/state.sqlite3"):
        require((home / name).is_file(), "Missing " + name + ". Restore it from the private backup")
    record = json.loads((home / "sleigh.json").read_text())
    raw = json.loads((home / "runner.json").read_text())
    require(record["profile"] == raw and raw.get("markdown") is True
            and raw["board"] == str(home / "board") and raw["repo"] == str(home / "checkout")
            and raw["wishlist"] == str(home / "WISHLIST.md"), "Restore the approved profile")
    cfg = flow.profile(home / "runner.json")
    original = Path(record["original"])
    policy = record.get("autopilot")
    programs = cfg.copy()
    if "pytest_python" in record:
        require(autopilot.runtime_digest() == record["runtime"], "Review the updated test runner")
        programs["pytest_python"] = record["pytest_python"]
    if policy:
        autopilot.receipt(home, record)
        require(policy["runtime"] == autopilot.runtime_digest(), "Autopilot runtime changed. Review setup")
        if policy.get("rehearsal"):
            programs["rehearse"] = policy["rehearsal"]
        if policy.get("app"):
            programs["docker"] = policy["app"]["docker"]
    require(program_hashes(programs, original) == record["programs"],
            "A trusted program changed. Review it before setting up a new home")
    copy = Candidate(cfg["repo"], cfg["project"], cfg["branch"])
    if "proposal" in record:
        proposal = record["proposal"]
        require(copy.base == record["revision"] == proposal["revision"]
                and cfg["files"] == proposal["files"]
                and cfg["wishlist"].read_text() == "# Wish list\n\n- " + proposal["wish"] + "\n",
                "Use a new discovery proposal for a different wish or revision")
    copy.git("merge-base", "--is-ancestor", record["revision"], copy.base)
    require(all(v is not None for v in copy.read(cfg["files"], {}).values()), "Missing scoped file")
    source = inspect(original, cfg["branch"])
    if policy:
        autopilot.lineage(snapshot(cfg["board"]), record["revision"], copy)
    require(source.project == cfg["project"] and source.base == (record["revision"] if policy else copy.base),
            "Project or branch moved. Reconcile the original and private checkout")
    return cfg, copy


def recurring(tasks):
    """Count distinct wishes only. Never feed untrusted observations back as policy."""
    issues = {}
    for task in tasks:
        report = task.get("review_report", {})
        failures = task.get("repair", {}).get("findings", []) + report.get("cases", [])
        for case in failures:
            if case["status"] in ("failed", "not_checked"):
                key = (case["id"], case["criterion"], case["status"])
                issues.setdefault(key, set()).add(task["id"])
    return [dict(check=name, criterion=criterion, status=status, wishes=len(ids),
                 suggestion="Clarify the expected result or add one targeted regression check"
                 if status == "failed" else "Check the probe and available evidence")
            for (name, criterion, status), ids in sorted(issues.items()) if len(ids) > 1]


def diagnose(home, repair=False, live=False, installing=False):
    private(home)
    home = home.resolve()
    cfg, copy = managed(home)
    root = cfg["board"]
    busy = running(root)
    require(not repair or not busy, "Stop polling before repairing reports")
    state = snapshot(root)
    require(state.get("schema") in range(1, 6) and
            all(state[k] == cfg[k] for k in ("project", "branch", "environment")), "Wrong board or version")
    require(state["members"] == {v: k for k, v in flow.TEAM.items()}, "Check named workers")
    keys = {k: k for k in board.ROLES}
    keys.update({"member-" + v: "member:" + v for v in flow.TEAM.values()})
    for name, role in keys.items():
        key = root / (name + ".key")
        require(not key.is_symlink() and key.is_file() and not key.stat().st_mode & 0o077
                and state["keys"].get(board.digest(key.read_text().strip())) == role,
                "Restore the private role key for " + name)
    items = state["tasks"]
    pending = wishlist.changes(cfg["wishlist"], items, cfg["requester"], markdown=True)
    now = int(time.time())
    tasks = []
    issues = []
    if state["paused"]:
        issues.append("Board paused")
    if state.get("delivery") and not busy:
        issues.append("Inspect the pending delivery before retrying")
    for item in items.values():
        require(item["requester"] == cfg["requester"] and
                set(item.get("plan", {}).get("files", [])) <= set(cfg["files"]), "Unexpected task scope")
        if not busy and (item["status"] == "working" or state.get("offers", {}).get(item["id"], {}).get("checking")):
            issues.append("Inspect interrupted work on " + item["id"])
        if item["status"] in ("review", "verified") and item.get("source"):
            try:
                pin(copy, item)
            except (Invalid, StaleCandidate) as exc:
                issues.append(item["id"] + " requires a fresh candidate. " + str(exc))
        if item.get("merged_commit"):
            copy.git("merge-base", "--is-ancestor", item["merged_commit"], copy.base)
        tasks.append(board.view(state, item, now))
    reports = (root / "status.txt", home / "STATUS.md")
    missing = [p.name for p in reports if not p.is_file()]
    repaired = []
    if missing and repair:
        label = "snapshot"
        if reports[0].is_file():
            label = reports[0].read_text().split("\n")[0].removeprefix("Santa | ")
        wishlist.write_status(root, tasks, label, markdown=True)
        repaired = missing
    elif missing:
        issues.append("Missing status report. Run elf-check with --repair")
    active = [g["id"] for g in state["grants"].values() if not g["revoked"] and g["expires"] > now
              and ("task" not in g or items[g["task"]]["version"] == g["version"])]
    merges = {}
    for task in tasks:
        if task["status"] == "verified":
            plan = task["plan"]
            undo = "reversible" if reversible(task) else "manual recovery needed"
            merges[task["id"]] = f'{task["decision"]["risk"]} risk, {undo}. Affected files include ' + ", ".join(plan["files"])
    record = json.loads((home / "sleigh.json").read_text())
    policy = record.get("autopilot")
    migration = migrations.status(home, record)
    if migration and migration != "verified" and not installing:
        issues.append("Read back the pending migration" if migration == "pending" else "Preview and approve migration")
    require(not live or policy and (policy["mode"] == "site" or policy.get("app", {}).get("url")),
            "Use --live with a configured site or application host")
    details = {}
    if policy:
        details = dict(mode=policy["mode"], remaining=autopilot.remaining(home, policy),
                       authorized=autopilot.current(state, policy), suspended=(home / "suspended").exists(),
                       login=policy["login"], rehearsal=autopilot.receipt(home, record))
        if policy["login"] and not installing and not autopilot.installed(policy):
            issues.append("Login registration changed or missing")
        details["evidence"] = "host_report" if policy["mode"] == "kit" else "local_trial"
        details["host_tests"] = policy.get("tests", [])
        if not details["authorized"]:
            issues.append("Autopilot authority expired or revoked")
        if not details["remaining"]:
            issues.append("Autopilot action limit reached")
        if state.get("correction"):
            issues.append("Inspect the rollback and authorize correction separately")
        if "app" in policy:
            details.update(destination=policy["destination"], entry=policy["app"]["entry"],
                           routes=policy["app"]["routes"])
            app = policy["app"]
            if app.get("sqlite"):
                details["sqlite_rehearsal"] = "passed"
            if app.get("infrastructure"):
                details["infrastructure"] = {key: ("checked" if live and not state.get("delivery") else "not_checked")
                                             for key in app["infrastructure"]}
                provider = app["infrastructure"].get("provider")
                if provider:
                    details.update(provider=provider["kind"], origins=len(provider["origins"]),
                                   pipeline="managed" if "pipeline" in provider else "external",
                                   outbox=str(home / "outbox"))
        if ("site" in policy or "app" in policy) and not state.get("delivery"):
            details["serving"] = autopilot.readback(policy, copy, tasks, network=live)
            details["http"] = "passed" if live else "not_checked"
        if state.get("delivery"):
            details["pending"] = state["delivery"]["action"]
            if live:
                issues.append("Wait for the delivery reservation to clear")
    statuses = {t["id"]: t["status"] for t in tasks}
    if details.get("mode") == "stage" or details.get("destination") == "private staging":
        statuses = {key: "staged" if value == "live" else value for key, value in statuses.items()}
    return dict(status="blocked" if issues else "ready", issues=issues, repaired=repaired, migration=migration,
                project=cfg["project"], branch=cfg["branch"], revision=copy.base, running=busy,
                wishlist=str(cfg["wishlist"]), report=str(home / "STATUS.md"), pending=len(pending),
                tasks=statuses, active_grants=active, merge_risk=merges, recurring=recurring(tasks),
                attention={t["id"]: wishlist.describe(t) for t in tasks if t["decision"]["blockers"]
                           or t["status"] in ("failed", "needs_answer", "rolled_back") or t.get("review_hold")},
                delivery="configured" if "driver" in cfg else "disabled", autopilot=details or None,
                external_services=(("application_checked" if "app" in policy else "static_page_checked")
                                   if details.get("http") == "passed" else "not_checked"))


def start(home):
    result = diagnose(home)
    require(result["status"] == "ready" and not result["running"], "Check readiness and stop other runners")
    (home / "stop").unlink(missing_ok=True)
    (home / "suspended").unlink(missing_ok=True)
    if result["autopilot"]:
        result["autopilot"]["suspended"] = False
    command = [sys.executable, "-B", "-m", "runtime", "run", str(home.resolve() / "runner.json"),
               "--execute", "--interval", "5", "--steps", "100"]
    if result["autopilot"]:
        command.extend(["--deliver", flow.profile(home / "runner.json")["environment"]])
    child = subprocess.Popen(command, cwd=Path(__file__).resolve().parents[1], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env={k: v for k, v in os.environ.items() if not k.startswith("PYTHON")})
    for _ in range(100):
        if child.poll() is not None:
            raise Invalid("Polling stopped at startup. Inspect STATUS.md and run elf-check")
        if running(home / "board"):
            return result | dict(running=True, steps=100, interval=5)
        time.sleep(0.1)
    child.terminate()
    child.wait(timeout=10)
    raise Invalid("Polling did not acquire the controller lock")


def elf_check(args):
    home = args.home
    if args.resume:
        result = diagnose(home)
        policy = result["autopilot"]
        require(policy and policy["login"], "Login resume is not enabled")
        if result["running"] or result["issues"] or policy["suspended"] or (home / "stop").exists():
            return result
        profile = home / "runner.json"
        for event in flow.run(profile, execute=True, delivery=flow.profile(profile)["environment"],
                              interval=5, steps=100):
            pass
        return event
    if args.stop:
        private(home)
        require((home / "sleigh.json").is_file() and not (home / "stop").is_symlink(),
                "Expected a managed Santa home")
        if json.loads((home / "sleigh.json").read_text()).get("autopilot"):
            require(not (home / "suspended").is_symlink(), "Invalid stop flag")
            (home / "suspended").touch(exist_ok=True)
        if running(home / "board"):
            (home / "stop").touch(exist_ok=True)
            return {"status": "stop_requested"}
        return {"status": "stopped"}
    if args.start:
        return start(home)
    return diagnose(home, repair=args.repair, live=args.live)
