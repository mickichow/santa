"""Generate a private five-program kit for Docker-tested application releases."""

from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
import time

from . import agent, infrastructure, providers, static_host
from .app_checks import ENTRIES, check, digest, measure
from .candidate import Candidate
from .rules import Invalid, path, require, unique


ROLES = ("check", "probe", "driver", "live_probe", "rehearse")


def verified_rows(app, source, revision):
    rows = measure(app, source.read(app["bundle"], {}, revision=revision), revision)
    if revision != app["initial"] and not app.get("trial"):
        proof = source.repo.parent / "generated" / revision
        require(not proof.is_symlink() and proof.read_text().strip() == digest(rows),
                "Application behavior differs from independent review")
    return rows


def configure(args, cfg, home, source, found):
    from .sleigh import within
    require(not any((args.kit, args.site, args.check, args.probe, args.driver, args.live_probe)),
            "Use generated application programs alone")
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", args.app_image), "Pin an installed Docker image by ID")
    docker = shutil.which("docker")
    require(docker and not within(Path(docker).resolve(), source.repo), "Use a trusted local Docker CLI")
    entries = found["app_entries"]
    entry = args.app_entry or (entries[0] if len(entries) == 1 else None)
    require(entry in entries, "Select a single detected application with --app-entry")
    routes = args.app_routes or ["/", "/health"]
    require(len(set(routes)) == 2 and all(re.fullmatch(r"/[a-zA-Z0-9_/-]{0,150}", p)
            and "//" not in p for p in routes), "Select distinct safe GET paths")
    patterns = {"python": r"(?:tests/)?test_[\w-]+\.py", "node": r"(?:tests/)?[\w-]+\.test\.(?:m?js|cjs)",
                "php": r"tests/[\w-]+\.php"}
    names = source.git("ls-tree", "-r", "--name-only", "-z", source.base, raw=True).split(b"\0")
    tests = [name.decode() for name in names if re.fullmatch(patterns[ENTRIES[entry]].encode(), name)]
    files = cfg["files"]
    require(not set(files) & set(tests), "Keep test paths outside the edit scope")
    deploy = list(dict.fromkeys([entry, *files, *args.app_include]))
    require(not set(deploy) & set(tests), "Do not ship tests")
    bundle = unique(deploy + tests, path)
    require(all(not any(part.startswith(".") for part in name.split("/")) and
                Path(name).suffix in {".js", ".cjs", ".mjs", ".json", ".php", ".py", ".html", ".css", ".txt"}
                for name in bundle), "Use explicit application source and data files only")
    sql = args.app_sqlite or []
    require(all(path(name).endswith(".sql") and not name.startswith(".") for name in sql)
            and len(set(sql)) == len(sql), "Select distinct seed and migration SQL files")
    content = source.read(bundle + sql, {})
    require(all(v is not None for v in content.values()), "Missing application source")
    require(all(source.modes[n] == "100644" for n in deploy), "Choose non-executable application files")
    root = home / "releases"
    url = None
    if args.app_host:
        directory, url = args.app_host
        root = Path(directory)
        require(root.is_absolute() and root.resolve(strict=True) == root and not within(root, source.repo)
                and not within(source.repo, root) and not within(root, home) and not within(home, root)
                and args.environment != "sandbox", "Choose an independent release root and explicit environment")
        require(not static_host.endpoint(url).path, "Use a fixed origin without a path")
    elif not args.infrastructure:
        require(args.environment == "sandbox", "Private application staging uses sandbox")
    app = dict(entry=entry, tests=tests, routes=routes, files=files, deploy=deploy, bundle=bundle,
               image=args.app_image, docker=str(Path(docker).resolve()), root=str(root), url=url,
               initial=source.base, project=source.project, branch=source.branch, environment=cfg["environment"],
               repo=cfg["repo"])
    if sql:
        app["sqlite"] = sql
    if args.infrastructure:
        app["infrastructure"] = infrastructure.settings(args.infrastructure, app, source.repo, home)
    if url:
        require(active(app, source) == source.base, "Host must serve the approved Git baseline")
    provider = app.get("infrastructure", {}).get("provider")
    if provider:
        providers.commit(source.base)
        app["url"] = provider["origins"][0]
    programs = {key: str(home / "generated" / key.replace("_", "-")) for key in ROLES}
    cfg.update({k: v for k, v in programs.items() if k != "rehearse"})
    return dict(mode="application", app=app, rehearsal=programs["rehearse"], tests=tests,
                merge="private Git copy only", destination=provider["kind"] if provider else
                "host" if url else "private staging")


