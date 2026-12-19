"""One reviewed target, a disposable rehearsal and a bounded polling session."""

from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import sys
from tempfile import TemporaryDirectory
import time

from . import agent, app_host, copy_proof, static_host
from .candidate import Candidate
from .rules import Invalid, LOW, require


ACTIONS = ["work", "merge", "deploy", "rollback"]
REPORT = ("checks", "deploy", "observe", "rollback", "restored")


def runtime_digest():
    digest = sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def kit_paths(folder):
    folder = folder.resolve(strict=True)
    require(folder.is_dir(), "Use a trusted host kit directory")
    return {name: str(folder / name.replace("_", "-"))
            for name in ("check", "probe", "driver", "live_probe", "rehearse")}


def discover(args, source, found):
    """Only an owner-side manifest for this exact target can supply defaults."""
    from .sleigh import within
    directory = Path.home() / ".santa" / "kits" / source.project
    if args.kit:
        directory = args.kit
    manifest = directory / "kit.json"
    if not manifest.is_file() or within(manifest.resolve(), source.repo):
        return
    found["host_kit"] = str(directory)
    if not args.autopilot or args.site or args.environment == "sandbox":
        return
    require(not manifest.is_symlink() and manifest.stat().st_uid == os.getuid()
            and not manifest.stat().st_mode & 0o022 and manifest.stat().st_size <= 8192,
            "Use an owner-controlled host kit manifest")
    settings = json.loads(manifest.read_text())
    require(set(settings) == {"project", "branch", "environment", "files"}
            and settings["project"] == source.project and settings["branch"] == source.branch
            and settings["environment"] == args.environment, "Host kit target mismatch")
    require(not args.file or args.file == settings["files"], "Review the host kit scope")
    args.kit = directory
    args.file = settings["files"]


def configure(args, cfg, home, source, snapshot, grants, found):
    from .sleigh import within
    require(args.autopilot.isascii() and args.autopilot.isdigit() and 1 <= int(args.autopilot) <= 8760,
            "Choose 1 to 8760 hours for Autopilot")
    hours = int(args.autopilot)
    release = sorted(set(args.release_kind or ["copy"]))
    require(set(release) <= LOW, "Only low-risk kinds can use standing delivery")
    for kind in release:
        require(kind not in grants, "Keep work-only and delivery kinds separate")
        grants[kind] = hours
    require(all(value <= hours for value in grants.values()), "Work cannot outlast Autopilot")
    policy = dict(hours=hours, release=release, actions=ACTIONS, steps=100, runtime=runtime_digest(),
                  login=None, executable=sys.executable)
    if args.resume_on_login:
        files = login_files(home)
        require(all(not within(p.resolve(), source.repo) and not within(p.resolve(), home) for p in files),
                "Keep login registration outside the project and workspace")
        policy.update(login=str(login_path(home)), registration=registration(files))
    if args.app_image:
        return policy | app_host.configure(args, cfg, home, source, found)
    if args.kit:
        require(not args.site and args.environment != "sandbox", "Choose an explicit host kit environment")
        require(not os.path.samefile(cfg["driver"], cfg["live_probe"]), "Use a separate live probe")
        require(not os.path.samefile(cfg["check"], cfg["probe"]), "Separate the host check and review probe")
        return policy | dict(mode="kit", rehearsal=kit_paths(args.kit)["rehearse"])
    require("driver" not in cfg and not args.check and len(snapshot) == 1 and release == ["copy"],
            "Use the built-in proof for one static document or a complete trusted --kit")
    name, content = next(iter(snapshot.items()))
    require(content and static_host.MARKER not in content.encode(), "Need an unmarked, nonempty document")
    if args.site:
        require(name.endswith(".html") and args.environment != "sandbox",
                "Select a plain HTML file and an explicit site environment")
        filename, url = args.site
        static_host.endpoint(url)
        file = Path(filename)
        require(not within(file.resolve(), source.repo) and not within(file.resolve(), home)
                and file.suffix == ".html", "Keep the published HTML file outside both checkouts")
        site = dict(file=filename, url=url)
        static_host.baseline(content, site)
    else:
        require(args.environment == "sandbox", "Private staging uses the sandbox environment")
        site = dict(file=str(home / "stage" / "page"))
    site.update(project=cfg["project"], branch=cfg["branch"], environment=cfg["environment"],
                path=name, initial=source.base, digest=sha256(content.encode()).hexdigest(), repo=cfg["repo"])
    cfg.update(driver=str(home / "switch"), live_probe=str(home / "observe"))
    return policy | dict(mode="site" if args.site else "stage", site=site, merge="private Git copy only")


def scripts(policy):
    if policy and "app" in policy:
        return app_host.scripts(policy["app"])
    if not policy or "site" not in policy:
        return {}
    return {key: static_host.launcher(policy["site"], key == "live_probe") for key in ("driver", "live_probe")}


