"""Plan and persist local handoffs inside the board's transaction."""

from .rules import conflict, decision, identifier, require

LANES = {"new": "santa", "ready": "workshop", "review": "reviewer"}
REPLIES = {"new": {"ask", "plan"}, "ready": {"claim", "stop"}, "review": {"review", "begin_review", "finish_review"}}
MEMBER_ROLES = set(LANES.values()) | {"elves"}


def register(state, name, role, fingerprint):
    identifier(name)
    require(role in MEMBER_ROLES, "Expected elves, santa, workshop or reviewer")
    require(fingerprint not in state["keys"], "Key already registered")
    members = state.setdefault("members", {})
    require(all(n.casefold() != name.casefold() for n in members), "Name already registered")
    members[name] = role
    if role not in state.setdefault("managed", []):
        state["managed"].append(role)
    state["keys"][fingerprint] = "member:" + name
    return dict(name=name, role=role)


def retire(state, name):
    members = state.get("members", {})
    require(identifier(name) in members, "Unknown member")
    require(not any(t.get("worker") == name for t in state["tasks"].values()),
            "Stop and reset active work before retirement")
    role = members.pop(name)
    state["keys"] = {k: v for k, v in state["keys"].items() if v != "member:" + name}
    return dict(name=name, role=role)


def actor(state, fingerprint):
    principal = state["keys"].get(fingerprint)
    require(principal is not None, "Invalid board credential")
    if principal.startswith("member:"):
        name = principal.split(":", 1)[1]
        return state["members"][name], name
    return principal, None


def current(state, now):
    """Reservations expire. Started work stays locked until a real transition."""
    if state["paused"]:
        return {}
    result = {}
    for key, offer in state.get("offers", {}).items():
        task = state["tasks"][key]
        if (offer["expires"] <= now or offer["version"] != task["version"]
                or state["members"].get(offer["worker"]) != offer["role"]):
            continue
        if task["status"] == "ready":
            gate = decision(state, task, now)
            if not gate["allowed"] or gate["grant"] != offer["grant"]:
                continue
        result[key] = offer
    return result


def inbox(state, name, now):
    require(name is not None, "Use a named worker key")
    active = next((t for t in state["tasks"].values() if t.get("worker") == name), None)
    offer = next((o for o in current(state, now).values() if o["worker"] == name), None)
    task = state["tasks"][offer["id"]] if offer else active
    parents = {k: state["tasks"][k].get("merged_commit") for k in task["depends_on"]} if task else {}
    gate = decision(state, task, now) if task else None
    if gate and gate["grant"] and isinstance(state["grants"][gate["grant"]].get("scope"), list):
        gate["work_set"] = True
    return dict(project=state["project"], branch=state["branch"], role=state["members"][name],
                parents=parents, worker=name, paused=state["paused"], offer=offer, task=task,
                decision=gate)


def check_worker(state, task, role, name, op, ticket, now):
    """A ticket is a freshness check. The member key authenticates its recipient."""
    if op in ("submit", "checkpoint") or (op == "stop" and task["status"] == "working"):
        require(task.get("worker") == name and ticket is None, "Different Workshop worker")
        return
    lane = LANES.get(task["status"])
    if op == "escalate" and name is not None:
        offer = current(state, now).get(task["id"])
        require(task.get("worker") == name or (offer and offer["worker"] == name),
                "May only escalate assigned tasks")
        return
    if role == "owner":
        require(ticket is None, "Owner commands do not use tickets")
        return
    if name is None and (role not in state.get("managed", []) or op == "escalate"):
        require(ticket is None, "This lane is manual")
        return
    require(role == lane and op in REPLIES.get(task["status"], set()),
            "Use the assigned lane and action")
    offer = current(state, now).get(task["id"])
    require(offer and offer["worker"] == name and type(ticket) is int and ticket == offer["ticket"],
            "A current ticket and its named worker key are required")


def schedule(state, now, *, commit):
    members = state.get("members", {})
    tasks = state["tasks"]
    offers = current(state, now)
    counter = state.get("ticket", 0)
    cursor = state.get("cursor", {}).copy()
    busy = {t["worker"] for t in tasks.values() if t.get("worker")}
    busy.update(o["worker"] for o in offers.values())
    waiting, created = [], []
    # Python's stable sort preserves board insertion order for equal priorities.
    ordered = sorted(tasks.values(), key=lambda t: t["priority"])
    for task in ordered:
        key, status = task["id"], task["status"]
        if key in offers or status == "live":
            continue
        gate = decision(state, task, now)
        role = LANES.get(status)
        reasons = list(gate["blockers"])
        if status == "review" and task.get("review_hold"):
            reasons.append("review_evidence_needed")
        if not role:
            reasons.append(status)
        if role == "workshop":
            reasons.extend("reserved:" + other for other, offer in offers.items()
                           if offer["role"] == role and conflict(task, tasks[other]))
        pool = [n for n, lane in members.items() if lane == role]
        if role and not pool:
            reasons.append("no_workers:" + role)
        if not reasons:
            start = cursor.get(role, 0) % len(pool)
            order = pool[start:] + pool[:start]
            worker = next((n for n in order if n not in busy), None)
            if worker is None:
                reasons.append("at_capacity:" + role)
        if reasons:
            waiting.append(dict(id=key, priority=task["priority"], status=status,
                                risk=gate["risk"], reasons=reasons))
            continue
        busy.add(worker)
        counter += 1
        cursor[role] = pool.index(worker) + 1
        expires = now + state.get("lease_seconds", 300)
        grant = gate["grant"] if role == "workshop" else None
        if grant:
            expires = min(expires, state["grants"][grant]["expires"])
        offer = dict(id=key, version=task["version"], worker=worker, role=role,
                     priority=task["priority"], expires=expires, grant=grant)
        if commit:
            offer["ticket"] = counter
        offers[key] = offer
        created.append(offer)
    previous = state.get("offers", {})
    removed = [o["ticket"] for k, o in previous.items() if o != offers.get(k)]
    if commit and (created or removed):
        state.update(offers=offers, ticket=counter, cursor=cursor)
    return dict(project=state["project"], paused=state["paused"], preview=not commit,
                offers=list(offers.values()), waiting=waiting, created=created, removed=removed,
                workers={name: role for name, role in members.items() if role in LANES.values()})
