"""Offline concurrency, authorization, routing and process tests for Elves."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from runtime.board import apply, enroll, init
from runtime.rules import Invalid
from runtime.watch import watch


class ElvesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "board"
        init(self.root, "demo/atlas")
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.member("elves", "router")
        self.member("workshop", "one")
        self.call("owner", "grant", id="docs", project="demo/atlas", requester="editor",
                  kind="copy", scope="docs", actions=["work", "merge"], until="2031-01-01T00:00:00Z")

    def key(self, who):
        return (self.root / (who + ".key")).read_text().strip()

    def member(self, role, name):
        enroll(self.root, self.key("owner"), role, name)

    def call(self, who, op, **args):
        return apply(self.root, self.key(who), dict(op=op, **args), clock=lambda: self.now)

    def add(self, key, priority=3):
        self.call("wish", "add", id=key, priority=priority, title="Fix the heading", requester="editor")

    def plan(self, key, **options):
        return dict(id=key, version=1, files=["docs/" + key + ".md"], depends_on=[], effects=[],
                    kind="copy", reversible=True, isolated=True, proof="Open Help", outcome="Show Help",
                    preserve="Keep link") | options

    def ready(self, key, priority=3, **options):
        self.add(key, priority)
        self.call("owner", "plan", **self.plan(key, **options))

    def dispatch(self):
        return self.call("member-router", "dispatch")

    def inbox(self, name="one"):
        return self.call("member-" + name, "inbox")

    def finish(self, offer, op="claim", **options):
        args = {k: offer[k] for k in ("id", "version", "ticket")}
        return self.call("member-" + offer["worker"], op, **(args | options))

    def test_priority_fifo_and_owner_override(self):
        self.ready("A", 4)
        self.ready("Z", 2)
        self.ready("B", 2)
        self.assertEqual(self.dispatch()["created"][0]["id"], "Z")
        self.assertRaises(Invalid, self.call, "member-router", "prioritize", id="B", version=2, priority=1)
        self.call("owner", "prioritize", id="Z", version=2, priority=5)
        self.assertIsNone(self.inbox()["offer"])
        self.assertEqual(self.dispatch()["created"][0]["id"], "B")

    def test_preview_and_idle_ticks_do_not_write(self):
        self.ready("A")
        history = self.call("owner", "history")
        preview = self.call("member-router", "queue")
        self.assertTrue(preview["preview"])
        self.assertNotIn("ticket", preview["offers"][0])
        self.assertIsNone(self.inbox()["task"])
        self.assertEqual(history, self.call("owner", "history"))
        issued = self.dispatch()
        self.assertEqual(len(issued["created"]), 1)
        self.assertEqual(self.dispatch()["created"], [])
        events = self.call("owner", "history")
        self.assertEqual(len(events), len(history) + 1)
        self.assertEqual(events[-1]["created"], issued["created"])

    def test_parallel_dispatchers_share_one_transactional_queue(self):
        self.member("elves", "second")
        self.member("workshop", "two")
        self.ready("A")
        self.ready("B")
        self.ready("C")
        with ThreadPoolExecutor(6) as pool:
            batches = list(pool.map(lambda n: self.call("member-" + n, "dispatch"),
                                    ["router", "second"] * 4))
        offers = [o for batch in batches for o in batch["created"]]
        self.assertEqual([o["id"] for o in offers], ["A", "B"])
        self.assertEqual({o["worker"] for o in offers}, {"one", "two"})
        self.assertEqual(len({o["ticket"] for o in offers}), 2)

    def test_conflicts_are_reserved_by_path_and_area(self):
        for name in ("two", "three"):
            self.member("workshop", name)
        self.ready("A", areas=["header"])
        self.ready("B", files=["docs/a.md"])
        self.ready("C", areas=["HEADER"])
        self.ready("D")
        batch = self.dispatch()
        self.assertEqual([o["id"] for o in batch["created"]], ["A", "D"])
        self.assertEqual([w["reasons"] for w in batch["waiting"]], [["reserved:A"]] * 2)
        self.finish(batch["offers"][0])
        self.assertIn("busy:A", self.dispatch()["waiting"][1]["reasons"])

    def test_skip_blocked_high_risk_and_unanswered(self):
        self.add("question", 1)
        self.call("santa", "ask", id="question", version=1, question="Which page?")
        self.ready("high", 1, effects=["access"])
        self.ready("later", 1, depends_on=["high"])
        self.ready("free", 5)
        batch = self.dispatch()
        self.assertEqual(batch["created"][0]["id"], "free")
        held = {w["id"]: w["reasons"] for w in batch["waiting"]}
        self.assertIn("needs_answer", held["question"])
        self.assertIn("approval:work", held["high"])
        self.assertIn("dependency:high", held["later"])

    def test_owner_approval_bound_to_version_survives_offer_only(self):
        self.ready("high", effects=["access"])
        self.call("owner", "approve", id="high", version=2, project="demo/atlas", action="work",
                  approval="once", until="2030-01-01T00:01:00Z")
        offer = self.dispatch()["offers"][0]
        self.assertEqual(offer["expires"], int(self.now.timestamp()) + 60)
        self.assertEqual(self.finish(offer)["work_grant"], "once")
        self.assertRaises(Invalid, self.finish, offer)

    def test_expired_ticket_rotates_and_blocks_late_worker(self):
        self.member("workshop", "two")
        self.ready("A")
        self.call("owner", "set_lease", seconds=5)
        first = self.dispatch()["offers"][0]
        self.now += timedelta(seconds=5)
        self.assertRaises(Invalid, self.finish, first)
        second = self.dispatch()["offers"][0]
        self.assertNotEqual(first["ticket"], second["ticket"])
        self.assertNotEqual(first["worker"], second["worker"])
        self.assertRaises(Invalid, self.finish, second, ticket=first["ticket"])
        self.finish(second)
        self.now += timedelta(days=1)
        self.assertFalse(self.dispatch()["offers"])
        self.assertEqual(self.inbox("two")["task"]["status"], "working")

    def test_paused_revoked_and_retired(self):
        self.ready("A")
        old = self.dispatch()["offers"][0]
        self.call("owner", "pause")
        self.assertFalse(self.dispatch()["offers"])
        self.assertRaises(Invalid, self.finish, old)
        self.call("owner", "resume")
        self.assertRaises(Invalid, self.finish, old)
        fresh = self.dispatch()["offers"][0]
        self.call("owner", "revoke", id="docs")
        self.assertIsNone(self.inbox()["offer"])
        self.assertRaises(Invalid, self.finish, fresh)
        self.call("owner", "retire", name="one")
        self.assertRaises(Invalid, self.inbox)

    def test_named_workers_cannot_bypass_assignment_or_grant(self):
        self.member("workshop", "two")
        self.ready("A")
        offer = self.dispatch()["offers"][0]
        for name in ("workshop", "member-two", "member-router"):
            self.assertRaises(Invalid, self.call, name, "claim", id="A", version=2, ticket=offer["ticket"])
        self.assertRaises(Invalid, self.call, "workshop", "claim", id="A", version=2)
        self.assertRaises(Invalid, self.call, "member-one", "list")
        self.assertRaises(Invalid, self.call, "member-router", "pause")
        self.assertRaises(Invalid, self.call, "member-one", "dispatch")
        self.assertRaises(Invalid, self.call, "member-two", "escalate", id="A", version=2,
                          effects=["access"], reason="Unassigned")
        self.finish(offer)
        self.assertRaises(Invalid, self.call, "owner", "retire", name="one")
        for name in ("workshop", "member-two"):
            self.assertRaises(Invalid, self.call, name, "submit", id="A", version=3,
                              files=["docs/A.md"], effects=[], candidate="a" * 40)

    def test_handoff_through_review_and_dependency_release(self):
        self.member("santa", "planner")
        self.member("reviewer", "judge")
        self.add("A")
        self.ready("B", priority=1, depends_on=["A"])
        plan = self.dispatch()["offers"][0]
        self.assertEqual(plan["worker"], "planner")
        self.finish(plan, "plan", **self.plan("A"))
        job = self.dispatch()["offers"][0]
        self.finish(job)
        self.call("member-one", "submit", id="A", version=3, files=["docs/A.md"],
                  candidate="a" * 40, effects=[])
        review = self.dispatch()["offers"][0]
        self.assertEqual(review["worker"], "judge")
        self.assertRaises(Invalid, self.finish, review, "review", result="verified",
                          candidate="b" * 40, evidence="Wrong candidate")
        self.finish(review, "review", result="verified", candidate="a" * 40, evidence="Heading matches")
        self.assertFalse(self.dispatch()["offers"])
        self.call("rudolph", "record_merge", id="A", version=5, branch="main",
                  candidate="a" * 40, merged_commit="b" * 40, evidence="Target inspected")
        self.assertEqual(self.dispatch()["offers"][0]["id"], "B")

    def test_watch_responds_to_new_wishes_and_resume(self):
        self.member("santa", "planner")
        ticks = []
        def change(seconds):
            ticks.append(seconds)
            if len(ticks) == 1:
                self.add("A")
            elif len(ticks) == 2:
                self.call("owner", "pause")
            elif len(ticks) == 3:
                self.call("owner", "resume")
        results = list(watch(self.root, self.key("member-router"), interval=2, ticks=5, sleep=change))
        self.assertEqual(ticks, [2] * 4)
        self.assertEqual([len(x["offers"]) for x in results], [0, 1, 0, 1])
        self.assertTrue(results[2]["paused"])
        self.assertNotEqual(results[1]["offers"][0]["ticket"], results[3]["offers"][0]["ticket"])

    def test_cli_enrollment_watch_and_inbox(self):
        def run(*args):
            return json.loads(subprocess.check_output([sys.executable, "-B", "-m", "runtime",
                                                       args[0], str(self.root), *args[1:]], text=True))
        run("enroll", str(self.root / "owner.key"), "santa", "planner")
        self.add("A")
        router = str(self.root / "member-router.key")
        self.assertTrue(run("watch", router, "--dry-run", "--once")["preview"])
        issued = run("watch", router, "--once")
        self.assertEqual(issued["created"][0]["worker"], "planner")
        self.assertEqual(run("watch", router, "--once")["created"], [])
        box = run("call", str(self.root / "member-planner.key"), '{"op":"inbox"}')
        self.assertEqual(box["offer"], issued["created"][0])

    def test_existing_board_can_opt_in_and_old_clients_fail_closed(self):
        import sqlite3
        other = self.root.parent / "legacy"
        init(other, "demo/archive")
        def schema():
            from contextlib import closing
            with closing(sqlite3.connect(other / "state.sqlite3")) as db:
                return json.loads(db.execute("SELECT body FROM board").fetchone()[0])["schema"]
        self.assertEqual(schema(), 1)
        self.assertRaises(Invalid, enroll, other, self.key("owner"), "elves", "wrong")
        self.assertFalse((other / "member-wrong.key").exists())
        owner = (other / "owner.key").read_text().strip()
        apply(other, owner, dict(op="add", id="old", title="Existing task", requester="editor"))
        enroll(other, owner, "elves", "router")
        self.assertEqual(schema(), 2)
        self.assertEqual(apply(other, owner, dict(op="show", id="old"))["version"], 1)

    def test_replanning_and_urgent_arrivals_do_not_steal_active_work(self):
        self.ready("A", priority=4)
        pending = self.dispatch()["offers"][0]
        self.call("owner", "plan", **self.plan("A", version=2, outcome="Correct heading"))
        self.assertIsNone(self.inbox()["offer"])
        self.assertRaises(Invalid, self.finish, pending)
        self.finish(self.dispatch()["offers"][0])
        self.ready("B", priority=1)
        self.assertFalse(self.dispatch()["offers"])
        self.assertRaises(Invalid, self.call, "owner", "prioritize", id="A", version=4, priority=1)
        self.call("owner", "reset", id="A", version=4, reason="Stopped worker")
        self.assertEqual(self.dispatch()["offers"][0]["id"], "B")

    def test_question_returns_to_planning_after_answer(self):
        self.member("santa", "planner")
        self.add("A")
        offer = self.dispatch()["offers"][0]
        self.finish(offer, "ask", question="Which surface?")
        self.assertFalse(self.dispatch()["offers"])
        self.call("wish", "answer", id="A", version=2, answer="Profile")
        next_offer = self.dispatch()["offers"][0]
        self.assertEqual(next_offer["version"], 3)
        self.assertEqual(self.inbox("planner")["task"]["answers"][-1]["answer"], "Profile")

    def test_lost_capacity_cannot_reenable_manual_claim(self):
        self.ready("A")
        self.dispatch()
        self.call("owner", "retire", name="one")
        self.assertRaises(Invalid, self.call, "workshop", "claim", id="A", version=2)
        self.assertIn("no_workers:workshop", self.dispatch()["waiting"][0]["reasons"])
