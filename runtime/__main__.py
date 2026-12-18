"""One local command per invocation, with machine-readable output."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .board import apply, enroll, init
from .elves import MEMBER_ROLES
from .watch import watch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("init", help="Create a new private board directory")
    create.add_argument("board", type=Path)
    create.add_argument("project", help="owner/repository")
    create.add_argument("--branch", default="main")
    create.add_argument("--environment", default="production")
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
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = init(args.board, args.project, args.branch, args.environment)
        elif args.command == "enroll":
            result = enroll(args.board, args.key_file.read_text().strip(), args.role, args.name)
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
