"""A trusted, single-requester text list. Stable IDs make imports replayable."""

from hashlib import sha256
from pathlib import Path
import re
import json
import tempfile

from .rules import identifier, require, text


def changes(filename, tasks, requester, *, markdown=False):
    source = Path(filename)
    require(source.is_file() and not source.is_symlink() and source.stat().st_size <= 1024 * 1024,
            "Expected a regular wish list up to 1 MiB")
    pending, seen = [], set()
    for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        bullet = markdown and line.startswith("- ")
        if bullet:
            title = text(line[2:].strip())
            label = "W-" + sha256(title.encode()).hexdigest()[:12]
            sep = True
        else:
            label, sep, title = line.partition("|")
        label, title = label.strip(), title.strip()
        require(sep and label not in seen, f"Missing separator or repeated entry at line {number}")
        seen.add(label)
        key, answer, version = label.partition("/")
        identifier(key)
        item = tasks.get(key)
        if answer:
            require(item and item["requester"] == requester and len(version) <= 10
                    and version.isascii() and version.isdecimal()
                    and str(int(version)) == version, f"Invalid answer at line {number}")
            text(title)
            previous = next((a for a in item["answers"] if a.get("version") == int(version)), None)
            if previous:
                require(previous["answer"] == title, "An imported answer changed")
                continue
            require(item["status"] == "needs_answer"
                    and item.get("question_version", item["version"]) == int(version),
                    f"Stale question at line {number}")
            pending.append(dict(op="answer", id=key, version=item["version"], answer=title))
            continue
        priority, sep, rest = title.partition("|") if not bullet else ("", "", "")
        rank = 3
        if sep:
            require(priority.strip() in ("1", "2", "3", "4", "5"), f"Invalid priority at line {number}")
            rank, title = int(priority.strip()), rest.strip()
        text(title)
        if item:
            require(item["title"] == title and item["requester"] == requester
                    and item.get("intake_priority", item["priority"]) == rank,
                    f"Imported wish changed at line {number}. Use a fresh ID for a new wish")
            continue
        pending.append(dict(op="add", id=key, title=title, priority=rank, requester=requester))
    if markdown:
        require(all(k in seen for k in tasks if re.fullmatch("W-[a-f0-9]{12}", k)),
                "Restore imported bullets before appending new wishes")
    return pending


def describe(task):
    state = task["status"]
    if state == "needs_answer":
        version = task.get("question_version", task["version"])
        return f'Waiting for an answer. {task["question"]}  Reply with {task["id"]}/{version} | your answer'
    report = task.get("review_report") or {}
    note = (" See the private review report for the finding."
            if report.get("finding") or report.get("specialist_finding") else "")
    if task.get("review_hold"):
        return "Review needs evidence. Resolve the gap and request another review." + note
    if state == "failed":
        failed = [c["observation"] for c in report.get("cases", []) if c["status"] == "failed"]
        reason = task.get("reason") or " ".join(failed)
        if reason:
            return "Failed. " + reason + note
        return "Failed." + (note or " Inspect the review.")
    if state == "superseded":
        return "Merged only. Owner confirmed the earlier release is still serving."
    if state == "rolled_back":
        detail = task.get("failed_live_check") or task.get("rollback_evidence", "Owner confirmed recovery.")
        return "Restored the previous release. " + detail
    if state in ("ready", "working") and task.get("repair") and not task["decision"]["blockers"]:
        ids = ", ".join(row["id"] for row in task["repair"]["findings"])
        return "One repair " + ("scheduled" if state == "ready" else "in progress") + ". Recheck " + ids
    if state == "working" and task.get("publication"):
        record = task["publication"]
        return (f'Reconcile publication on {record["project"]} before retry. Branch {record["branch"]}, '
                f'base {record["base"]}, candidate {record["candidate"]}.')
    if state == "live":
        return "Live and checked. " + task["merged_commit"][:12]
    holds = task["decision"]["blockers"]
    if holds == ["approval:merge"]:
        return "Verified. Awaiting merge approval."
    if holds == ["approval:work"]:
        return "Ready. Awaiting permission to start work."
    if holds:
        return state.capitalize() + ". Waiting for " + ", ".join(holds)
    return dict(new="Waiting for Santa.", ready="Ready for Workshop.", working="In progress.",
                review="Waiting for an independent review.", verified="Verified. Awaiting merge.",
                merged="Merged. Awaiting deployment and rollback clearance.")[state]


def write_status(board, tasks, status, *, markdown=False):
    scope = ""
    if markdown:
        manifest = board.parent / "sleigh.json"
        if manifest.is_file():
            policy = json.loads(manifest.read_text()).get("autopilot", {})
            if policy.get("mode") == "stage" or policy.get("destination") == "private staging":
                scope = "Private staging only. No public release. "
            elif policy.get("mode") == "application":
                scope = "Application host. Private Git branch only. "
                if status == "awaiting_staging":
                    scope += "Waiting for staging to serve the verified outbox revision. "
            elif policy.get("mode") == "site":
                scope = "Static site. Private Git branch only. "
        # Indented code keeps wish text, URLs and answers inert in Markdown viewers.
        lines = ["# Santa", "", "    " + scope + status]
        for task in tasks:
            line = f'{task["id"]} | {task["title"]} | {detail_for(task, scope)}'
            lines.append("    " + " ".join(line.split()))
        save_status(board.parent / "STATUS.md", lines)

    lines = ["Santa | " + status]
    for task in tasks:
        detail = f'{task["id"]} | {task["title"]} | {detail_for(task, scope)}'
        lines.append(" ".join(detail.split()))
    save_status(board / "status.txt", lines)


def detail_for(task, scope):
    if scope.startswith("Private") and task["status"] == "live":
        return "Staged and checked locally. " + task["merged_commit"][:12]
    return describe(task)


def save_status(dest, lines):
    body = "\n".join(lines) + "\n"
    require(not dest.is_symlink(), "Invalid status destination")
    if dest.exists() and dest.read_text(encoding="utf-8") == body:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, encoding="utf-8", delete=False) as out:
        out.write(body)
    Path(out.name).replace(dest)
