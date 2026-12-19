"""Loopback-only release exercise. Uses temporary Git refs, files and a local HTTP server."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread


LOOPBACK = "127.0.0.1"


def adapter(directory, role, local=False):
    """Fixed test target. No address or command comes from issue content."""
    folder = Path(directory)
    request = json.load(sys.stdin)
    response = {k: request[k] for k in ("project", "branch", "environment", "op", "run", "nonce")}
    op = request["op"]
    active = folder / "active"
    cache = folder / "cache"

    def git(*args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=folder / ("checkout" if local else "target.git"), text=True).strip()

    if role == "probe":
        if op != "observe":
            sys.exit(1)
        client = HTTPConnection(LOOPBACK, int((folder / "port").read_text()), timeout=3)
        client.request("GET", "/")
        reply = client.getresponse()
        body = reply.read().decode()
        response.update(observed=reply.getheader("X-Revision"), fingerprint=sha256(body.encode()).hexdigest(),
                        health="pass" if reply.status == 200 and body else "fail",
                        outcome="pass" if ">Help<" in body else "fail",
                        preserve="pass" if 'href="#help"' in body else "fail",
                        proof="pass" if 'id="help"' in body else "fail")
        client.close()
    else:
        branch = "refs/heads/" + request["source"]["branch"]
        candidate = git("rev-parse", branch)
        head = git("rev-parse", "refs/heads/main")
        previous = active.read_text()
        if op == "inspect":
            response.update(head=head, tree=git("rev-parse", head + "^{tree}"), active=previous,
                            candidate=candidate, ready=True)
        elif op == "merge":
            if candidate != request["candidate"] or git("rev-parse", candidate + "^") != head:
                sys.exit(1)
            git("update-ref", "refs/heads/main", candidate, request["expected"])
            response.update(revision=candidate)
        elif op in ("deploy", "rollback"):
            if head != request["head"] or previous != request["expected"]:
                sys.exit(1)
            revision = request["revision"]
            content = git("show", revision + ":index.html")
            if op == "deploy" and (folder / "fault").exists():
                content = content.replace("#help", "#home")
            (folder / revision).write_text(content)
            tmp = folder / "next"
            tmp.write_text(revision)
            tmp.replace(active)
            cache.unlink(missing_ok=True)
            response.update(revision=revision, cache="purged")
        else:
            sys.exit(1)
    print(json.dumps(response))


@contextmanager
def sandbox(fault=False, *, empty=False, repair_once=False):
    from .review import review
    from .review_demo import PAGE, setup
    from .workshop_demo import executable, prepare

    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        if empty:
            options, git, send = prepare(folder, fixture=dict(path="index.html", content=PAGE), empty=True, repair_once=repair_once)
            git("checkout", "-q", "--detach")
            base = git("rev-parse", "main")
        else:
            options, git, send = setup(folder)
            if review(**options)["status"] != "verified":
                raise RuntimeError("Demo review did not pass")
            task = send("owner", "show", id="W1")
            base = task["source"]["base"]
            target = str(folder / "target.git")
            git("init", "--bare", "-q", target)
            git("push", "-q", target, "main", task["source"]["branch"])
        (folder / base).write_text(git("show", base + ":index.html"))
        (folder / "active").write_text(base)
        if fault:
            (folder / "fault").touch()

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                cache = folder / "cache"
                if not cache.exists():
                    cache.write_text((folder / "active").read_text())
                revision = cache.read_text()
                self.send_response(200)
                self.send_header("X-Revision", revision)
                self.end_headers()
                self.wfile.write((folder / revision).read_bytes())

        def program(role):
            script = ("import runpy\nrunpy.run_path(" + repr(str(Path(__file__).resolve())) +
                      ")['adapter'](" + repr(str(folder)) + ", " + repr(role) + ", " + repr(empty) + ")\n")
            return executable(folder, role, script)

        settings = dict(board=options["board"], token=(options["board"] / "rudolph.key").read_text().strip(),
                        repo=options["repo"], project=options["project"], branch="main",
                        environment="sandbox", driver=program("driver"), probe=program("probe"))
        with HTTPServer((LOOPBACK, 0), Site) as server:
            (folder / "port").write_text(str(server.server_port))
            thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:
                yield settings, send, folder
            finally:
                server.shutdown()
                thread.join()


def grant(send, actions, key="release"):
    expires = datetime.now(timezone.utc) + timedelta(hours=1)
    send("owner", "grant", id=key, project="demo/atlas", requester="editor", scope="index.html",
         kind="isolated_fix", actions=actions, until=expires.strftime("%Y-%m-%dT%H:%M:%SZ"))


def main():
    from .rudolph import deliver

    for fault in (False, True):
        with sandbox(fault) as (settings, send, folder):
            grant(send, ["merge", "deploy", "rollback"])
            for expected in ("merged", "rolled_back" if fault else "live"):
                result = deliver(**settings, execute=True)
                print(json.dumps(result), flush=True)
                if result["status"] != expected:
                    return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
