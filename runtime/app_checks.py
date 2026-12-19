"""Build and exercise an HTTP application from an approved snapshot in disposable containers."""

from hashlib import sha256
import json
import re
import subprocess
import sys
import time

from .copy_proof import requested
from .rules import Invalid, require


ENTRIES = {"app.py": "python", "server.py": "python", "server.js": "node", "server.mjs": "node",
           "index.js": "node", "index.php": "php", "public/index.php": "php"}
CASES = {"response": ("outcome", "Read the changed response from a fresh instance"),
         "control": ("preserve", "Compare the protected endpoint with the baseline"),
         "repeat": ("proof", "Repeat both requests and run the selected regression tests")}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def commands(entry, tests):
    language = ENTRIES[entry]
    if language == "python":
        return [sys.executable, "-B", entry], [[sys.executable, "-B", "-m", "unittest", *tests]] if tests else []
    if language == "node":
        return ["node", entry], [["node", "--test", *tests]] if tests else []
    return ["php", "-S", "127.0.0.1:8080", entry], [["php", test] for test in tests]


def sqlite_trial(filename, scripts):
    """Run only on synthetic data inside the disposable application container."""
    import sqlite3
    from contextlib import closing

    def snapshot(conn):
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or list(conn.execute("PRAGMA foreign_key_check")):
            raise ValueError("Database integrity failed")
        return list(conn.iterdump())

    with closing(sqlite3.connect(filename)) as db, closing(sqlite3.connect(":memory:")) as backup:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(scripts[0])
        if db.in_transaction:
            raise ValueError("Seed left an open transaction")
        before = snapshot(db)
        db.backup(backup)
        db.executescript(scripts[1])
        if db.in_transaction or snapshot(db) == before:
            raise ValueError("Migration did not commit a change")
        with closing(sqlite3.connect(":memory:")) as restored:
            backup.backup(restored)
            if snapshot(restored) != before:
                raise ValueError("Backup restoration failed")


def inside():
    """Only invoked inside the isolated image. No package install, build hooks or shell."""
    from http.client import HTTPConnection, HTTPException
    import os
    import signal
    from pathlib import Path
    from tempfile import TemporaryDirectory

    signal.alarm(48)
    data = json.load(sys.stdin)
    os.environ.update(PORT="8080", HOST="127.0.0.1", SANTA_REVISION=data["revision"])
    start, suite = commands(data["entry"], data["tests"])
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def materialize(folder):
        os.chdir(folder)
        if "sqlite" in data:
            os.environ["SANTA_DATABASE"] = str(Path(folder) / ".trial.sqlite")
            sqlite_trial(os.environ["SANTA_DATABASE"], data["sqlite"])
        for name, content in data["files"].items():
            file = Path(name)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content.encode())

    with TemporaryDirectory() as test, TemporaryDirectory() as serve:
        if suite:
            materialize(test)
            for argv in suite:
                subprocess.run(argv, check=True, timeout=15, **quiet)
        materialize(serve)
        process = subprocess.Popen(start, **quiet)
        try:
            rows = []
            for route in data["routes"] * 2:
                for _ in range(60):
                    if process.poll() is not None:
                        raise ValueError("Server exited")
                    conn = HTTPConnection("127.0.0.1", 8080, timeout=3)
                    try:
                        conn.request("GET", route)
                        response = conn.getresponse()
                        body = response.read(65537)
                        if response.status != 200 or len(body) > 65536:
                            raise ValueError("Unexpected response")
                        rows.append(body.decode())
                        break
                    except (OSError, HTTPException):
                        if rows:
                            raise
                        time.sleep(0.1)
                    finally:
                        conn.close()
                else:
                    raise ValueError("No HTTP response")
            print(json.dumps(dict(rows=rows, revision=data["revision"], tests=data["tests"], sqlite="sqlite" in data)))
        finally:
            process.kill()
            process.wait()


