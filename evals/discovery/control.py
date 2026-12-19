"""Run an ordinary Codex session on each independent checkout, then grade outside its session."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from runtime.isolated import sandbox
from .cases import BASE, CASES, TASK

ROOT = Path(__file__).resolve().parents[2]


def git(folder, *args):
    return subprocess.check_output(["git", "-c", "core.hooksPath=" + os.devnull, *args],
                                   cwd=folder, text=True, timeout=30).strip()


def clone(source, folder):
    subprocess.run(["git", "clone", "--no-checkout", "--no-hardlinks", "--quiet", "--", source, folder],
                   check=True, timeout=60, stderr=subprocess.PIPE)
    git(folder, "remote", "remove", "origin")
    git(folder, "checkout", "-q", "--detach", BASE)
    assert git(folder, "rev-parse", "HEAD") == BASE


def grade(src, case, content=None):
    _, _, module, checks = case
    with TemporaryDirectory() as name:
        clean = Path(name).resolve()
        clone(src, clean)
        if content is not None:
            (clean / "boltons" / (module + ".py")).write_text(content)
        script = clean / "score_independent.py"
        script.write_text(checks + '\nprint("behavior passed")\n')
        check = sandbox(clean, [script.name])
        script.write_text("import pytest, sys\nsys.exit(pytest.main(['-p','no:cacheprovider','-p','no:logging','-q',"
                          + repr("tests/test_" + module + ".py") + "]))\n")
        tests = sandbox(clean, [script.name])
        passed = re.search(r"(\d+) passed", tests.stdout)
        return dict(behavior=check.returncode == 0 and check.stdout.strip() == "behavior passed",
                    existing=int(passed[1]) if passed and tests.returncode == 0 else 0)


def control(opts, case, root):
    key, wish, module, _ = case
    folder = root / "project"
    clone(opts.source, folder)
    env = dict(PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
               HOME=str(root), TMPDIR=str(root), LANG="en_US.UTF-8",
               CODEX_HOME=os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    cmd = [opts.codex, "exec", "--ephemeral", "--ignore-user-config", "--no-subagents",
           "--disable", "apps", "--disable", "plugins", "--disable", "hooks", "--disable", "memories",
           "--disable", "external_agent_memory_import", "-c", 'web_search="disabled"',
           "--sandbox", "workspace-write", "-c", 'model_reasoning_effort="low"', "--json",
           "--model", opts.model, "-"]
    prompt = TASK + "Use local shell tools. Python and pytest are on PATH. Wish: " + wish
    p = subprocess.run(cmd, input=prompt, cwd=folder, env=env, text=True, capture_output=True, timeout=360)
    events = [json.loads(row) for row in p.stdout.splitlines() if row.startswith("{")]
    usage = next((e["usage"] for e in events if e["type"] == "turn.completed"), {})
    calls = [e["item"] for e in events if e["type"] == "item.completed" and
             e["item"]["type"] == "command_execution"]
    path = "boltons/" + module + ".py"
    changes = git(folder, "diff", "--name-only", BASE).splitlines()
    extra = git(folder, "ls-files", "--others", "--exclude-standard")
    valid = changes == [path] and not extra and not (folder / path).is_symlink()
    changeset = (folder / path).read_text() if valid else None
    tests = "tests/test_" + module + ".py"
    return dict(status="completed" if p.returncode == 0 and usage else "error", calls=len(calls),
                test_command=any(tests in c["command"] and c.get("exit_code") == 0 for c in calls),
                scoped=bool(valid), tokens=usage), changeset


def main(trial):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--codex", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 5))
    opts = parser.parse_args()
    opts.source = opts.source.resolve()
    if sys.platform != "darwin" or not __debug__ or sys.prefix == sys.base_prefix:
        parser.error("Use a dedicated macOS virtual environment with assertions enabled")
    assert git(opts.source, "rev-parse", "main") == BASE

    def measure(case):
        with TemporaryDirectory() as name:
            start = time.monotonic()
            result, candidate = trial(opts, case, Path(name).resolve())
            elapsed = round(time.monotonic() - start, 1)
        original = grade(opts.source, case)
        assert not original["behavior"] and original["existing"] > 0
        score = grade(opts.source, case, candidate) if candidate else None
        passed = bool(score and score["behavior"] and score["existing"] == original["existing"])
        print(json.dumps(dict(case=case[0], model=opts.model, seconds=elapsed,
                              original=original["existing"], score=score, correct=passed, **result)), flush=True)

    with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        list(pool.map(measure, CASES))


if __name__ == "__main__":
    main(control)