def scripts(app):
    root = Path(__file__).resolve().parents[1]
    require(not any(c.isspace() for c in sys.executable), "Use a Python executable path without spaces")
    return {role: (f"#!{sys.executable} -I\nimport sys\nsys.path.insert(0, {str(root)!r})\n"
                   f"from runtime.app_host import adapter\nadapter({app!r}, {role!r})\n").encode()
            for role in ROLES}


def trusted(directory):
    require(directory.resolve(strict=True) == directory and directory.is_dir()
            and directory.stat().st_uid == os.getuid() and not directory.stat().st_mode & 0o022,
            "Expected an owner-controlled release directory")


def contents(app, source, revision):
    return source.read(app["deploy"], {}, revision=revision)


def validate(app, source, revision):
    require(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", revision), "Invalid release name")
    folder = Path(app["root"]) / revision
    trusted(folder)
    expected = contents(app, source, revision)
    names = set()
    for item in folder.rglob("*"):
        require(not item.is_symlink(), "Unexpected release link")
        if item.is_dir():
            trusted(item)
            continue
        name = item.relative_to(folder).as_posix()
        info = item.stat()
        require(name in expected and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_uid == os.getuid() and not info.st_mode & 0o022
                and info.st_size == len(expected[name].encode()) and item.read_bytes() == expected[name].encode(),
                "Release content or permissions changed")
        names.add(name)
    require(names == set(expected), "Incomplete release")


def active(app, source):
    if "provider" in app.get("infrastructure", {}):
        return providers.state(app, source)[0]
    root = Path(app["root"])
    trusted(root)
    revision = os.readlink(root / "current")
    validate(app, source, revision)
    return revision


def prepare(app, source, revision):
    root = Path(app["root"])
    trusted(root)
    folder = root / revision
    folder.mkdir(mode=0o755)
    for name, body in contents(app, source, revision).items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(body.encode())
    validate(app, source, revision)


def remote(app, revision, wait=False):
    address = static_host.endpoint(app["url"])
    client = HTTPSConnection if address.scheme == "https" else HTTPConnection
    rows = []
    for route in app["routes"]:
        conn = client(address.hostname, address.port, timeout=6)
        try:
            conn.request("GET", route, headers={"Cache-Control": "no-cache"})
            reply = conn.getresponse()
            if wait and reply.getheader("X-Revision") != revision:
                return None
            require(reply.getheader("X-Revision") == revision, "Serving revision unknown or stale")
            body = reply.read(65537)
            require(len(body) <= 65536 and not reply.getheader("Content-Encoding"),
                    "Unexpected application response")
            rows.append(body.decode() if reply.status == 200 else None)
        except (OSError, HTTPException):
            raise Invalid("Cannot read the configured application") from None
        finally:
            conn.close()
    return rows


def observe(app, source, revision, settling=False):
    journal = source.repo.parent / "migration.json"
    migration = app.get("infrastructure", {}).get("database", {}).get("migration")
    migrated = migration and journal.exists() and json.loads(infrastructure.private(journal).read_text())["state"] in (
        "pending", "verified")
    infrastructure.database(app, migrated=migrated)
    require(active(app, source) == revision, "Application switched during verification")
    expected = verified_rows(app, source, revision)
    provider = app.get("infrastructure", {}).get("provider")
    if provider:
        results = []
        for url in provider["origins"]:
            for attempt in range(4):
                result = remote(dict(app, url=url), revision, wait=settling)
                if result is not None:
                    results.append(result)
                    break
                if attempt < 3:
                    time.sleep(1)
            else:
                raise Invalid("Serving revision has not converged")
        rows = [next((r[i] for r in results if r[i] != value), value) for i, value in enumerate(expected)]
    elif app["url"]:
        rows = remote(app, revision)
    else:
        folder = Path(app["root"]) / revision
        deployed = {name: (folder / name).read_bytes().decode() for name in app["deploy"]}
        rows = measure(dict(app, tests=[]), deployed, revision)
    require(active(app, source) == revision, "Application switched during verification")
    return dict(observed=revision, fingerprint=digest([revision, rows]),
                health="pass" if rows == expected else "fail", outcome="pass" if rows[0] == expected[0] else "fail",
                preserve="pass" if rows[1] == expected[1] else "fail", proof="pass" if rows == expected else "fail")


def drive(app, source, data):
    root = Path(app["root"])
    head = source.base
    op, candidate = data["op"], data["candidate"]
    branch = "refs/heads/" + data["source"]["branch"]
    source.git("check-ref-format", branch)
    provider = app.get("infrastructure", {}).get("provider")
    if op == "inspect":
        serving = active(app, source)
        ready = head == data["base"] and source.git("rev-parse", branch) == candidate
        if ready:
            ready = observe(app, source, serving)["proof"] == "pass"
            verified_rows(app, source, candidate)
            if provider and "pipeline" not in provider:
                providers.staged(app, source, candidate)
        return dict(head=head, tree=source.git("rev-parse", head + "^{tree}"), active=serving,
                    candidate=candidate, ready=ready)
    with static_host.exclusive(dict(file=str((source.repo.parent if provider else root) / "current"))):
        previous = active(app, source)
        if op == "merge":
            require(head == data["expected"] == data["base"] == previous
                    and source.git("rev-list", "--parents", "-1", candidate).split() == [candidate, head]
                    and source.git("rev-parse", candidate + "^{tree}") == data["tree"],
                    "Stale application revision")
            changes = source.git("diff", "--name-only", "--no-renames", head, candidate).splitlines()
            require(changes and set(changes) <= set(app["files"]), "Unexpected application changes")
            if provider and "pipeline" in provider:
                from .staging import prepare as prepare_stage
                require(source.git("rev-parse", branch) == candidate, "Candidate changed before staging")
                prepare_stage(app, source, head, candidate)
            commands = f"verify {branch} {candidate}\nupdate {source.base_ref} {candidate} {head}\n"
            source.git("update-ref", "--stdin", data=commands.encode())
            return dict(revision=candidate)
        require(op in ("deploy", "rollback") and head == data["head"] == candidate
                and previous == data["expected"], "Wrong release target")
        desired = data["revision"]
        if op == "deploy":
            require(desired == head and previous == data["base"], "Wrong deployment")
            verified_rows(app, source, desired)
            if provider:
                providers.staged(app, source, desired)
            infrastructure.database(app, migrated=True)
            if not provider:
                prepare(app, source, desired)
        else:
            require(previous == head and desired == data["base"], "Wrong rollback")
            if not provider:
                validate(app, source, desired)
        if provider:
            return providers.switch(app, source, previous, desired, head)
        require(source.git("rev-parse", source.base_ref) == head and active(app, source) == previous,
                "Application changed during switch")
        link = root / ("next-" + secrets.token_hex(12))
        link.symlink_to(desired)
        link.replace(root / "current")
        return dict(revision=desired, cache="absent")


def seed(app, source):
    root = Path(app["root"])
    root.mkdir(mode=0o700)
    prepare(app, source, source.base)
    (root / "current").symlink_to(source.base)


def rehearsal(app, source):
    from .sleigh import git
    from .autopilot import REPORT
    with TemporaryDirectory() as work:
        tmp = Path(work).resolve()
        git(tmp, "clone", "--no-checkout", "--no-hardlinks", "--single-branch", "--no-tags",
            "--branch", source.branch, "--", str(source.repo), "trial")
        repo = tmp / "trial"
        git(repo, "remote", "set-url", "origin", source.url)
        trial = Candidate(repo, source.project, source.branch)
        require(trial.base == source.base, "Rehearsal base changed")
        target = dict(app, root=str(tmp / "releases"), url=None, repo=str(repo), trial=True)
        target.pop("infrastructure", None)
        seed(target, trial)
        base = trial.base
        first = observe(target, trial, base)
        name = app["files"][0]
        body = trial.read([name], {})[name]
        # An inert trailing newline exercises packaging without inventing a feature.
        sha = trial.build({name: body.rstrip("\n") + ("\n" if not body.endswith("\n") else "")},
                          "workshop/rehearse", lambda: None)
        pipeline = "pipeline" in app.get("infrastructure", {}).get("provider", {})
        if pipeline:
            from .staging import prepare as prepare_stage
            prepare_stage(app, trial, base, sha, dry=True)
        meta = dict(source=dict(branch="workshop/rehearse"), candidate=sha, base=base,
                    tree=trial.git("rev-parse", sha + "^{tree}"))
        drive(target, trial, dict(meta, op="merge", expected=base))
        trial = Candidate(repo, source.project, source.branch)
        drive(target, trial, dict(meta, op="deploy", head=sha, expected=base, revision=sha))
        changed = observe(target, trial, sha)
        drive(target, trial, dict(meta, op="rollback", head=sha, expected=sha, revision=base))
        restored = observe(target, trial, base)
        require(first == restored and changed["fingerprint"] != first["fingerprint"]
                and first["proof"] == changed["proof"] == "pass", "Application rehearsal failed")
    if app["url"]:
        require(observe(app, source, source.base) == first, "Application baseline differs from local checks")
    return dict(revision=base, candidate=sha, baseline=first["fingerprint"], trial=changed["fingerprint"],
                pipeline_dry_run=pipeline, sqlite=app.get("sqlite"), baseline_reads=sorted(app.get("infrastructure", {}).keys()),
                restored=restored["fingerprint"], tests=app["tests"], isolated=True, results=dict.fromkeys(REPORT, "pass"))


def adapter(app, role):
    data = json.load(sys.stdin)
    source = Candidate(app["repo"], app["project"], app["branch"])
    if role in ("check", "probe"):
        result = check(app, data, source, role)
    else:
        require(all(data[k] == app[k] for k in ("project", "branch", "environment")), "Wrong host target")
        op = data["op"]
        if role == "rehearse":
            require(op == "rehearse" and app["initial"] == data["revision"] == source.base, "Wrong rehearsal")
            result = rehearsal(app, source) | dict(nonce=data["nonce"])
        else:
            require((role == "live_probe" and op == "observe") or
                    (role == "driver" and op in ("inspect", "merge", "deploy", "rollback")), "Wrong role")
            result = (observe(app, source, data["revision"], data["mode"] in ("live", "restored"))
                      if op == "observe" else drive(app, source, data))
            result.update({k: data[k] for k in static_host.BINDING})
    print(json.dumps(result))


def install(policy, cfg, source, hashes):
    app = policy["app"]
    paths = dict(cfg, rehearse=policy["rehearsal"])
    folder = Path(policy["rehearsal"]).parent
    folder.mkdir(mode=0o700)
    for key, body in scripts(app).items():
        program = Path(paths[key])
        require(sha256(body).hexdigest() == hashes[key], "Generated program changed")
        program.write_bytes(body)
        program.chmod(0o700)
    binding = {k: app[k] for k in ("project", "branch", "environment")}
    request = dict(binding, op="rehearse", revision=source.base, nonce=secrets.token_hex(16))
    try:
        result = agent.run(policy["rehearsal"], request, time.monotonic() + 300, lambda: None)
    except ValueError:
        raise Invalid("Application rehearsal failed. Check image, HTTP routes, tests and baseline") from None
    require(result["nonce"] == request["nonce"], "Wrong application rehearsal")
    if not app["url"]:
        seed(app, source)
    return result
