"""A transactional local board for a trusted host, independent of GitHub."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import delivery, elves, evidence
from .rules import (ACTIONS, ACTIVE, HIGH, KINDS, LOW, MEDIUM, Invalid, decision, dependencies,
                    expiry, identifier, manual_base, path, require, restored_base, risk, text, unique)

ROLES = ("owner", "wish", "santa", "workshop", "reviewer", "rudolph")
ADMIN = {"grant", "approve", "revoke", "pause", "resume", "reset", "escalate",
         "register", "retire", "set_lease", "prioritize", "retry_review", "reconcile", "reconcile_chain"}
WRITERS = {
    "elves": {"dispatch"},
    "owner": ADMIN | {"add", "answer", "plan", "ask"},
    "wish": {"add", "answer"},
    "santa": {"plan", "ask", "escalate"},
    "workshop": {"claim", "checkpoint", "submit", "stop", "escalate"},
    "reviewer": {"review", "escalate", "begin_review", "finish_review"},
    "rudolph": {"observe_release", "park_candidate", "record_merge", "record_live", "escalate", "reserve_delivery",
                "begin_rollback", "finish_delivery"},
}
FIELDS = {
    "add": "id title requester priority",
    "ask": "question", "answer": "answer", "reset": "reason",
    "plan": "kind files effects isolated reversible outcome proof preserve depends_on areas",
    "register": "name role fingerprint", "retire": "name", "set_lease": "seconds",
    "prioritize": "priority", "dispatch": "", "queue": "", "inbox": "",
    "escalate": "effects reason",
    "park_candidate": "candidate reason", "checkpoint": "candidate branch base",
    "stop": "reason", "claim": "", "submit": "candidate files effects",
    "review": "candidate result evidence",
    "begin_review": "candidate", "finish_review": "candidate report", "retry_review": "",
    "deliveries": "", "delivery_check": "id run", "reserve_delivery": "candidate action run",
    "observe_release": "run revision", "begin_rollback": "run revision evidence", "finish_delivery": "run revision result evidence",
    "reconcile": "run revision result evidence",
    "reconcile_chain": "project branch environment chain head active evidence",
    "record_merge": "candidate branch merged_commit evidence",
    "record_live": "merged_commit environment evidence",
    "grant": "id project requester kind scope actions until",
    "approve": "approval project action until",
    "revoke": "id", "pause": "", "resume": "",
    "list": "", "show": "id", "history": "", "grants": "",
}
TASK_OPS = {"observe_release", "park_candidate", "checkpoint", "reserve_delivery", "begin_rollback", "finish_delivery", "reconcile",
            "begin_review", "finish_review", "retry_review",
            "prioritize", "ask", "answer", "reset", "plan", "claim", "submit", "stop", "review", "escalate",
            "record_merge", "record_live", "approve"}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def init(directory, project, branch="main", environment="production", *, repair_once=False):
    """Initialize a fresh private directory. Never replace an existing board."""
    root = Path(directory)
    parts = project.split("/")
    require(len(parts) == 2 and all(identifier(p) for p in parts), "Expected owner/repository")
    state = dict(schema=1, project=project, branch=path(branch), environment=identifier(environment),
                 paused=False, tasks={}, grants={}, keys={})
    if repair_once:
        state["repair_once"] = True
    root.mkdir(mode=0o700, exist_ok=False)
    for role in ROLES:
        token = secrets.token_hex(32)
        state["keys"][digest(token)] = role
        with os.fdopen(os.open(root / (role + ".key"), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                              0o600), "w") as f:
            f.write(token + "\n")
    with closing(sqlite3.connect(root / "state.sqlite3")) as db, db:
        db.execute("CREATE TABLE board (id INTEGER PRIMARY KEY CHECK (id=1), body TEXT NOT NULL)")
        db.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("INSERT INTO board VALUES (1, ?)", (json.dumps(state),))
    return dict(project=project, branch=branch, environment=environment, roles=ROLES)


def commit_id(value):
    require(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", text(value)), "Use a full commit ID")
    return value


def effects(values):
    result = unique(values, identifier, allow_empty=True)
    require(set(result) <= HIGH, "Unknown effect. Use unknown to require owner review")
    return result


def view(state, item, now):
    return {**item, "decision": decision(state, item, now)}


def lookup(items, key):
    require(identifier(key) in items, "Unknown ID")
    return items[key]


def authorize(state, task, action, now):
    result = decision(state, task, now)
    require(result["action"] == action, "Action unavailable for this status")
    require(result["allowed"], "Blocked: " + ", ".join(result["blockers"]))
    return result["grant"]


def issue_grant(state, op, data, now):
    require(data["project"] == state["project"], "Wrong project")
    one = op == "approve"
    key = identifier(data["approval" if one else "id"])
    require(key not in state["grants"], "Grant ID already used")
    g = dict(id=key, project=state["project"], revoked=False, expires=expiry(data["until"], now))
    if one:
        task = state["tasks"][data["id"]]
        action = identifier(data["action"])
        require(action == ACTIONS.get(task["status"]) or
                (task["status"] == "merged" and action == "rollback"), "Action unavailable for this status")
        g.update(task=task["id"], version=task["version"], actions=[action])
        parent = manual_base(state, task)
        require(data.get("base") == parent and ("base" in data) == bool(parent),
                "Confirm the current Git parent for a manual correction")
        if parent:
            g["base"] = parent
        previous = restored_base(state, task)
        if previous:
            g["recovery"] = previous
    else:
        actions = unique(data["actions"], identifier)
        require(set(actions) <= set(ACTIONS.values()) | {"rollback"}, "Unsupported action")
        require(identifier(data["kind"]) in LOW | MEDIUM, "No standing grant for a high-risk kind")
        if data["kind"] in MEDIUM:
            require(actions == ["work"], "Medium risk allows standing work only")
        scope = data["scope"]
        if isinstance(scope, list):
            require(actions == ["work"] and 2 <= len(scope) <= 32, "File sets allow local work only")
            scope = sorted(unique(scope, path))
            require(len({name.casefold() for name in scope}) == len(scope), "Use distinct file paths")
        else:
            scope = path(scope)
        g.update(kind=data["kind"], scope=scope, actions=actions,
                 requester=identifier(data["requester"]))
    state["grants"][key] = g
    return g


def set_plan(state, item, data):
    require(item["status"] in {"new", "ready", "failed"}, "Cannot plan in this status")
    require(identifier(data["kind"]) in KINDS, "Unknown kind")
    require(all(type(data[k]) is bool for k in ("isolated", "reversible")), "Expected booleans")
    parents = unique(data["depends_on"], identifier, allow_empty=True)
    dependencies(state["tasks"], item["id"], parents)
    item["depends_on"] = parents
    item["plan"] = dict(kind=data["kind"], files=unique(data["files"], path),
                        areas=unique(data["areas"], identifier, allow_empty=True),
                        effects=effects(data["effects"]), isolated=data["isolated"],
                        reversible=data["reversible"], outcome=text(data["outcome"]),
                        proof=text(data["proof"]), preserve=text(data["preserve"]))
    item["status"] = "ready"
    level, reasons = risk(item)
    if level == "high":
        item["discovered"] = sorted(set(item["discovered"]) | set(reasons))


def transition(state, item, op, data, now, member=None):
    status = item["status"]
    grant = None
    if op == "plan":
        set_plan(state, item, data)
    elif op == "prioritize":
        require(status in {"new", "ready", "needs_answer", "failed"}, "Cannot reprioritize active work")
        require(data["priority"] != item["priority"], "Priority unchanged")
        if status == "needs_answer":
            item.setdefault("question_version", item["version"])
        item["priority"] = data["priority"]
    elif op == "ask":
        require(status in ("new", "ready", "failed"), "Cannot ask in this status")
        item.update(status="needs_answer", question=text(data["question"]), question_version=item["version"] + 1)
    elif op == "answer":
        require(status == "needs_answer", "No open question")
        item["answers"].append(dict(question=item.pop("question"), answer=text(data["answer"]),
                                    version=item.pop("question_version", item["version"])))
        item["status"] = "new"
    elif op == "reset":
        require(status in ACTIVE or status == "ready", "Cannot reset this status")
        item.update(status="new", reason=text(data["reason"]))
    elif op == "escalate":
        require(status in ACTIVE or status in ("ready", "merged"), "Cannot escalate this status")
        reported = effects(data["effects"])
        require(reported, "Name an effect or use unknown")
        item["discovered"] = sorted(set(item["discovered"]) | set(reported))
        # Never erase a merge that already happened. Hold the remaining deployment.
        item.update(status="merged" if status == "merged" else "new", reason=text(data["reason"]))
    elif op == "claim":
        grant = authorize(state, item, "work", now)
        item.update(status="working", work_grant=grant, attempts=item["attempts"] + 1)
        if member:
            item["worker"] = member
    elif op == "checkpoint":
        require(status == "working" and member and not item.get("publication"),
                "Expected active unpublished work")
        require(not decision(state, item, now)["blockers"], "Work is blocked")
        require(not isinstance(state["grants"][item["work_grant"]].get("scope"), list),
                "A file set is local only")
        require(path(data["branch"]).startswith("workshop/"), "Invalid source branch")
        item["publication"] = dict(project=state["project"], branch=data["branch"],
                                   base=commit_id(data["base"]), candidate=commit_id(data["candidate"]),
                                   phase="publication")
    elif op == "stop":
        require(status == "working" or (status == "ready" and member), "No assigned work")
        item.update(status="failed", reason=text(data["reason"]))
    elif op == "submit":
        require(status == "working", "No active work")
        grant = item["work_grant"]
        authority = state["grants"][grant]
        require(not authority["revoked"] and authority["expires"] > now,
                "Work authority expired or revoked. Owner reset required")
        changed = unique(data["files"], path)
        extra = set(changed) - set(item["plan"]["files"])
        found = set(effects(data["effects"])) - set(item["plan"]["effects"]) - set(item["discovered"])
        candidate = commit_id(data["candidate"])
        if item.get("publication"):
            record = item["publication"]
            source = data.get("source")
            require(isinstance(source, dict) and record["candidate"] == candidate
                    and all(record[k] == source.get(k) for k in ("base", "branch")),
                    "Reconcile the recorded publication first")
        if extra or found:
            # Commit the hold instead of raising and rolling it back.
            item["discovered"] = sorted(set(item["discovered"]) | found | ({"unknown"} if extra else set()))
            item.update(status="new", reason="Scope or risk changed. Replan before continuing")
        else:
            if isinstance(authority.get("scope"), list):
                source = data.get("source", {})
                require(sorted(changed) == authority["scope"] and isinstance(source, dict) and "pr" not in source,
                        "Submit the complete local file set")
            if "source" in data:
                source = data["source"]
                require(isinstance(source, dict) and set(source) in
                        ({"branch", "base"}, {"branch", "base", "pr"}), "Invalid branch metadata")
                commit_id(source["base"])
                require(path(source["branch"]).startswith("workshop/"), "Invalid branch")
                require("pr" not in source or (type(source["pr"]) is int and source["pr"] > 0),
                        "Invalid pull request number")
                item["source"] = source
            item.pop("publication", None)
            item.update(status="review", candidate=candidate, changed=changed)
    elif op == "review":
        require(status == "review" and data["candidate"] == item["candidate"], "Wrong review candidate")
        require(not item.get("source"), "Workshop candidates require independent checks")
        require(data["result"] in ("verified", "failed"), "Only verified or failed resolves a review")
        item.update(status=data["result"], review_evidence=text(data["evidence"]))
    elif op == "retry_review":
        require(status == "review" and item.get("review_hold"), "No pending review gap")
        item.pop("review_hold")
        item.pop("review_report")
    elif op == "park_candidate":
        require(status == "verified" and delivery.eligible(item) and item["candidate"] == data["candidate"],
                "Expected the reviewed candidate")
        authorize(state, item, "merge", now)
        item.update(status="failed", reason=text(data["reason"]))
    elif op == "record_merge":
        require(not item.get("source"), "Use Rudolph for Workshop candidates")
        grant = authorize(state, item, "merge", now)
        require(data["branch"] == state["branch"] and item["candidate"] == data["candidate"],
                "Wrong branch or candidate")
        item.update(status="merged", merged_commit=commit_id(data["merged_commit"]),
                    merge_evidence=text(data["evidence"]))
    elif op == "record_live":
        require(not item.get("source"), "Use Rudolph for Workshop candidates")
        grant = authorize(state, item, "deploy", now)
        require(data["environment"] == state["environment"] and
                data["merged_commit"] == item["merged_commit"], "Wrong environment or revision")
        item.update(status="live", live_evidence=text(data["evidence"]))
        state.pop("correction", None)
    else:
        raise Invalid("Unsupported transition")
    if item["status"] != "working":
        item.pop("worker", None)
    if item["status"] == "new":
        item["depends_on"] = []
        item.pop("plan", None)
    if item["status"] in ("ready", "new", "needs_answer"):
        item.pop("repair", None)
        for field in ("candidate", "review_evidence", "changed", "work_grant", "source",
                      "review_report", "review_hold", "publication"):
            item.pop(field, None)
    if item["status"] in ("ready", "live"):
        item.pop("reason", None)
    item["version"] += 1
    return grant


def queue_repair(state, item, now):
    """Reuse only standing work authority. Missing proof or model disagreement alone cannot retry."""
    report = item["review_report"]
    failed = [row for row in report["cases"] if row["status"] == "failed"]
    if (item["attempts"] != 1 or item["source"].get("pr") or risk(item)[0] != "low"
            or not failed or any(row["status"] not in ("verified", "failed") for row in report["cases"])
            or any(value not in ("verified", "failed") for value in report["assessment"].values())):
        return
    gate = decision(state, dict(item, status="ready"), now)
    if not gate["allowed"] or gate["grant"] != item["work_grant"] or "task" in state["grants"][gate["grant"]]:
        return
    item.update(status="ready", repair=dict(candidate=item["candidate"], source=item["source"], findings=failed[:3]))
    for key in ("work_grant", "candidate", "source", "changed", "review_evidence", "review_report"):
        item.pop(key, None)


def restore_intake(db, tasks):
    """Fill missing pre-runner metadata from ordered events. Reads stay side effect free."""
    legacy = {key: t for key, t in tasks.items() if "intake_priority" not in t
              or any("version" not in answer for answer in t["answers"])}
    if not legacy:
        return
    counts = dict.fromkeys(legacy, 0)
    for row in db.execute("SELECT body FROM events ORDER BY seq"):
        cmd = json.loads(row[0])["command"]
        key = cmd.get("id")
        if key not in legacy:
            continue
        task = legacy[key]
        if cmd["op"] == "add":
            task.setdefault("intake_priority", cmd.get("priority", 3))
        elif cmd["op"] == "answer":
            index = counts[key]
            require(index < len(task["answers"]) and task["answers"][index]["answer"] == cmd["answer"],
                    "Cannot recover answers from board history")
            task["answers"][index].setdefault("version", cmd["version"])
            counts[key] += 1
    for key, task in legacy.items():
        require("intake_priority" in task and counts[key] == len(task["answers"]),
                "Incomplete intake history for " + key)


def apply(directory, token, request, *, clock=None):
    """Run one JSON command. Read decisions are advisory. Mutations recheck under lock."""
    require(isinstance(request, dict), "Expected a JSON object")
    data = request.copy()
    op = identifier(data.pop("op", None))
    require(op in FIELDS, "Unknown command")
    if op == "add":
        data.setdefault("priority", 3)
    if op in ("add", "prioritize"):
        require(type(data.get("priority")) is int and 1 <= data["priority"] <= 5, "Priority must be 1–5")
    if op == "plan":
        data.setdefault("areas", [])
    ticket = data.pop("ticket", None) if op in ("claim", "plan", "ask", "review", "stop",
                                                "begin_review", "finish_review") else None
    fields = set(FIELDS[op].split())
    if op == "approve" and "base" in data:
        fields.add("base")
    if op == "submit" and "source" in data:
        fields.add("source")
    if op in TASK_OPS:
        fields.update({"id", "version"})
    require(set(data) == fields, "Expected fields: " + ", ".join(sorted(fields)))
    database = (Path(directory) / "state.sqlite3").resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(database, uri=True, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = json.loads(db.execute("SELECT body FROM board WHERE id=1").fetchone()[0])
        require(state.get("schema") in (1, 2, 3, 4, 5), "Unsupported board schema")
        role, member = elves.actor(state, digest(token))
        moment = clock() if clock else datetime.now(timezone.utc)
        now = int(moment.timestamp())
        tasks = state["tasks"]
        if state["schema"] < 5 and op not in ("history", "grants"):
            restore_intake(db, tasks)
            if any(t["status"] == "rolled_back" for t in tasks.values()):
                # Old boards recorded the last serving change only in ordered history.
                for row in db.execute("SELECT body FROM events ORDER BY seq DESC"):
                    event = json.loads(row[0])
                    if event["status"] in ("rolled_back", "live"):
                        if event["status"] == "rolled_back":
                            state["correction"] = event["command"]["id"]
                        break
                else:
                    raise Invalid("Incomplete release history")
                state["schema"] = 5
        if op == "delivery_check":
            require(role == "rudolph", "Delivery role required")
            delivery.pending(state, lookup(tasks, data["id"]), data, now)
            return state["delivery"]
        if op == "deliveries":
            require(role in ("owner", "rudolph"), "Delivery access required")
            queue = []
            for item in tasks.values():
                if item["status"] not in ("verified", "merged") or not delivery.eligible(item):
                    continue
                try:
                    keys = delivery.grants(state, item, now)
                except Invalid:
                    keys = {}
                queue.append(view(state, item, now) | {"delivery_grants": keys,
                                                     "recovery": restored_base(state, item)})
            return {k: state[k] for k in ("project", "branch", "environment", "paused")} | {
                "role": role, "pending": state.get("delivery"), "tasks": queue}
        if op == "queue":
            require(role in ("owner", "elves"), "Owner or Elves required")
            return elves.schedule(state, now, commit=False)
        if op == "inbox":
            require(role in elves.LANES.values(), "Worker required")
            return elves.inbox(state, member, now)
        if op in ("show", "list"):
            require(member is None, "Use your assigned inbox or the queue")
        if op == "show":
            return view(state, lookup(tasks, data["id"]), now)
        if op == "list":
            return {k: state[k] for k in ("project", "branch", "environment", "paused")} | {
                "tasks": [view(state, t, now) for t in tasks.values()]}
        if op in ("history", "grants"):
            require(role == "owner", "Owner required")
            if op == "history":
                return [json.loads(row[0]) for row in db.execute("SELECT body FROM events ORDER BY seq")]
            return list(state["grants"].values())
        require(op in WRITERS[role], "Action denied for this role")
        require(not state["paused"] or op in ADMIN or op == "dispatch", "Board paused")
        grant = None
        if op in TASK_OPS:
            item = lookup(tasks, data["id"])
            require(type(data["version"]) is int and data["version"] == item["version"],
                    "Stale version. Read current state")
            elves.check_worker(state, item, role, member, op, ticket, now)
            if state.get("delivery", {}).get("id") == item["id"]:
                require(op in ("observe_release", "begin_rollback", "finish_delivery", "reconcile"),
                        "Reconcile pending delivery before changing this task")
        if op in ("record_merge", "record_live"):
            require(not state.get("delivery"), "Reconcile pending delivery first")
        if op == "reconcile_chain":
            result = delivery.reconcile_chain(state, data, commit_id)
        elif op == "reserve_delivery":
            identifier(data["run"])
            require(item.get("candidate"), "Missing candidate")
            result = delivery.reserve(state, item, data, now)
            grant = result["grants"][result["action"]]
        elif op == "observe_release":
            lock = delivery.pending(state, item, data, now, observing=True)
            require(lock["action"] == "deploy" and not lock.get("observing")
                    and data["revision"] == item["merged_commit"], "Wrong release acknowledgement")
            lock["observing"] = True
            result = lock
        elif op == "begin_rollback":
            lock = delivery.pending(state, item, data, now)
            require(lock["action"] == "deploy" and data["revision"] == item["merged_commit"],
                    "Rollback must target the observed failed release")
            lock["action"] = "rollback"
            item["failed_live_check"] = text(data["evidence"])
            grant = lock["grants"]["rollback"]
            result = lock
        elif op in ("finish_delivery", "reconcile"):
            delivery.finish(state, item, data, now, commit_id, owner=op == "reconcile")
            result = view(state, item, now)
        elif op in ("begin_review", "finish_review"):
            require(member and item.get("source") and item["status"] == "review"
                    and data["candidate"] == item["candidate"], "Expected assigned Workshop commit")
            offer = state["offers"][item["id"]]
            if op == "begin_review":
                require(not offer.get("checking"), "Review already started")
                offer["checking"] = True
                state["schema"] = max(state["schema"], 3)
            else:
                require(offer.get("checking"), "Start a fresh review first")
                evidence.record(item, data["report"], member, ticket)
            result = view(state, item, now)
            if op == "finish_review" and state.get("repair_once") and item["status"] == "failed":
                queue_repair(state, item, now)
                result = view(state, item, now) | {"review_report": result["review_report"]}
        elif op == "dispatch":
            result = elves.schedule(state, now, commit=True)
            if not result["created"] and not result["removed"]:
                return result
        elif op == "register":
            fingerprint = data["fingerprint"]
            require(re.fullmatch(r"[a-f0-9]{64}", text(fingerprint)), "Expected a SHA-256 digest")
            result = elves.register(state, data["name"], identifier(data["role"]), fingerprint)
        elif op == "retire":
            result = elves.retire(state, data["name"])
        elif op == "set_lease":
            require(type(data["seconds"]) is int and 1 <= data["seconds"] <= 86400,
                    "Lease must be between 1 and 86400 seconds")
            state["lease_seconds"] = data["seconds"]
            result = {"seconds": data["seconds"]}
        elif op == "add":
            key = identifier(data["id"])
            require(key not in tasks, "Task ID already used")
            item = dict(id=key, title=text(data["title"]), requester=identifier(data["requester"]),
                        priority=data["priority"], intake_priority=data["priority"],
                        status="new", version=1, attempts=0,
                        answers=[], discovered=[], depends_on=[])
            tasks[key] = item
            result = view(state, item, now)
        elif op in ("grant", "approve"):
            result = issue_grant(state, op, data, moment)
        elif op == "revoke":
            result = lookup(state["grants"], data["id"])
            result["revoked"] = True
        elif op in ("pause", "resume"):
            state["paused"] = op == "pause"
            result = {"paused": state["paused"]}
        else:
            grant = transition(state, item, op, data, now, member)
            result = view(state, item, now)
        # Older controllers must fail closed instead of ignoring tickets or area locks.
        if (op in ("checkpoint", "ask", "observe_release", "park_candidate")
                or (op == "prioritize" and item["status"] == "needs_answer")):
            state["schema"] = 5
        if op == "register" or (op == "plan" and data["areas"]):
            state["schema"] = max(state["schema"], 2)
        if op != "dispatch" and state.get("offers"):
            state["offers"] = elves.current(state, now)
        event = dict(at=moment.isoformat(), role=role, member=member, command=request, grant_used=grant,
                     status=result.get("status"), version=result.get("version"))
        if op == "dispatch":
            event.update(created=result["created"], removed=result["removed"])
        db.execute("UPDATE board SET body=? WHERE id=1", (json.dumps(state),))
        db.execute("INSERT INTO events(body) VALUES (?)", (json.dumps(event),))
        return result


def enroll(directory, owner_token, role, name):
    """Provision one named slot. Only the key fingerprint enters the database."""
    identifier(name)
    apply(directory, owner_token, {"op": "grants"})  # Authenticate before creating a key file.
    target = Path(directory) / ("member-" + name + ".key")
    token = secrets.token_hex(32)
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(token + "\n")
    try:
        return apply(directory, owner_token, dict(op="register", name=name, role=role,
                                                   fingerprint=digest(token)))
    except (Invalid, sqlite3.Error):
        target.unlink()
        raise
