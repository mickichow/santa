"""Pure rules for a single project. No I/O, network calls or model decisions."""

import re
from datetime import datetime, timezone

LOW = {"copy", "layout", "isolated_fix"}
MEDIUM = {"feature", "refactor", "dependency"}
HIGH = {"access", "personal_data", "payments", "schema", "outbound", "security",
        "automation", "irreversible", "unknown"}
KINDS = LOW | MEDIUM | HIGH
ACTIONS = {"ready": "work", "verified": "merge", "merged": "deploy"}
ACTIVE = {"working", "review", "verified"}
SENSITIVE = {
    "access": r"auth|access|login|password|permissions?|roles?|session|oauth|sso|adgang(?:skod(?:e|er|en)|srettigheder)?|rettighed(?:er)?|roller?|logind",
    "payments": r"payments?|billing|checkout|invoices?|stripe|refunds?|betaling(?:er|en|erne)?|betalingskort|faktura(?:er)?|refusion(?:er)?",
    "personal_data": r"pii|personal|privacy|accounts?|customers?|users?|bruger(?:e|en|ne)?|persondata|personoplysninger|kund(?:e|er)|kont(?:o|i)",
    "schema": r"db|database|migrations?|schema|sql|migrationer|databaser|dataskema",
    "outbound": r"e?mails?|mailer|sms|notifications?|webhooks?|beskeder|notifikationer|udsendelse",
    "security": r"secrets?|tokens?|credentials?|security|keys?|env|sikkerhed|nøgle(?:r)?|hemmelighed(?:er)?",
    "automation": r"github|gitlab|ci|deploy|infra|polic(y|ies)|runtime|workflows?|scripts?",
}


class Invalid(ValueError):
    """A rejected request has no effect on the board."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def text(value, limit=500):
    require(isinstance(value, str) and value.strip() and len(value) <= limit,
            "Expected nonempty bounded text")
    return value


def identifier(value):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", text(value)), "Invalid identifier")
    return value


def path(value):
    parts = text(value).split("/")
    require(all(re.fullmatch(r"[a-zA-Z0-9_.-]+", p) and p not in (".", "..")
                and not p.endswith(".") for p in parts), "Expected a literal relative repository path")
    return value


def unique(items, validate, *, allow_empty=False):
    require(isinstance(items, list) and (items or allow_empty), "Expected a list")
    result = [validate(item) for item in items]
    require(len(result) == len(set(result)), "Repeated entry")
    return result


def expiry(value, now):
    try:
        until = datetime.strptime(text(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise Invalid("Expected an expiry in UTC, e.g. 2030-01-01T00:00:00Z") from exc
    require(until > now, "Expiry must be in the future")
    return int(until.timestamp())


def sensitive(value):
    tokens = re.sub(r"([a-zæøå])([A-ZÆØÅ])", r"\1 \2", value).lower()
    return {label for label, pattern in SENSITIVE.items()
            if re.search(r"(?:^|[^a-z])(?:" + pattern + r")(?:[^a-z]|$)", tokens)}


def risk(task):
    """Apply a floor to the planner's assessment. Paths alone never prove safety."""
    if not task.get("plan"):
        if task.get("discovered"):
            return "high", sorted(task["discovered"])
        return "unknown", ["unplanned"]
    plan = task["plan"]
    reasons = set(plan["effects"]) | set(task["discovered"])
    if plan["kind"] in HIGH:
        reasons.add(plan["kind"])
    if not plan["reversible"]:
        reasons.add("irreversible")
    answers = [a["answer"] for a in task.get("answers", [])]
    for value in plan["files"] + [task["title"], plan["outcome"]] + answers:
        reasons.update(sensitive(value))
    if reasons:
        return "high", sorted(reasons)
    if plan["kind"] in MEDIUM or not plan["isolated"]:
        return "medium", [plan["kind"] if plan["kind"] in MEDIUM else "shared"]
    return "low", [plan["kind"]]


def dependencies(tasks, current, parents):
    """Adding a parent is legal only if it cannot reach the current item."""
    pending = list(parents)
    seen = set()
    while pending:
        key = pending.pop()
        require(key in tasks, "Unknown dependency: " + key)
        require(key != current, "Dependency cycle")
        if key not in seen:
            seen.add(key)
            pending.extend(tasks[key].get("depends_on", []))


def conflict(left, right):
    for field in ("files", "areas"):
        protected = {value.casefold() for value in left["plan"].get(field, [])}
        if any(value.casefold() in protected for value in right["plan"].get(field, [])):
            return True
    return False


def manual_base(state, item):
    """Manual records have no Workshop parent. Require the current recovery head."""
    if state.get("correction") and not item.get("source") and item.get("status") in ("verified", "merged"):
        return state["tasks"][state["correction"]]["merged_commit"]
    return None


def restored_base(state, item):
    """A corrective release has a Git parent and a distinct, confirmed serving baseline."""
    base = item.get("source", {}).get("base") or manual_base(state, item)
    if base:
        for prior in state["tasks"].values():
            if prior["status"] in ("rolled_back", "superseded") and prior["merged_commit"] == base:
                return prior["restored_commit"]
    return None


def reversible(item):
    return item["plan"]["reversible"] and "irreversible" not in item["discovered"]


def blockers(state, item):
    result = []
    if item["status"] in ("new", "needs_answer"):
        return result
    if item["status"] in ("verified", "merged") and item.get("source") and not reversible(item):
        result.append("manual_release_required")
    if item["status"] == "verified":
        result.extend("awaiting_deployment:" + key for key, other in state["tasks"].items()
                      if other["status"] == "merged")
    for key in item.get("depends_on", []):
        if state["tasks"][key]["status"] not in ("merged", "live"):
            result.append("dependency:" + key)
    if item["status"] == "ready":
        for key, other in state["tasks"].items():
            if other["status"] in ACTIVE and conflict(item, other):
                result.append("busy:" + key)
    return result


def matches(grant, item, action, now):
    if grant["revoked"] or grant["expires"] <= now or action not in grant["actions"]:
        return False
    if "task" in grant:
        return (grant["task"], grant["version"]) == (item["id"], item["version"])
    level, _ = risk(item)
    plan = item["plan"]
    eligible = (level == "low" or
                (level == "medium" and plan["kind"] in MEDIUM and action == "work"))
    if not eligible or item["requester"] != grant["requester"] or plan["kind"] != grant["kind"]:
        return False
    scope = grant["scope"]
    if isinstance(scope, list):
        return action == "work" and sorted(plan["files"]) == scope
    return all(f == scope or f.startswith(scope + "/") for f in plan["files"])


def decision(state, item, now):
    """Explain the next gated action without reserving it or spending a grant."""
    level, reasons = risk(item)
    action = ACTIONS.get(item["status"])
    holds = blockers(state, item)
    if state["paused"]:
        holds.append("paused")
    if item["status"] == "working":
        active = state["grants"][item["work_grant"]]
        if active["revoked"] or active["expires"] <= now:
            holds.append("work_authority_lost")
    grant = None
    if action:
        recovery = restored_base(state, item)
        parent = manual_base(state, item)
        grant = next((g["id"] for g in state["grants"].values()
                      if matches(g, item, action, now) and g.get("recovery") == recovery
                      and g.get("base") == parent), None)
        if not grant:
            holds.append("approval:" + action)
    return dict(risk=level, reasons=reasons, action=action, blockers=holds,
                grant=grant, allowed=bool(action and grant and not holds))
