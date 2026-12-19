"""One bounded agent session or host check. Data enters through stdin only."""

import json
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryDirectory
import time

from .candidate import LIMIT
from .rules import Invalid, require


def executable(program):
    path = Path(program)
    require(path.is_absolute() and path.is_file() and os.access(path, os.X_OK),
            "Use an absolute executable path")
    return str(path)


def edit_schema(*, localized=False):
    fields = ["path", "old", "new"] if localized else ["path", "content"]
    edit = dict(type="object", additionalProperties=False, required=fields,
                properties={k: {"type": "string"} for k in fields})
    return dict(type="object", additionalProperties=False, required=["edits", "effects"],
                properties={"edits": dict(type="array", items=edit),
                            "effects": dict(type="array", items={"type": "string"})})


def codex_command(binary, folder, model, schema):
    (folder / "response.json").write_text(json.dumps(schema or edit_schema()))
    return [binary, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--ignore-user-config", "--no-subagents", "--disable", "apps", "--disable", "plugins",
            "--disable", "hooks", "--disable", "shell_tool", "--disable", "unified_exec",
            "--disable", "memories", "--disable", "external_agent_memory_import",
            "-c", 'web_search="disabled"', "--output-schema", "response.json",
            "--output-last-message", "reply.json", *(["--model", model] if model else []), "-"]


def run(program, payload, deadline, live, on_reply=None, *, codex=False, model=None, schema=None):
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
        require(time.monotonic() <= deadline, "Time budget exhausted")
        require(child.returncode == 0, "Process failed")
        require(output.is_file() and not output.is_symlink() and output.stat().st_size <= 4 * LIMIT,
                "Invalid reply file")
        reply = json.loads(output.read_text(encoding="utf-8"))
        require(isinstance(reply, dict), "Expected one JSON object")
        if on_reply is not None:
            on_reply(reply)
        live()
        return reply


def changes(reply, before):
    require(set(reply) == {"edits", "effects"} and type(reply["edits"]) is list,
            "Expected edits and effects")
    result = {}
    for edit in reply["edits"]:
        require(isinstance(edit, dict) and set(edit) == {"path", "content"}, "Invalid edit")
        path, content = edit["path"], edit["content"]
        require(isinstance(path, str) and path in before and path not in result, "Invalid edit path")
        require(isinstance(content, str) and "\0" not in content, "Expected text")
        result[path] = content
    return {path: value for path, value in result.items() if value != before[path]}


class EditConflict(Invalid):
    """The proposed changes cannot be located exactly in the approved snapshot."""


def replacements(reply, before):
    """Match against one immutable snapshot. Ambiguous, stale and overlapping edits fail closed."""
    require(set(reply) == {"edits", "effects"} and type(reply["edits"]) is list
            and len(reply["edits"]) <= 64, "Expected bounded replacements")
    spans = {}
    for edit in reply["edits"]:
        require(isinstance(edit, dict) and set(edit) == {"path", "old", "new"}
                and all(isinstance(v, str) and "\0" not in v for v in edit.values()), "Invalid replacement")
        name, old, new = edit["path"], edit["old"], edit["new"]
        text = before.get(name)
        require(text is not None and old.strip() and old != new, "Expected an existing target and exact anchor")
        start = text.find(old)
        if start < 0 or start != text.rfind(old):
            raise EditConflict("A replacement did not match exactly once in the original")
        spans.setdefault(name, []).append((start, start + len(old), new))
    result = {}
    for name, changes in spans.items():
        parts = []
        cursor = 0
        for start, end, value in sorted(changes):
            if start < cursor:
                raise EditConflict("Replacement ranges overlap")
            parts.extend((before[name][cursor:start], value))
            cursor = end
        parts.append(before[name][cursor:])
        revised = "".join(parts)
        if revised != before[name]:
            result[name] = revised
    return result
