"""One local command per invocation, with machine-readable output."""

import argparse
import json
from pathlib import Path
import signal
import sqlite3
import sys
import time

from .board import apply, enroll, init
from . import flow, elf, migrations, sleigh
from .elves import MEMBER_ROLES
from .watch import watch
from .workshop import work
from .review import review
from .rudolph import deliver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    ride = sub.add_parser("sleigh-ride", help="Preview or set up an existing GitHub checkout")
    ride.add_argument("repo", type=Path)
    ride.add_argument("--home", type=Path, help="New private directory outside the project")
    ride.add_argument("--branch")
    ride.add_argument("--explore", metavar="WISH", help="Preview source and test discovery without running project code")
    ride.add_argument("--root", action="append", help="Limit exploration to this committed path. Repeat as needed")
    ride.add_argument("--share", metavar="CODE", help="Send this reviewed shortlist and wish to Codex for a proposal")
    ride.add_argument("--proposal", type=Path, help="Prepare one reviewed exploration result for local work")
    ride.add_argument("--pytest-python", help="Dedicated trusted macOS pytest environment for an approved proposal")
    ride.add_argument("--environment", default="sandbox")
    ride.add_argument("--requester", default="owner")
    ride.add_argument("--file", action="append", help="Approved committed path. Repeat for more")
    ride.add_argument("--rules", help="Owner decisions shared by planning, implementation and review")
    ride.add_argument("--specialist", action="append", help="Request a second assessment for a matching risk")
    ride.add_argument("--journey", type=Path, help="Trusted local browser kit for one static document")
    ride.add_argument("--context-file", action="append", help="Read-only committed reference for Workshop")
    ride.add_argument("--repair-once", action="store_true", help="Allow one bounded repair after a proved regression")
    ride.add_argument("--agents", nargs=3, metavar=("PLANNER", "AUTHOR", "REVIEWER"))
    for name in ("codex", "model", "check", "probe", "driver", "live-probe"):
        ride.add_argument("--" + name)
    ride.add_argument("--work-set", action="store_true", help="Grant local work only on the exact file set together")
    ride.add_argument("--allow-work", nargs=2, metavar=("KIND", "HOURS"), action="append", default=[],
                      help="Allow local work for this kind and duration. Repeat for more kinds")
    ride.add_argument("--watch", action="store_true", help="Start a bounded background runner on first setup")
    ride.add_argument("--autopilot", metavar="HOURS", help="Rehearse and start bounded low-risk delivery")
    ride.add_argument("--release-kind", action="append", choices=sorted(sleigh.LOW),
                      help="Allowed Autopilot release kind. Repeat for more. Defaults to copy")
    ride.add_argument("--site", nargs=2, metavar=("HTML_FILE", "URL"), help="Dedicated existing static host")
    ride.add_argument("--kit", type=Path, help="Trusted application tests and host adapters outside the project")
    ride.add_argument("--app-image", help="Generate an application kit using a local Docker image ID")
    ride.add_argument("--app-entry", help="Select a detected HTTP application entry point")
    ride.add_argument("--app-include", action="append", default=[], help="Additional read-only deployment file")
    ride.add_argument("--app-routes", nargs=2, metavar=("OUTCOME", "CONTROL"), help="Two safe GET paths")
    ride.add_argument("--app-host", nargs=2, metavar=("ROOT", "ORIGIN"), help="Existing release root and origin")
    ride.add_argument("--infrastructure", type=Path, help="Private provider and database target description")
    ride.add_argument("--app-sqlite", nargs=2, metavar=("SEED", "MIGRATION"),
                      help="Exercise two committed SQL files in disposable SQLite databases")
    ride.add_argument("--resume-on-login", action="store_true", help="Register this Autopilot for future logins")
    ride.add_argument("--apply", metavar="CODE", help="Apply this exact preview")
    migration = sub.add_parser("migrate", help="Rehearse or approve one configured, bounded database expansion")
    migration.add_argument("home", type=Path)
    modes = migration.add_mutually_exclusive_group()
    modes.add_argument("--apply", metavar="CODE", help="Approve the exact rehearsed production copy")
    modes.add_argument("--reconcile", action="store_true", help="Read back a pending migration without repeating it")
    health = sub.add_parser("elf-check", help="Inspect a private Sleigh Ride workspace")
    health.add_argument("home", type=Path)
    actions = health.add_mutually_exclusive_group()
    actions.add_argument("--repair", action="store_true", help="Regenerate missing status reports")
    actions.add_argument("--start", action="store_true", help="Start local background work and review")
    actions.add_argument("--stop", action="store_true", help="Request a stop between actions")
    actions.add_argument("--resume", action="store_true", help="Run an approved login session in the foreground")
    actions.add_argument("--live", action="store_true", help="Read back the configured site or application")
    create = sub.add_parser("init", help="Create a new private board directory")
    create.add_argument("board", type=Path)
    create.add_argument("project", help="owner/repository")
    create.add_argument("--branch", default="main")
    create.add_argument("--environment", default="production")
    create.add_argument("--repair-once", action="store_true", help="Allow a single reviewed repair")
    create.add_argument("--team", action="store_true", help="Enroll a dedicated wish list team")
    controller = sub.add_parser("run", help="Drive the full wish list from a trusted profile")
    controller.add_argument("profile", type=Path)
    controller.add_argument("--execute", action="store_true", help="Import and process wishes")
    controller.add_argument("--deliver", metavar="ENVIRONMENT", help="Enable approved deliveries")
    controller.add_argument("--draft-pr", metavar="OWNER/REPO", help="Allow publishing draft PRs")
    controller.add_argument("--steps", type=int, default=20, help="Total role actions for this invocation")
    controller.add_argument("--interval", type=int, help="Poll in the foreground every N seconds")
    call = sub.add_parser("call", help="Submit a JSON command or read it from stdin")
    call.add_argument("board", type=Path)
    call.add_argument("key_file", type=Path)
    call.add_argument("request", nargs="?")
    register = sub.add_parser("enroll", help="Enroll a named worker or Elves dispatcher")
    register.add_argument("board", type=Path)
    register.add_argument("key_file", type=Path, help="Owner credential")
    register.add_argument("role", choices=sorted(MEMBER_ROLES))
    register.add_argument("name")
    poll = sub.add_parser("watch", help="Poll the local wish list and offer work to idle members")
    poll.add_argument("board", type=Path)
    poll.add_argument("key_file", type=Path, help="Named Elves credential")
    poll.add_argument("--interval", type=int, default=10, help="Seconds between polls")
    limit = poll.add_mutually_exclusive_group()
    limit.add_argument("--once", dest="ticks", action="store_const", const=1)
    limit.add_argument("--ticks", type=int, help="Stop after this many polls")
    poll.add_argument("--dry-run", action="store_true", help="Preview only, no reservations")
    build = sub.add_parser("workshop", help="Run a named Workshop worker once or poll its inbox")
    verify = sub.add_parser("check-it-twice", help="Independently test an assigned Workshop commit")
    for worker in (build, verify):
        worker.add_argument("board", type=Path)
        worker.add_argument("key_file", type=Path)
        worker.add_argument("repo", type=Path, help="Trusted local checkout")
        worker.add_argument("--project", required=True, help="Expected owner/repository")
        adapter = worker.add_mutually_exclusive_group(required=True)
        adapter.add_argument("--codex", help="Absolute path to Codex CLI")
        adapter.add_argument("--agent", help="Absolute path to a trusted JSON agent")
        worker.add_argument("--model", help="Optional Codex model")
        worker.add_argument("--interval", type=int, help="Keep polling every N seconds")
    verify.add_argument("--probe", required=True, help="Absolute path to a trusted test adapter")
    verify.add_argument("--timeout", type=int, default=180, help="Combined reviewer and test budget")
    build.add_argument("--check", required=True, help="Absolute path to a trusted JSON check")
    build.add_argument("--timeout", type=int, default=300, help="Seconds for agent and check combined")
    build.add_argument("--attempts", type=int, default=3, help="Lifetime claim limit per wish")
    build.add_argument("--draft-pr", metavar="OWNER/REPO", help="Also push and open draft PRs here")
    release = sub.add_parser("rudolph", help="Preview or execute an authorized delivery step")
    release.add_argument("board", type=Path)
    release.add_argument("key_file", type=Path)
    release.add_argument("repo", type=Path)
    for field in ("project", "branch", "environment"):
        release.add_argument("--" + field, required=True)
    release.add_argument("--driver", help="Absolute path to the host delivery adapter")
    release.add_argument("--probe", help="Absolute path to a separate live probe")
    release.add_argument("--task", help="Limit to this task ID")
    release.add_argument("--execute", action="store_true", help="Allow authorized writes")
    release.add_argument("--interval", type=int, help="Poll every N seconds")
    release.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    try:
        if args.command in ("sleigh-ride", "elf-check", "migrate"):
            try:
                if args.command == "migrate":
                    result = migrations.run(args.home, args.apply, args.reconcile)
                    if args.apply and not result.get("reused") and not (args.home / "suspended").exists():
                        result["running"] = elf.start(args.home)["running"]
                else:
                    result = sleigh.setup(args) if args.command == "sleigh-ride" else elf.elf_check(args)
            except (ValueError, KeyError, TypeError, IndexError, OSError, sqlite3.Error) as exc:
                reason = str(exc) if isinstance(exc, sleigh.Invalid) else "Check paths, permissions and private configuration"
                result = dict(status="blocked", issues=[reason])
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return int(result["status"] == "blocked")
        if args.command == "init":
            result = init(args.board, args.project, args.branch, args.environment, repair_once=args.repair_once)
            if args.team:
                flow.setup_team(args.board)
                result["team"] = flow.TEAM
        elif args.command == "run":
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            for event in flow.run(args.profile, execute=args.execute, delivery=args.deliver,
                                  draft_pr=args.draft_pr, steps=args.steps, interval=args.interval):
                print(json.dumps(event), flush=True)
                if event["status"] in flow.HALT:
                    return 1
                if event["status"] == "limit":
                    return 2
            return 0
        elif args.command == "enroll":
            result = enroll(args.board, args.key_file.read_text().strip(), args.role, args.name)
        elif args.command in ("workshop", "check-it-twice", "rudolph"):
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            if args.interval is not None and args.interval < 1:
                raise ValueError("Poll interval must be positive")
            token = args.key_file.read_text().strip()
            if args.command == "rudolph":
                run = deliver
                options = dict(branch=args.branch, environment=args.environment, driver=args.driver,
                               probe=args.probe, task_id=args.task, execute=args.execute)
            elif args.command == "workshop":
                run = work
                options = dict(check=args.check, attempts=args.attempts, draft_pr=args.draft_pr)
            else:
                run = review
                options = dict(probe=args.probe)
            if run is not deliver:
                options.update(program=args.agent or args.codex, codex=args.codex is not None, model=args.model)
            previous = None
            while True:
                result = run(args.board, token, args.repo, project=args.project,
                             timeout=args.timeout, **options)
                if result != previous:
                    print(json.dumps(result), flush=True)
                    previous = result
                if result["status"] in ("held", "occupied", "stale", "rolled_back", "preflight_failed"):
                    return 1
                if args.interval is None:
                    if result["status"] in ("review", "blocked") and run is not work:
                        return 2
                    return int(result["status"] in ("failed", "new"))
                time.sleep(args.interval)
        elif args.command == "watch":
            for event in watch(args.board, args.key_file.read_text().strip(), interval=args.interval,
                               ticks=args.ticks, preview=args.dry_run):
                print(json.dumps(event, ensure_ascii=False), flush=True)
            return 0
        else:
            request = json.loads(args.request if args.request is not None else sys.stdin.read())
            result = apply(args.board, args.key_file.read_text(encoding="utf-8").strip(), request)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
