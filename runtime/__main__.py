"""One local command per invocation, with machine-readable output."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .board import apply, init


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
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = init(args.board, args.project, args.branch, args.environment)
        else:
            request = json.loads(args.request if args.request is not None else sys.stdin.read())
            result = apply(args.board, args.key_file.read_text(encoding="utf-8").strip(), request)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
