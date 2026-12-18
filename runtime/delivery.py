"""Transactional delivery reservations. Keep external effects outside SQLite."""

from .rules import decision, matches, require, restored_base, reversible, text


def eligible(task):
    report = task.get("review_report", {})
    return (report.get("verdict") == "verified" and report.get("candidate") == task.get("candidate")
            and report.get("base") == task.get("source", {}).get("base"))


def grants(state, task, now):
    gate = decision(state, task, now)
    action = gate["action"]
    require(eligible(task) and action in ("merge", "deploy") and gate["allowed"],
            "Expected an independently verified and authorized delivery")
    keys = {action: gate["grant"]}
    if action == "deploy":
        previous = restored_base(state, task)
        recovery = next((g["id"] for g in state["grants"].values()
                         if matches(g, task, "rollback", now) and g.get("recovery") == previous), None)
        require(recovery, "Rollback authority required before deployment")
        keys["rollback"] = recovery
    return keys


def reserve(state, task, data, now):
    require(not state.get("delivery"), "Reconcile the current delivery first")
    require(data["candidate"] == task["candidate"], "Candidate changed")
    keys = grants(state, task, now)
    require(data["action"] in keys and data["action"] in ("merge", "deploy"), "Wrong phase")
    state["schema"] = 5
    previous = task["source"]["base"]
    if data["action"] == "deploy":
        previous = restored_base(state, task) or previous
    state["delivery"] = dict(id=task["id"], version=task["version"], candidate=task["candidate"],
                             action=data["action"], run=data["run"], grants=keys,
                             previous=previous)
    return state["delivery"]


def pending(state, task, data, now, owner=False, observing=False):
    lock = state.get("delivery")
    require(lock and lock["id"] == task["id"] and lock["version"] == task["version"]
            and lock["run"] == data["run"], "No matching delivery reservation")
    if not owner:
        require(not state["paused"], "Board paused")
        for action, key in lock["grants"].items():
            if (lock["action"] == "rollback" or lock.get("observing") or observing) and action == "deploy":
                continue
            require(matches(state["grants"][key], task, action, now), "Delivery authority lost")
    return lock


def finish(state, task, data, now, commit_id, owner=False):
    lock = pending(state, task, data, now, owner)
    action, result = lock["action"], data["result"]
    observed, evidence = commit_id(data["revision"]), text(data["evidence"])
    if owner and result == "unchanged":
        require(action != "rollback" and observed == lock["previous"], "Reconcile the deployed revision first")
        task["discovered"] = sorted(set(task["discovered"]) | {"unknown"})
        task["reason"] = "Owner reconciliation. Fresh approval required."
    elif action == "merge" and result == "merged":
        require(observed != lock["previous"], "No merge observed")
        task.update(status="merged", merged_commit=observed, merge_evidence=evidence)
    elif action == "deploy" and result == "live":
        require(observed == task["merged_commit"], "Unexpected deployed revision")
        task.update(status="live", live_evidence=evidence)
        state.pop("correction", None)
    elif (action == "rollback" or (owner and action == "deploy")) and result == "rolled_back":
        require(observed == lock["previous"], "Wrong restored revision")
        task.update(status="rolled_back", restored_commit=observed, rollback_evidence=evidence)
        state.update(schema=5, correction=task["id"])
    else:
        require(False, "Wrong delivery result")
    task["version"] += 1
    state.pop("delivery")


def reconcile_chain(state, data, commit_id):
    """Owner attestation for a stranded legacy chain. No adapter calls or grants."""
    require(not state.get("delivery"), "Reconcile the reservation first")
    require(all(state[k] == data[k] for k in ("project", "branch", "environment")), "Wrong target")
    chain = data["chain"]
    tasks = {k: t for k, t in state["tasks"].items() if t["status"] == "merged"}
    require(isinstance(chain, list) and len(chain) == len(tasks) and tasks, "List all pending merges")
    active = commit_id(data["active"])
    evidence = text(data["evidence"])
    previous = None
    ordered = []
    for row in chain:
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] in tasks,
                "Unexpected merge")
        task = tasks.pop(row["id"])
        fields = {"id", "version", "merged_commit"}
        if task.get("source"):
            require(eligible(task), "Missing independent review")
            base = task["source"]["base"]
        else:
            # Manual records have no stored Git parent. Only the owner can attest it.
            fields.add("base")
            base = commit_id(row.get("base"))
            require(task.get("review_evidence") and task.get("merge_evidence"), "Missing manual evidence")
        require(set(row) == fields and type(row["version"]) is int and row["version"] == task["version"]
                and row["merged_commit"] == task["merged_commit"] and row["merged_commit"] not in (base, active),
                "Stale merge record")
        if previous is None:
            restored = restored_base(state, {"source": {"base": base}})
            require(active == (restored or base), "Unconfirmed serving baseline")
        else:
            require(base == previous, "Non-contiguous merge history")
        previous = task["merged_commit"]
        ordered.append(task)
    require(previous == data["head"] and previous != active, "Unexpected target head")
    require(len(ordered) > 1 or not reversible(ordered[0]), "Use normal delivery for a single release")
    for task in ordered:
        task.update(status="superseded", restored_commit=active, recovery_evidence=evidence,
                    version=task["version"] + 1)
    state.update(schema=5, correction=ordered[-1]["id"])
    return dict(status="superseded", tasks=[t["id"] for t in ordered])
