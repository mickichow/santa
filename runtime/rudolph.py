"""One authorized delivery action at a time, with durable holds for uncertain outcomes."""

import os
import secrets
import sqlite3
import time

from . import agent
from .board import apply, commit_id
from .candidate import Candidate
from .review import StaleCandidate, pin
from .rules import Invalid, require


def deliver(board, token, repo, *, project, branch, environment, driver=None, probe=None,
            execute=False, task_id=None, timeout=300):
    require(os.name == "posix" and 1 <= timeout <= 3600, "Use a bounded POSIX delivery")

    def call(op, **fields):
        return apply(board, token, dict(op=op, **fields))

    queue = call("deliveries")
    require(queue["role"] == "rudolph", "Use the delivery credential")
    target = dict(project=project, branch=branch, environment=environment)
    require(all(queue[k] == v for k, v in target.items()), "Wrong delivery target")
    if queue["pending"]:
        return dict(status="held", pending=queue["pending"])
    if queue["paused"]:
        return dict(status="paused")
    tasks = [t for t in queue["tasks"] if task_id is None or t["id"] == task_id]
    available = [t for t in tasks if t["delivery_grants"]]
    if not available:
        return dict(status="blocked" if tasks else "idle", waiting=[t["id"] for t in tasks])
    task = min(available, key=lambda t: (t["status"] != "merged", t["priority"]))
    action = task["decision"]["action"]
    meta = task["source"]
    summary = dict(id=task["id"], action=action, candidate=task["candidate"], **target)
    if not execute:
        return dict(status="preview", **summary)

    require(driver, "Supply the trusted delivery driver")
    driver = agent.executable(driver)
    if action == "deploy":
        require(probe and not os.path.samefile(driver, agent.executable(probe)),
                "Use a separate read-only live probe")
    source = Candidate(repo, project, branch)
    sha, base = task["candidate"], meta["base"]
    merged = task.get("merged_commit")
    previous = task["recovery"] or base
    run = secrets.token_hex(16)
    identity = dict(id=task["id"], version=task["version"], run=run)
    deadline = time.monotonic() + timeout
    phase = action
    lock = None

    def live():
        if lock:
            require(call("delivery_check", id=task["id"], run=run) == lock, "Reservation changed")
            return
        state = call("deliveries")
        require(not state["paused"] and not state["pending"], "Delivery changed")
        fresh = next((t for t in state["tasks"] if t["id"] == task["id"]), None)
        require(fresh and fresh["version"] == task["version"]
                and fresh["delivery_grants"] == task["delivery_grants"], "Authority changed")

    def request(program, op, **options):
        binding = dict(**target, op=op, run=run, nonce=secrets.token_hex(16))
        payload = dict(**binding, candidate=sha, base=base, tree=tree, source=meta, **options)

        def validate(response):
            nonlocal lock
            require(all(response.get(k) == v for k, v in binding.items()), "Wrong adapter response")
            if op == "deploy":
                require(response.get("revision") == merged and response.get("cache") in ("purged", "absent"),
                        "Unconfirmed deployment")
                # The driver has exited successfully. Atomically recheck pause, reservation
                # and rollback authority before accepting its bound receipt.
                lock = call("observe_release", **identity, revision=merged)

        return agent.run(program, payload, deadline, live, validate)

    def inspect(head, active=None):
        observed = request(driver, "inspect")
        require(observed["head"] == head, "Target branch moved")
        if head != base:
            require(observed["tree"] == tree, "Unreviewed merge content")
        if active:
            require(observed["active"] == active, "Unexpected active release")
        return observed

    def check(mode, revision):
        criteria = {key: task["plan"][key] for key in ("outcome", "preserve", "proof")}
        result = request(probe, "observe", mode=mode, revision=revision, criteria=criteria)
        require(result["observed"] == revision, "Live revision unknown or changed")
        fields = ("health", "outcome", "preserve", "proof") if mode == "live" else ("health",)
        checks = [result[key] for key in fields]
        require(all(x in ("pass", "fail", "unknown") for x in checks), "Invalid live findings")
        failed = [key for key in fields if result[key] == "fail"]
        require(failed or "unknown" not in checks, "Incomplete live evidence")
        fingerprint = commit_id(result["fingerprint"])
        require(len(fingerprint) == 64, "Expected a SHA-256 observation fingerprint")
        return failed, fingerprint

    def switch(previous, revision):
        response = request(driver, phase, expected=previous, revision=revision, head=merged)
        require(response["revision"] == revision and response["cache"] in ("purged", "absent"),
                "Unconfirmed release or cache state")
        inspect(merged, revision)
        return response["cache"]

    def finish(result, revision, evidence):
        live()
        saved = call("finish_delivery", **identity, result=result, revision=revision, evidence=evidence)
        return dict(status=saved["status"], revision=revision, **summary)

    try:
        if action == "merge":
            pin(source, task)
        tree = source.git("rev-parse", "--verify", sha + "^{tree}")
        if action == "merge":
            remote = inspect(base, previous)
            require(remote["candidate"] == sha and remote["ready"] is True,
                    "Unready or stale pull request")
            pin(source, task)
        else:
            inspect(merged, previous)
            problems, baseline = check("baseline", previous)
            require(not problems, "Unhealthy rollback target")
        live()
        lock = call("reserve_delivery", **identity, action=action, candidate=sha)
        if action == "merge":
            reply = request(driver, "merge", expected=base)
            revision = commit_id(reply["revision"])
            require(revision != base, "No merge")
            inspect(revision)
            return finish("merged", revision, "Target head and reviewed tree confirmed")

        cache = switch(previous, merged)
        failed, observed = check("live", merged)
        inspect(merged, merged)
        if not failed:
            return finish("live", merged, f"Health, outcome, invariant and proof passed. Cache {cache}. "
                          f"Observation {observed}")
        lock = call("begin_rollback", **identity, revision=merged,
                    evidence="Failed live checks: " + ", ".join(failed))
        phase = "rollback"
        cache = switch(merged, previous)
        problems, restored = check("restored", previous)
        require(not problems and restored == baseline, "Restoration differs from baseline")
        inspect(merged, previous)
        return finish("rolled_back", previous, f"Healthy baseline restored. Cache {cache}. Observation {restored}")
    except StaleCandidate as exc:
        # Only a local pin failure before reservation is safe to park automatically.
        reason = str(exc) + ". Replan, rebuild and review on the current base."
        call("park_candidate", id=task["id"], version=task["version"], candidate=sha, reason=reason)
        return dict(status="failed", reason=reason, **summary)
    except (ValueError, KeyError, TypeError, RecursionError, OSError, sqlite3.Error):
        if lock:
            return dict(status="held", phase=phase, run=run, **summary)
        return dict(status="preflight_failed", **summary)