def trial_edit(name, content):
    """Choose one unique literal from this document and run its actual proof twice."""
    page = name.lower().endswith(".html")
    ranges = copy_proof.Page(content).ranges if page else [(0, len(content))]
    for start, end in ranges[:100]:
        phrases = re.findall(r"[\w-]{1,60}", content[start:end])[:20]
        old = next((w for w in phrases if content.find(w) == content.rfind(w)), None)
        if not old:
            continue
        new = old + "Trial"
        issue = dict(title=f'Replace "{old}" with "{new}"')
        after = content.replace(old, new, 1)
        data = dict(issue=issue, before={name: content}, after={name: after}, plan=dict(kind="copy"))
        copy_proof.check(data)
        ids = [row["id"] for row in copy_proof.check(dict(op="catalog", page=page))["cases"]]
        result = copy_proof.check(dict(data, op="run", candidate="trial", run="trial", ids=ids))
        require(all(v["status"] == "verified" for v in result["observations"].values()), "Trial proof failed")
        return after
    raise Invalid("No unique text for a safe trial. Choose another document or a trusted host kit")


def rehearse(record, source):
    from .sleigh import git
    policy = record["autopilot"]
    cfg = record["profile"]
    if "app" in policy:
        return app_host.install(policy, cfg, source, record["programs"])
    if policy["mode"] == "kit":
        binding = dict(project=source.project, branch=source.branch, environment=cfg["environment"],
                       revision=source.base, nonce=secrets.token_hex(16))
        request = dict(binding, op="rehearse", files=cfg["files"], tests=policy["tests"], repo=str(source.repo),
                       programs=record["programs"])
        reply = agent.run(policy["rehearsal"], request, time.monotonic() + 300, lambda: None)
        require(reply.get("isolated") is True and reply == dict(binding, isolated=True,
                tests=policy["tests"], results=dict.fromkeys(REPORT, "pass")),
                "Host kit did not confirm isolated tests, deployment and restoration")
        return reply
    target = policy["site"]
    name = target["path"]
    content = source.read([name], {})[name]
    after = trial_edit(name, content)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        git(folder, "clone", "--no-checkout", "--no-hardlinks", "--single-branch", "--no-tags",
            "--branch", source.branch, "--", str(source.repo), "trial")
        repo = folder / "trial"
        git(repo, "remote", "set-url", "origin", source.url)
        trial = Candidate(repo, source.project, source.branch)
        trial.read([name], {})
        candidate = trial.build({name: after}, "workshop/trial", lambda: None)
        file = folder / "page"
        file.write_bytes(content.encode())
        site = dict(target, file=str(file), repo=str(repo), url=None)
        base = source.base
        request = dict(source=dict(branch="workshop/trial"), candidate=candidate, base=base,
                       tree=trial.git("rev-parse", candidate + "^{tree}"))
        baseline = static_host.observe(trial, site, base)
        static_host.drive(trial, site, dict(request, op="merge", expected=base))
        trial = Candidate(repo, source.project, source.branch)
        require(trial.base == candidate, "Trial merge failed")
        static_host.drive(trial, site, dict(request, op="deploy", head=candidate, expected=base, revision=candidate))
        observed = static_host.observe(trial, site, candidate)
        require(observed["health"] == "pass" and observed["fingerprint"] != baseline["fingerprint"],
                "Trial deploy failed")
        static_host.drive(trial, site, dict(request, op="rollback", head=candidate, expected=candidate, revision=base))
        restored = static_host.observe(trial, site, base)
        require(restored == baseline, "Trial rollback failed")
    if target.get("url"):
        static_host.baseline(content, target, network=True)
    else:
        file = Path(target["file"])
        file.parent.mkdir(mode=0o700)
        file.write_bytes(content.encode())
    for key, body in scripts(policy).items():
        program = Path(cfg[key])
        program.write_bytes(body)
        program.chmod(0o700)
    return dict(revision=base, candidate=candidate, isolated=True, results=dict.fromkeys(REPORT, "pass"),
                baseline=baseline["fingerprint"], trial=observed["fingerprint"], restored=restored["fingerprint"])


def receipt(home, record):
    path = home / "rehearsal.json"
    require(not path.is_symlink() and path.is_file(), "Missing rehearsal receipt")
    report = json.loads(path.read_text())
    require(report["revision"] == record["revision"] and report["isolated"] is True
            and report["results"] == dict.fromkeys(REPORT, "pass"), "Rehearsal proof missing or incomplete")
    policy = record["autopilot"]
    if "app" in policy:
        require(report["tests"] == policy["app"]["tests"] and report["baseline"] == report["restored"]
                and report.get("pipeline_dry_run", False) == ("pipeline" in policy["app"].get(
                    "infrastructure", {}).get("provider", {}))
                and report.get("sqlite") == policy["app"].get("sqlite")
                and report.get("baseline_reads", []) == sorted(policy["app"].get("infrastructure", {}))
                and re.fullmatch("[a-f0-9]{64}", report["baseline"]) and report["trial"] != report["baseline"],
                "Missing application restoration evidence")
        return report["results"]
    if policy["mode"] == "kit":
        require(report["tests"] == policy["tests"] and all(report[key] == record["profile"][key]
                for key in ("project", "branch", "environment")), "Host rehearsal target changed")
    else:
        require(report["baseline"] == report["restored"] == policy["site"]["digest"]
                and report["trial"] != report["baseline"], "Missing restoration evidence")
    return report["results"]


