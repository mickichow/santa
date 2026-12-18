"""One bounded agent session or host check. Data enters through stdin only."""

import json
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryDirectory
import time

from .candidate import LIMIT
from .rules import require


def executable(program):
    path = Path(program)
    require(path.is_absolute() and path.is_file() and os.access(path, os.X_OK),
            "Use an absolute executable path")
    return str(path)


def edit_schema():
    edit = dict(type="object", additionalProperties=False, required=["path", "content"],
                properties={"path": {"type": "string"}, "content": {"type": "string"}})
    return dict(type="object", additionalProperties=False, required=["edits", "effects"],
                properties={"edits": dict(type="array", items=edit),
                            "effects": dict(type="array", items={"type": "string"})})


def codex_command(binary, folder, model, schema):
    (folder / "response.json").write_text(json.dumps(schema or edit_schema()))
    return [binary, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--ignore-user-config", "--no-subagents", "--disable", "apps", "--disable", "plugins",
            "--disable", "hooks", "--disable", "shell_tool", "--disable", "unified_exec",
            *(["--disable", "memories", "--disable", "external_agent_memory_import"] if schema else []),
            "-c", 'web_search="disabled"', "--output-schema", "response.json",
            "--output-last-message", "reply.json", *(["--model", model] if model else []), "-"]


def run(program, payload, deadline, live, *, codex=False, model=None, schema=None):
    """Run a trusted adapter in an empty directory. Isolation is the host's responsibility."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        env = dict(PATH=os.environ["PATH"], HOME=tmp, TMPDIR=tmp, LANG="en_US.UTF-8")
        command = [program]
        output = folder / "output"
        if codex:
            command = codex_command(program, folder, model, schema)
            env["CODEX_HOME"] = os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))
            output = folder / "reply.json"
        request = folder / "input"
        request.write_text(json.dumps(payload), encoding="utf-8")
        live()
        require(time.monotonic() < deadline, "Time budget exhausted")
        with request.open("rb") as src, (folder / "output").open("wb") as dst:
            child = subprocess.Popen(command, cwd=folder, env=env, stdin=src,
                                     stdout=subprocess.DEVNULL if codex else dst,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                while child.poll() is None:
                    require(time.monotonic() < deadline, "Time budget exhausted")
                    require(not output.exists() or output.stat().st_size <= 4 * LIMIT, "Reply too large")
                    live()
                    try:
                        child.wait(timeout=0.25)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
        live()
        require(time.monotonic() <= deadline, "Time budget exhausted")
        require(child.returncode == 0, "Process failed")
        require(output.is_file() and not output.is_symlink() and output.stat().st_size <= 4 * LIMIT,
                "Invalid reply file")
        reply = json.loads(output.read_text(encoding="utf-8"))
        require(isinstance(reply, dict), "Expected one JSON object")
        return reply


def changes(reply, before):
    require(set(reply) == {"edits", "effects"} and type(reply["edits"]) is list,
            "Expected edits and effects")
    result = {}
    remaining = LIMIT
    for edit in reply["edits"]:
        require(isinstance(edit, dict) and set(edit) == {"path", "content"}, "Invalid edit")
        path, content = edit["path"], edit["content"]
        require(isinstance(path, str) and path in before and path not in result, "Invalid edit path")
        require(isinstance(content, str) and "\0" not in content, "Expected text")
        remaining -= len(content.encode())
        require(remaining >= 0, "Change too large")
        result[path] = content
    return {path: value for path, value in result.items() if value != before[path]}
