"""Automated approvals only for this pinned public fixture on disposable local boards."""

import json
import subprocess
import sys

from runtime.board import apply
from runtime.flow import run
from runtime.workshop_demo import executable
from evals.pilot.run import COUNT, counts
from .control import BASE, ROOT, git, main


def cli(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "runtime", *args], cwd=ROOT, timeout=300,
                       capture_output=True, text=True)
    data = json.loads(p.stdout)
    assert p.returncode == 0 or data["status"] == "blocked"
    return data


def santa(opts, case, root):
    _, wish, module, _ = case
    home = root / "managed"
    proposal = root / "scope.json"
    assert git(opts.source, "rev-parse", "main") == BASE
    program = executable(root, "model", "binary=" + repr(str(opts.codex)) +
                         "\nlog=" + repr(str(root / "usage")) + "\n" + COUNT)
    base = ["sleigh-ride", opts.source, "--branch", "main", "--codex", program, "--model", opts.model]
    discover = [*base, "--explore", wish]
    local = cli(*discover)
    assert local["status"] == "local" and local["revision"] == BASE
    info = dict(files=[], tests=[], events=[], approvals=["share"], scoped=False)

    def finish(status, content=None):
        return dict(**info, status=status, **counts(root)), content

    spec = cli(*discover, "--share", local["share"])
    if spec.get("status") != "proposal":
        return finish(spec["status"])
    info.update(files=spec["files"], tests=spec["tests"], proof=spec["proof"], preserve=spec["preserve"])
    proposal.write_text(json.dumps(spec))
    setup = [*base, "--proposal", proposal, "--home", home, "--pytest-python", sys.executable,
             "--allow-work", "feature", "1", "--allow-work", "isolated_fix", "1"]
    preview = cli(*setup)
    if preview["status"] != "preview":
        return finish("setup_blocked")
    assert preview["proposal"] == spec and preview["revision"] == BASE and not preview["watch"]
    assert preview["profile"]["environment"] == "sandbox" and "autopilot" not in preview
    info["approvals"].append("local_proof_and_scope")
    if cli(*setup, "--apply", preview["approval"])["status"] != "ready":
        return finish("setup_failed")
    for event in run(home / "runner.json", execute=True, steps=6):
        info["events"].append(event["status"])
    board = home / "board"
    task = apply(board, (board / "owner.key").read_text().strip(), dict(op="list"))["tasks"][0]
    info["blockers"] = task["decision"]["blockers"]
    info["risk"] = task["decision"]["reasons"]
    info["finding"] = task.get("review_report", {}).get("finding")
    info["criteria"] = task.get("review_report", {}).get("criteria")
    status = "held" if task.get("review_hold") else task["status"]
    repo = home / "checkout"
    assert git(repo, "rev-parse", "main") == BASE
    assert cli("elf-check", home)["status"] == "ready"
    if not task.get("candidate"):
        return finish(status)
    # The answer key enters only after every controller action.
    filename = "boltons/" + module + ".py"
    info["scoped"] = git(repo, "diff", "--name-only", BASE, task["candidate"]) == filename
    if not info["scoped"]:
        return finish(status)
    content = subprocess.check_output(["git", "show", task["candidate"] + ":" + filename], cwd=repo).decode()
    return finish(status, content)


if __name__ == "__main__":
    main(santa)