def login_path(home):
    label = "local.santa." + sha256(str(home).encode()).hexdigest()[:16]
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / (label + ".plist")
    require(sys.platform.startswith("linux"), "Login resume requires macOS or a Linux user service")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    require(config.is_absolute(), "Use an absolute user configuration directory")
    return config / "systemd" / "user" / (label + ".service")


def login_files(home):
    path = login_path(home)
    cwd = str(Path(__file__).resolve().parents[1])
    argv = [sys.executable, "-B", "-m", "runtime", "elf-check", str(home), "--resume"]
    if sys.platform == "darwin":
        return {path: plistlib.dumps(dict(Label=path.stem, ProgramArguments=argv, WorkingDirectory=cwd,
                                          RunAtLoad=True, EnvironmentVariables={"PATH": os.environ["PATH"]}))}
    for arg in [cwd, *argv, os.environ["PATH"]]:
        require(re.fullmatch(r"[a-zA-Z0-9._:/ +\-]+", arg), "Use simple paths for user services")
    command = " ".join('"' + word + '"' for word in argv)
    data = (f"[Unit]\nDescription=Santa wish list\n[Service]\nWorkingDirectory={cwd}\n"
            f'Environment="PATH={os.environ["PATH"]}"\nExecStart={command}\n'
            "[Install]\nWantedBy=default.target\n")
    return {path: data.encode(), path.parent / "default.target.wants" / path.name: path}


def registration(files):
    return {str(path): sha256(body).hexdigest() if isinstance(body, bytes) else str(body)
            for path, body in files.items()}


def installed(policy):
    for name, value in policy["registration"].items():
        path = Path(name)
        if path.is_symlink():
            if os.readlink(path) != value:
                return False
        elif not path.is_file() or sha256(path.read_bytes()).hexdigest() != value:
            return False
    return True


def install_login(home):
    created = []
    try:
        for path, body in login_files(home).items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(body, Path):
                path.symlink_to(body)
                created.append(path)
            else:
                with path.open("xb") as stream:
                    created.append(path)
                    stream.write(body)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def remaining(home, policy, spend=False):
    path = home / "remaining"
    require(path.is_file() and not path.is_symlink(), "Missing Autopilot budget")
    count = int(path.read_text())
    require(0 <= count <= policy["steps"], "Unexpected Autopilot budget")
    if spend:
        require(count > 0, "Autopilot budget exhausted")
        from .wishlist import save_status
        save_status(path, [str(count - 1)])
    return count


def current(state, policy):
    now = time.time()
    return any(g["kind"] in policy["release"] and key.startswith(g["kind"] + "-")
               and set(g["actions"]) == set(ACTIONS) and not g["revoked"] and g["expires"] > now
               for key, g in state["grants"].items() if "task" not in g)


def lineage(state, original, copy):
    """Only recorded private fast-forwards can explain drift from the initial source."""
    commits = {item["merged_commit"]: item["source"]["base"] for item in state["tasks"].values()
               if item.get("merged_commit") and item.get("source")}
    pending = state.get("delivery")
    if pending and pending["action"] == "merge":
        commits[pending["candidate"]] = pending["previous"]
    if copy.base != original:
        rows = copy.git("rev-list", "--parents", "--first-parent", original + ".." + copy.base)
        for row in rows.splitlines():
            sha, *parents = row.split()
            require(parents == [commits.get(sha)], "Unrecorded private branch change")


def readback(policy, copy, tasks, network=False):
    head = copy.base
    for item in tasks:
        if item.get("merged_commit") == head:
            if item["status"] == "merged":
                head = item.get("recovery") or item["source"]["base"]
            elif item["status"] == "rolled_back":
                head = item["restored_commit"]
            break
    if "app" in policy:
        app = policy["app"]
        if "provider" in app.get("infrastructure", {}) and not network:
            return "not_checked"
        require(app_host.active(app, copy) == head, "Application host drift")
        if network:
            require(app["url"] and app_host.observe(app, copy, head)["proof"] == "pass",
                    "Application endpoints differ from expected release")
        return head
    target = policy["site"]
    local = static_host.local(target["file"])
    require(local == static_host.artifact(copy, target, head), "Published file differs from expected revision")
    if network:
        require(target.get("url"), "No public URL for private staging")
        require(static_host.observe(copy, target, head)["health"] == "pass", "Serving check failed")
    return head
