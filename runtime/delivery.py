"""Transactional delivery reservations. Keep external effects outside SQLite."""

from .rules import decision, matches, require, text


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
        require(task["plan"]["reversible"], "Automatic deployment requires reversibility")
        recovery = next((g["id"] for g in state["grants"].values()
                         if matches(g, task, "rollback", now)), None)
        require(recovery, "Rollback authority required before deployment")
        keys["rollback"] = recovery
    return keys


def reserve(state, task, data, now):
    require(not state.get("delivery"), "Reconcile the current delivery first")
    require(data["candidate"] == task["candidate"], "Candidate changed")
    keys = grants(state, task, now)
    require(data["action"] in keys and data["action"] in ("merge", "deploy"), "Wrong phase")
    state["schema"] = 4
    state["delivery"] = dict(id=task["id"], version=task["version"], candidate=task["candidate"],
                             action=data["action"], run=data["run"], grants=keys,
                             previous=task["source"]["base"])
    return state["delivery"]


def pending(state, task, data, now, owner=False):
    lock = state.get("delivery")
    require(lock and lock["id"] == task["id"] and lock["version"] == task["version"]
            and lock["run"] == data["run"], "No matching delivery reservation")
    if not owner:
        require(not state["paused"], "Board paused")
        for action, key in lock["grants"].items():
            if lock["action"] == "rollback" and action != "rollback":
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
    elif (action == "rollback" or (owner and action == "deploy")) and result == "rolled_back":
        require(observed == lock["previous"], "Wrong restored revision")
        task.update(status="rolled_back", restored_commit=observed, rollback_evidence=evidence)
    else:
        require(False, "Wrong delivery result")
    task["version"] += 1
    state.pop("delivery")