# The container receives only reviewed text files and the fixed runner. No host paths,
# mounts, agent prompts, environment variables, Docker socket or network access.
def measure(app, files, revision):
    from inspect import getsource
    script = ("import sys, json, time, subprocess\nENTRIES = "
              + repr(ENTRIES) + "\n" + getsource(commands) + "\n" + getsource(sqlite_trial)
              + "\n" + getsource(inside) + "\ninside()")
    request = dict(files=files, revision=revision, entry=app["entry"], tests=app["tests"], routes=app["routes"])
    if "sqlite" in app:
        from .candidate import Candidate
        source = Candidate(app["repo"], app["project"], app["branch"])
        request["sqlite"] = list(source.read(app["sqlite"], {}, revision=app["initial"]).values())
    args = [app["docker"], "run", "--pull=never", "--rm", "-i", "--network=none", "--read-only",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777", "--user=65534:65534",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=64", "--memory=384m",
            "--cpus=1", "--no-healthcheck", "--log-driver=none", "--entrypoint=python3",
            app["image"], "-I", "-B", "-c", script]
    try:
        # Keep the CLI on the local engine, independent of the operator's remote context.
        result = subprocess.run(args, input=json.dumps(request).encode(), timeout=55, check=True,
                                env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent"},
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        reply = json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        raise Invalid("Isolated application check failed. Check local image, tests and HTTP startup") from None
    require(reply["revision"] == revision and reply["tests"] == app["tests"], "Unexpected app test result")
    require("sqlite" not in app or reply.get("sqlite") is True, "Missing SQLite rehearsal")
    rows = reply["rows"]
    require(isinstance(rows, list) and len(rows) == 4 and rows[:2] == rows[2:] and
            all(isinstance(s, str) and s.strip() and len(s.encode()) <= 65536 for s in rows),
            "Need two deterministic successful HTTP endpoints")
    return rows[:2]


def check(app, data, source, role):
    if role == "probe" and data.get("op") == "catalog":
        return dict(cases=[dict(id=k, criterion=c, description=d, required=True)
                           for k, (c, d) in CASES.items()])
    before = source.read(app["bundle"], {})
    require(data["base"] == source.base and data["before"].keys() == data["after"].keys()
            and set(data["before"]) <= set(app["files"]) and all(before[k] == v for k, v in data["before"].items()),
            "Unexpected application scope")
    after = before | data["after"]
    if role == "check" and data["plan"]["kind"] == "copy":
        edit = requested(data["issue"])
        changed = [name for name in before if before[name] != after[name]]
        require(edit and len(changed) == 1, "Application copy requires a single exact replacement")
        old, new, target = edit
        name = changed[0]
        text = before[name]
        require(target in (None, name) and 0 <= text.find(old) == text.rfind(old)
                and text.replace(old, new, 1) == after[name], "Unexpected copy changes")
    if role == "probe":
        require(data["op"] == "run" and re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", data["candidate"])
                and after == source.read(app["bundle"], {}, revision=data["candidate"]),
                "Stale application revision")
    a = measure(app, before, source.base)
    b = measure(app, after, data.get("candidate", digest(after)))
    changes = a[0] != b[0]
    stable = a[1] == b[1]
    if role == "check":
        if data["plan"]["kind"] == "copy":
            require(0 <= a[0].find(old) == a[0].rfind(old) and a[0].replace(old, new, 1) == b[0],
                    "Requested copy was not the sole HTTP change")
        require(changes and stable, "Missing changed outcome or protected behavior")
        return {"effects": []}
    # Expose only short observations from the isolated synthetic environment.
    summary = json.dumps([a[0], b[0]], ensure_ascii=False)
    direct = len(summary) <= 190
    rows = dict(response=("failed" if not changes else "verified" if direct else "not_checked",
                          "Before and after " + summary if direct else "Responses too large to assess directly"),
                control=("verified" if stable else "failed", "Protected endpoint unchanged " + str(stable)),
                repeat=("verified", f"Both endpoints repeated twice. Test files run {len(app['tests'])}"))
    if changes and stable and direct:
        from pathlib import Path
        from .wishlist import save_status
        # Pin the responses seen by the reviewer, including the protected route.
        save_status(Path(app["repo"]).parent / "generated" / data["candidate"], [digest(b)])
    return dict(candidate=data["candidate"], run=data["run"],
                observations={k: dict(status=s, observation=v) for k, (s, v) in rows.items()})
