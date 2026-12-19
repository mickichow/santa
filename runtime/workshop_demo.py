"""Run an isolated coding exercise. The default agent is a deterministic stand-in."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .board import apply, enroll, init
from .workshop import work


AGENT = '''
import json, sys
source = json.load(sys.stdin)["before"]["labels.py"]
print(json.dumps({"edits": [{"path": "labels.py", "content": source.replace("itemss", "items")}],
                  "effects": []}))
'''

CHECK = '''
import json, sys
data = json.load(sys.stdin)
before = data["before"]["labels.py"]
after = data["after"]["labels.py"]
if "itemss" not in before or after != before.replace("itemss", "items"):
    sys.exit(1)
print(json.dumps({"effects": []}))
'''


def executable(folder, name, source):
    path = folder / name
    path.write_text("#!" + sys.executable + "\n" + source)
    path.chmod(0o700)
    return str(path)


def prepare(folder, *, fixture=None, empty=False, repair_once=False):
    repo, board = folder / "checkout", folder / "board"
    repo.mkdir()
    project = "demo/atlas"

    def git(*args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=repo, text=True).strip()

    def key(name):
        return (board / (name + ".key")).read_text().strip()

    def send(actor, op, **fields):
        return apply(board, key(actor), dict(op=op, **fields))

    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", "https://github.com/" + project + ".git")
    fixture = fixture or dict(path="labels.py", title="Fix the plural label",
                              content='def label(n):\n    return "1 item" if n == 1 else f"{n} itemss"\n',
                              outcome="Correct itemss to items only", preserve="Keep 1 item and all formatting",
                              proof="Check labels for 0, 1 and 2")
    path = fixture["path"]
    (repo / path).write_text(fixture["content"])
    git("add", path)
    git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
        "commit", "-qm", "Start")
    init(board, project, environment="sandbox", repair_once=repair_once)
    if empty:
        from .flow import setup_team
        setup_team(board)
        return dict(board=board, project=project, repo=repo), git, send
    for role, name in (("elves", "router"), ("workshop", "north"), ("reviewer", "check")):
        enroll(board, key("owner"), role, name)
    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    send("owner", "grant", id="labels", project=project, requester="editor", scope=path,
         actions=["work"], kind="isolated_fix", until=expiry.strftime("%Y-%m-%dT%H:%M:%SZ"))
    send("wish", "add", id="W1", title=fixture["title"], requester="editor")
    send("owner", "plan", id="W1", version=1, files=[path], effects=[], depends_on=[],
         kind="isolated_fix", isolated=True, reversible=True, outcome=fixture["outcome"],
         preserve=fixture["preserve"], proof=fixture["proof"])
    send("member-router", "dispatch")
    settings = dict(board=board, token=key("member-north"), repo=repo, project=project,
                    program=executable(folder, "agent", AGENT), check=executable(folder, "check", CHECK))
    return settings, git, send


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", help="Opt in to one actual Codex session with fictional code")
    parser.add_argument("--model")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        settings, git, send = prepare(Path(tmp).resolve())
        if args.codex:
            settings.update(program=args.codex, codex=True, model=args.model)
        result = work(**settings)
        print(json.dumps(result))
        if result["status"] != "review":
            return 1
        print(git("diff", "main", result["candidate"]))
        print("Review offer", send("member-router", "dispatch")["created"][0]["worker"])
        return 0


if __name__ == "__main__":
    sys.exit(main())
