"""One owner-controlled static file. Only the private Git branch is advanced."""

from contextlib import contextmanager
import fcntl
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from urllib.parse import urlsplit

from .candidate import Candidate, LIMIT
from .rules import Invalid, require


MARKER = b"\n<!-- santa-revision:"
BINDING = ("project", "branch", "environment", "op", "run", "nonce")


def endpoint(url):
    address = urlsplit(url)
    require(address.hostname and address.port != 0 and not address.username and not address.password
            and not any(c in url for c in "@?#\\") and url.isascii() and all(32 < ord(c) < 127 for c in url)
            and (address.scheme == "https" or (address.scheme == "http" and address.hostname == "127.0.0.1")),
            "Use a fixed HTTPS page or loopback HTTP without credentials, query or fragment")
    return address


def fetch(url):
    address = endpoint(url)
    client = HTTPSConnection if address.scheme == "https" else HTTPConnection
    conn = client(address.hostname, address.port, timeout=8)
    try:
        conn.request("GET", address.path or "/", headers={"Cache-Control": "no-cache"})
        reply = conn.getresponse()
        data = reply.read(LIMIT + 256)
        require(len(data) < LIMIT + 256 and not reply.getheader("Content-Encoding"),
                "Expected a bounded untransformed page")
        return reply.status, data
    except (OSError, HTTPException):
        raise Invalid("Cannot verify the configured page") from None
    finally:
        conn.close()


def local(filename):
    target = Path(filename)
    require(target.is_absolute() and target.resolve(strict=True) == target,
            "Select the canonical published file without links")
    info = target.lstat()
    directory = target.parent.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            and directory.st_uid == os.getuid() and not (info.st_mode | directory.st_mode) & 0o022
            and stat.S_IMODE(info.st_mode) in (0o600, 0o640, 0o644) and info.st_size <= LIMIT + 256,
            "Use a dedicated owner-controlled static file and directory")
    return target.read_bytes()


def baseline(content, target, network=False):
    expected = content.encode()
    require(expected and MARKER not in expected and local(target["file"]) == expected,
            "Existing page differs from the committed baseline")
    if network:
        require(fetch(target["url"]) == (200, expected), "Served page differs from the committed baseline")


def revision(body, target):
    match = re.search(re.escape(MARKER) + rb"([0-9a-f]{40}|[0-9a-f]{64}) -->\n\Z", body)
    if match:
        return match[1].decode()
    require(sha256(body).hexdigest() == target["digest"], "Unrecognized serving revision")
    return target["initial"]


def artifact(source, target, sha):
    content = source.read([target["path"]], {}, revision=sha)[target["path"]].encode()
    require(content and MARKER not in content, "Reserved marker or empty file")
    if sha == target["initial"]:
        require(sha256(content).hexdigest() == target["digest"], "Baseline changed")
        return content
    return content + MARKER + sha.encode() + b" -->\n"


def observe(source, target, expected):
    if target.get("url"):
        status, body = fetch(target["url"])
    else:
        status, body = 200, local(target["file"])
    active = revision(body, target)
    require(active == expected, "Unexpected serving revision")
    matches = body == artifact(source, target, expected)
    verdict = "pass" if matches else "fail"
    return dict(observed=active, fingerprint=sha256(body).hexdigest(),
                health="pass" if status == 200 and matches else "fail",
                outcome=verdict, preserve=verdict, proof=verdict)


@contextmanager
def exclusive(target):
    # All writers to this dedicated target must honor the same directory lock.
    handle = os.open(Path(target["file"]).parent, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(handle)


def switch(source, target, previous, desired, head):
    path = Path(target["file"])
    body = artifact(source, target, desired)
    with exclusive(target):
        expected = artifact(source, target, previous)
        require(local(path) == expected, "Active file changed")
        info = path.stat()
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            try:
                out.write(body)
                out.flush()
                os.fchmod(out.fileno(), stat.S_IMODE(info.st_mode))
                os.fsync(out.fileno())
                require(source.git("rev-parse", source.base_ref) == head and local(path) == expected
                        and path.stat().st_ino == info.st_ino
                        and temp.stat().st_gid == info.st_gid, "Target moved or ownership changed")
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)


def drive(source, target, request):
    head = source.base
    body = local(target["file"])
    active = revision(body, target)
    op = request["op"]
    candidate = request["candidate"]
    if op == "inspect":
        ready = (source.git("rev-parse", "refs/heads/" + request["source"]["branch"]) == candidate
                 and body == artifact(source, target, active))
        if ready and head == request["base"]:
            ready = observe(source, target, active)["health"] == "pass"
        return dict(head=head, tree=source.git("rev-parse", head + "^{tree}"), active=active,
                    candidate=candidate, ready=ready)
    if op == "merge":
        with exclusive(target):
            branch = "refs/heads/" + request["source"]["branch"]
            require(head == request["expected"] == request["base"]
                    and source.git("rev-list", "--parents", "-1", candidate).split() == [candidate, head]
                    and source.git("rev-parse", candidate + "^{tree}") == request["tree"]
                    and local(target["file"]) == artifact(source, target, active),
                    "Stale candidate or target")
            artifact(source, target, candidate)
            commands = f"verify {branch} {candidate}\nupdate {source.base_ref} {candidate} {head}\n"
            source.git("update-ref", "--stdin", data=commands.encode())
        return dict(revision=candidate)
    require(op in ("deploy", "rollback") and head == request["head"] == candidate
            and (request["revision"] if op == "deploy" else request["expected"]) == head,
            "Wrong release target")
    switch(source, target, request["expected"], request["revision"], head)
    return dict(revision=request["revision"], cache="absent")


def adapter(target, reader):
    data = json.load(sys.stdin)
    require(all(data[k] == target[k] for k in ("project", "branch", "environment"))
            and reader == (data["op"] == "observe"), "Wrong operation or site")
    source = Candidate(target["repo"], target["project"], target["branch"])
    result = observe(source, target, data["revision"]) if reader else drive(source, target, data)
    print(json.dumps({k: data[k] for k in BINDING} | result))


def launcher(target, reader):
    root = Path(__file__).resolve().parents[1]
    require(not any(c.isspace() for c in sys.executable), "Use a Python executable path without spaces")
    return (f"#!{sys.executable} -I\nimport sys\nsys.path.insert(0, {str(root)!r})\n"
            f"from runtime.static_host import adapter\nadapter({target!r}, {reader!r})\n").encode()
