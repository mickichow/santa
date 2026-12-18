"""Cross-role regressions using disposable Git repositories and a loopback site."""

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

from runtime import agent
from runtime.board import apply
from runtime.flow import run
from runtime.flow_demo import configure, PLANNER, WISH
from runtime.review import review
from runtime.review_demo import PAGE, PROBE, REVIEWER
from runtime.rudolph import deliver
from runtime.rudolph_demo import grant, sandbox
from runtime.rules import Invalid
from runtime.workshop import work
from runtime.workshop_demo import executable


class RecoveryTest(unittest.TestCase):
    def fixture(self, *, empty=True, fault=False, wishes=WISH):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.args, self.send, self.root = stack.enter_context(sandbox(fault, empty=empty))
        self.board = self.args["board"]
        self.common = {k: self.args[k] for k in ("board", "repo", "project")}
        if empty:
            self.profile = configure(self.args, self.send, self.root, wishes=wishes)
            cfg = json.loads(self.profile.read_text())
            cfg["files"].append("about.html")
            self.profile.write_text(json.dumps(cfg))

    def key(self, name):
        return (self.board / ("member-" + name + ".key")).read_text().strip()

    def drive(self, **options):
        return list(run(self.profile, execute=True, **options))

    def step(self, **options):
        return deliver(**self.args, execute=True, **options)["status"]

    def task(self, key="W1"):
        return self.send("owner", "show", id=key)

    def plan(self, files, parents, version=1, name="W2"):
        self.send("owner", "plan", id=name, version=version, kind="copy", files=files,
                  effects=[], depends_on=parents, isolated=True, reversible=True,
                  outcome="Show Help", preserve="Keep the target", proof="Check the text")

    def second_candidate(self, name="W2", page="about.html"):
        self.send("owner", "grant", id="grant-" + name, project="demo/atlas", requester="editor",
                  kind="copy", scope=page, actions=["work", "merge", "deploy", "rollback"],
                  until="2099-01-01T00:00:00Z")
        self.send("wish", "add", id=name, requester="editor", title="Add about link")
        self.plan([page], [], name=name)
        self.send("member-router", "dispatch")
        content = PAGE.replace("Hlep", "Help")
        edit = dict(path=page, content=content)
        reply = json.dumps(dict(edits=[edit], effects=[]))
        author = executable(self.root, "author2", f"print({reply!r})")
        check = executable(self.root, "check2", f'''
import sys, json
if json.load(sys.stdin)["after"][{page!r}] != {content!r}:
    sys.exit(1)
print(json.dumps(dict(effects=[])))
''')
        built = work(**self.common, token=self.key("north"), program=author, check=check)
        self.assertEqual(built["status"], "review")
        self.send("member-router", "dispatch")
        source = PROBE.replace("index.html", page).replace(
            'baseline.replace("Hlep", "Help")', repr(content))
        probe = executable(self.root, "probe2", "baseline = None\n" + source)
        result = review(**self.common, token=self.key("check"), probe=probe,
                        program=executable(self.root, "review2", REVIEWER))
        self.assertEqual(result["status"], "verified")

    def test_pending_release_blocks_selection_and_atomic_reservation(self):
        self.fixture()
        self.drive()
        self.assertEqual(self.step(), "merged")
        self.send("owner", "revoke", id="demo-copy")
        self.second_candidate()
        task = self.task("W2")
        self.assertIn("awaiting_deployment:W1", task["decision"]["blockers"])
        with patch("runtime.agent.run") as adapter:
            self.assertEqual(self.step(), "blocked")
            self.assertEqual(self.step(task_id="W2"), "blocked")
            adapter.assert_not_called()
        self.assertRaises(Invalid, self.send, "rudolph", "reserve_delivery", id="W2",
                          version=task["version"], candidate=task["candidate"], action="merge", run="try")
        self.send("owner", "grant", id="resume", project="demo/atlas", requester="editor",
                  kind="copy", scope="index.html", actions=["deploy", "rollback"],
                  until="2099-01-01T00:00:00Z")
        self.assertEqual(self.step(), "live")
        self.assertTrue(self.task("W2")["decision"]["allowed"])

    def rollback_with_clock(self, revoke=False, change_at="begin_rollback"):
        self.fixture(empty=False, fault=True)
        grant(self.send, ["merge", "rollback"], "lasting")
        self.assertEqual(self.step(), "merged")
        now = datetime.now(timezone.utc)
        self.send("owner", "approve", id="W1", version=self.task()["version"], project="demo/atlas",
                  action="deploy", approval="short",
                  until=(now + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"))

        def adjusted(board, token, cmd):
            nonlocal now
            result = apply(board, token, cmd, clock=lambda: now)
            if cmd["op"] == change_at:
                if revoke:
                    self.send("owner", "revoke", id="lasting")
                else:
                    now += timedelta(minutes=11)
            return result

        original = agent.run

        def run_driver(program, request, deadline, live, validate):
            def receive(reply):
                nonlocal now
                if request["op"] == "deploy" and change_at == "receipt":
                    now += timedelta(minutes=11)
                validate(reply)
            return original(program, request, deadline, live, receive)

        with patch("runtime.rudolph.apply", side_effect=adjusted), patch("runtime.agent.run", side_effect=run_driver):
            return self.step()

    def test_deploy_expiry_after_begin_rollback_allows_recovery(self):
        self.assertEqual(self.rollback_with_clock(), "rolled_back")
        self.assertEqual((self.root / "active").read_text(), self.task()["source"]["base"])

    def test_rollback_revocation_still_stops_the_write(self):
        self.assertEqual(self.rollback_with_clock(revoke=True), "held")
        self.assertEqual((self.root / "active").read_text(), self.task()["merged_commit"])
        self.assertEqual(self.send("owner", "deliveries")["pending"]["action"], "rollback")

    def test_old_candidate_does_not_starve_next_wish(self):
        self.fixture()
        self.drive()
        self.second_candidate()
        self.assertEqual(self.step(task_id="W1"), "merged")
        self.assertEqual(self.step(task_id="W1"), "live")
        (self.root / "wishes.txt").write_text(WISH + "W3 | Improve the page\n")
        for _ in range(2):
            self.assertEqual(self.drive(delivery="sandbox")[-1]["status"], "idle")
            self.assertEqual(self.task("W2")["status"], "failed")
            self.assertIn("Base changed", self.task("W2")["reason"])
            self.assertEqual(self.task("W3")["status"], "needs_answer")
        self.assertEqual((self.root / "active").read_text(), self.task()["merged_commit"])

    def test_owner_reconciled_rollback_keeps_status_readable(self):
        self.fixture()
        self.drive()
        self.assertEqual(self.step(), "merged")
        original = agent.run

        def lost(program, request, *args):
            if request.get("mode") == "live":
                raise Invalid("Lost acknowledgement")
            return original(program, request, *args)

        with patch("runtime.agent.run", side_effect=lost):
            held = deliver(**self.args, execute=True)
        self.assertEqual(held["status"], "held")
        task = self.task()
        base = task["source"]["base"]
        (self.root / "active").write_text(base)
        (self.root / "cache").unlink(missing_ok=True)
        self.send("owner", "reconcile", id="W1", version=task["version"], run=held["run"],
                  result="rolled_back", revision=base, evidence="Restored by operator")
        (self.root / "wishes.txt").write_text(WISH + "W2 | Improve the page\n")
        for _ in range(2):
            self.assertEqual(self.drive()[-1]["status"], "idle")
            self.assertIn("Restored by operator", (self.board / "status.txt").read_text())
            self.assertEqual(self.task("W2")["status"], "needs_answer")

    def test_replanning_discards_only_obsolete_dependencies(self):
        self.fixture(wishes="W1 | Improve the page\n")
        self.drive()
        self.send("wish", "add", id="W2", requester="editor", title="Edit text")
        self.plan(["index.html"], ["W1"])
        self.send("owner", "reset", id="W2", version=2, reason="Reconsider dependency")
        offer = self.send("member-router", "dispatch")["offers"][0]
        self.assertEqual((offer["id"], offer["role"]), ("W2", "santa"))
        self.plan(["index.html"], ["W1"], version=3)
        self.assertIn("dependency:W1", self.task("W2")["decision"]["blockers"])
        self.assertEqual(self.send("member-router", "dispatch")["offers"], [])

    def test_full_candidate_size_checked_before_branch_or_publication(self):
        self.fixture()
        repo = self.args["repo"]
        def git(*args):
            return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", "-c",
                                            "user.name=Demo", "-c", "user.email=demo",
                                            "-c", "commit.gpgSign=false", *args], cwd=repo, text=True)
        git("checkout", "-q", "main")
        (repo / "docs").mkdir()
        for filename, size in (("a", 200), ("b", 40)):
            (repo / "docs" / filename).write_text("a" * (size * 1024 - 1) + "\n")
        git("add", "docs")
        git("commit", "-qm", "Baseline")
        self.send("owner", "grant", id="docs", project="demo/atlas", requester="editor",
                  kind="copy", scope="docs", actions=["work"], until="2099-01-01T00:00:00Z")
        self.send("wish", "add", id="W2", requester="editor", title="Expand notes")
        self.plan(["docs/a", "docs/b"], [])
        self.send("member-router", "dispatch")
        author = executable(self.root, "writer", '''
import json
edit = dict(path="docs/b", content="b" * (70 * 1024))
print(json.dumps(dict(edits=[edit], effects=[])))
''')
        with patch("runtime.workshop.publish") as publish:
            result = work(**self.common, token=self.key("north"), program=author,
                          check=str(self.root / "check-label"), draft_pr="demo/atlas")
            publish.assert_not_called()
        self.assertEqual(result["status"], "failed")
        self.assertIn("256 KiB", result["reason"])
        self.assertEqual(git("branch", "--list", "workshop/*"), "")

    def test_priority_change_does_not_invalidate_question_or_replay_answer(self):
        wishes = "A | Improve the page\n"
        self.fixture(wishes=wishes)
        self.drive()
        self.send("owner", "prioritize", id="A", version=2, priority=1)
        self.drive()
        self.assertIn("A/2 |", (self.board / "status.txt").read_text())
        (self.root / "wishes.txt").write_text(wishes + "A/2 | Clarify the payment heading\n")
        self.drive()
        self.drive()
        self.assertEqual(len(self.task("A")["answers"]), 1)
        self.assertEqual(self.task("A")["decision"]["risk"], "high")

    def test_recorded_publication_survives_lost_reply_and_restart(self):
        self.fixture()
        def lost(source, branch, candidate, live):
            record = self.task()["publication"]
            self.assertEqual((record["branch"], record["candidate"]), (branch, candidate))
            raise Invalid("Lost reply")

        with patch("runtime.workshop.publish", side_effect=lost) as publish:
            event = self.drive(draft_pr="demo/atlas")[-1]
            self.assertEqual(event["status"], "held")
            self.assertEqual(self.drive(draft_pr="demo/atlas")[-1]["status"], "occupied")
            publish.assert_called_once()
        record = self.task()["publication"]
        status = (self.board / "status.txt").read_text()
        for field in ("base", "branch", "candidate", "phase"):
            self.assertEqual(event[field], record[field])
            self.assertIn(record[field], status)
        self.assertRaises(Invalid, self.send, "member-north", "submit", id="W1",
                          version=self.task()["version"], candidate="f" * 40, files=["index.html"], effects=[])

    def test_expiry_during_live_readback_keeps_recovery_authority(self):
        self.assertEqual(self.rollback_with_clock(change_at="observe_release"), "rolled_back")
        self.assertEqual((self.root / "active").read_text(), self.task()["restored_commit"])

    def approve(self, key, action):
        return self.send("owner", "approve", id=key, version=self.task(key)["version"],
                         project="demo/atlas", action=action, approval=key + "-" + action,
                         until="2099-01-01T00:00:00Z")

    def test_after_rollback_recovery_uses_active_base_and_explicit_grants(self):
        self.fixture(fault=True)
        self.drive(delivery="sandbox")
        prior = self.task()
        self.assertEqual(prior["status"], "rolled_back")
        (self.root / "fault").unlink()
        self.second_candidate()
        self.assertEqual(self.task("W2")["source"]["base"], prior["merged_commit"])
        self.assertEqual(self.step(), "blocked")
        clearance = self.approve("W2", "merge")
        self.assertEqual(clearance["recovery"], prior["restored_commit"])
        self.assertEqual(self.step(), "merged")
        self.assertEqual(self.step(), "blocked")
        self.approve("W2", "deploy")
        self.assertEqual(self.step(), "blocked")
        self.approve("W2", "rollback")
        self.assertEqual(self.step(), "live")
        self.assertEqual((self.root / "active").read_text(), self.task("W2")["merged_commit"])

    def test_irreversible_workshop_candidate_stops_before_merge(self):
        self.fixture()
        executable(self.root, "planner", PLANNER.replace("reversible=True", "reversible=False"))
        self.drive()
        self.approve("W1", "work")
        self.drive()
        self.assertEqual(self.task()["status"], "verified")
        self.approve("W1", "merge")
        self.assertIn("manual_release_required", self.task()["decision"]["blockers"])
        self.assertEqual(self.step(), "blocked")
        self.assertIsNone(self.send("owner", "deliveries")["pending"])

    def test_pre_runner_intake_recovered_from_history_with_strict_replay(self):
        wishes = "A | Improve the page\n"
        self.fixture(wishes=wishes)
        self.drive()
        self.send("wish", "answer", id="A", version=2, answer="Edit help")
        self.send("owner", "prioritize", id="A", version=3, priority=1)
        with sqlite3.connect(self.board / "state.sqlite3") as db:
            state = json.loads(db.execute("SELECT body FROM board").fetchone()[0])
            state["schema"] = 2
            del state["tasks"]["A"]["intake_priority"]
            del state["tasks"]["A"]["answers"][0]["version"]
            db.execute("UPDATE board SET body=?", (json.dumps(state),))
        path = self.root / "wishes.txt"
        path.write_text(wishes + "A/2 | Edit help\n")
        self.assertEqual(list(run(self.profile))[0]["intake"], [])
        self.drive(steps=1)
        self.assertEqual(self.task("A")["intake_priority"], 3)
        self.assertEqual(self.task("A")["priority"], 1)
        self.assertEqual(self.task("A")["answers"][0]["version"], 2)
        path.write_text(wishes + "A/2 | Changed\n")
        self.assertRaises(Invalid, self.drive)

    def test_deploy_expiry_at_receipt_preserves_authorized_rollback(self):
        self.assertEqual(self.rollback_with_clock(change_at="receipt"), "rolled_back")
        self.assertEqual((self.root / "active").read_text(), self.task()["restored_commit"])

    def test_outdated_checkout_after_rollback_stops_before_planning(self):
        self.fixture(fault=True)
        self.drive(delivery="sandbox")
        task = self.task()
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "update-ref", "refs/heads/main",
                        task["restored_commit"], task["merged_commit"]], cwd=self.args["repo"], check=True)
        (self.root / "wishes.txt").write_text(WISH + "W2 | Improve the page\n")
        with patch("runtime.agent.run") as launch:
            self.assertEqual(self.drive(delivery="sandbox")[-1]["status"], "sync_required")
            launch.assert_not_called()
        self.assertEqual(self.task("W2")["attempts"], 0)

    def test_legacy_merge_chain_needs_bound_owner_evidence_and_fresh_release(self):
        self.fixture()
        self.drive()
        self.assertEqual(self.step(), "merged")
        self.second_candidate()
        # Restore the old two-merge state. Current controllers cannot create it.
        first, second = self.task(), self.task("W2")
        head = second["candidate"]
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "update-ref", "refs/heads/main",
                        head, first["merged_commit"]], cwd=self.args["repo"], check=True)
        with sqlite3.connect(self.board / "state.sqlite3") as db:
            state = json.loads(db.execute("SELECT body FROM board").fetchone()[0])
            state["schema"] = 4
            state["tasks"]["W2"].update(status="merged", merged_commit=head, version=second["version"] + 1)
            db.execute("UPDATE board SET body=?", (json.dumps(state),))
        chain = [{k: task[k] for k in ("id", "version", "merged_commit")}
                 for task in (first, self.task("W2"))]
        fields = dict(project="demo/atlas", branch="main", environment="sandbox", chain=chain,
                      head=head, active=(self.root / "active").read_text(),
                      evidence="Git sequence and healthy original site independently confirmed")
        self.assertRaises(Invalid, self.send, "rudolph", "reconcile_chain", **fields)
        for wrong in (dict(head=first["merged_commit"]), dict(chain=chain[:1]),
                      dict(active=head), dict(chain=chain[::-1]), dict(environment="other")):
            self.assertRaises(Invalid, self.send, "owner", "reconcile_chain", **(fields | wrong))
        self.send("owner", "reconcile_chain", **fields)
        self.assertEqual(self.task()["status"], "superseded")
        self.assertEqual(self.task("W2")["status"], "superseded")
        self.assertEqual(self.step(), "idle")
        self.second_candidate("W3", "next.html")
        self.assertEqual(self.step(), "blocked")
        self.approve("W3", "merge")
        self.assertEqual(self.step(), "merged")
        self.approve("W3", "deploy")
        self.approve("W3", "rollback")
        self.assertEqual(self.step(), "live")

    def test_irreversibility_discovered_after_merge_overrides_explicit_grants(self):
        self.fixture()
        self.drive()
        self.assertEqual(self.step(), "merged")
        task = self.task()
        self.send("owner", "escalate", id="W1", version=task["version"], effects=["irreversible"],
                  reason="Release would permanently transform records")
        self.approve("W1", "deploy")
        self.approve("W1", "rollback")
        self.assertIn("manual_release_required", self.task()["decision"]["blockers"])
        with patch("runtime.agent.run") as adapter:
            self.assertEqual(self.step(), "blocked")
            adapter.assert_not_called()
        self.assertRaises(Invalid, self.send, "rudolph", "reserve_delivery", id="W1",
                          version=self.task()["version"], candidate=task["candidate"], action="deploy", run="try")
        self.assertEqual((self.root / "active").read_text(), task["source"]["base"])

    def test_mixed_legacy_chain_requires_the_manual_git_parent(self):
        self.fixture()
        self.drive()
        self.assertEqual(self.step(), "merged")
        first = self.task()
        self.second_candidate()
        second = self.task("W2")
        head = second["candidate"]
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "update-ref", "refs/heads/main",
                        head, first["merged_commit"]], cwd=self.args["repo"], check=True)
        with sqlite3.connect(self.board / "state.sqlite3") as db:
            state = json.loads(db.execute("SELECT body FROM board").fetchone()[0])
            state["schema"] = 4
            manual = state["tasks"]["W2"]
            del manual["source"], manual["review_report"]
            manual.update(status="merged", merged_commit=head, version=second["version"] + 1,
                          review_evidence="Independent review", merge_evidence="Manual merge confirmed")
            db.execute("UPDATE board SET body=?", (json.dumps(state),))
        chain = [{k: task[k] for k in ("id", "version", "merged_commit")}
                 for task in (first, self.task("W2"))]
        fields = dict(project="demo/atlas", branch="main", environment="sandbox", chain=chain,
                      head=head, active=(self.root / "active").read_text(),
                      evidence="Git ancestry and healthy previous release confirmed")
        self.assertRaises(Invalid, self.send, "owner", "reconcile_chain", **fields)
        chain[1]["base"] = fields["active"]
        self.assertRaises(Invalid, self.send, "owner", "reconcile_chain", **fields)
        chain[1]["base"] = first["merged_commit"]
        self.send("owner", "reconcile_chain", **fields)
        self.assertEqual(self.task("W2")["status"], "superseded")
        self.assertEqual(self.step(), "idle")

    def test_manual_correction_needs_confirmed_parent_and_fresh_approvals(self):
        self.fixture(fault=True)
        self.drive(delivery="sandbox")
        prior = self.task()
        self.assertEqual(prior["status"], "rolled_back")
        # A pre-upgrade board must recover the outstanding rollback from history.
        with sqlite3.connect(self.board / "state.sqlite3") as db:
            state = json.loads(db.execute("SELECT body FROM board").fetchone()[0])
            state.pop("correction", None)
            state["schema"] = 4
            db.execute("UPDATE board SET body=?", (json.dumps(state),))

        def manual(key):
            self.send("wish", "add", id=key, requester="editor", title="Correct Help label")
            self.plan(["index.html"], [], name=key)
            ticket = self.send("member-router", "dispatch")["created"][0]["ticket"]
            self.send("member-north", "claim", id=key, version=2, ticket=ticket)
            self.send("member-north", "submit", id=key, version=3, candidate="c" * 40,
                      files=["index.html"], effects=[])
            ticket = self.send("member-router", "dispatch")["created"][0]["ticket"]
            return self.send("member-check", "review", id=key, version=4, ticket=ticket,
                             candidate="c" * 40, result="verified", evidence="Label and link checked")

        self.assertFalse(manual("W2")["decision"]["allowed"])
        commands = [("merge", "record_merge", dict(branch="main", candidate="c" * 40)),
                    ("deploy", "record_live", dict(environment="sandbox"))]
        for action, op, extra in commands:
            version = self.task("W2")["version"]
            record = dict(id="W2", version=version, merged_commit="d" * 40,
                          evidence="Confirmed target and observation", **extra)
            self.assertRaises(Invalid, self.send, "rudolph", op, **record)
            approval = dict(id="W2", version=version, approval="manual-" + action,
                            action=action, project="demo/atlas", until="2099-01-01T00:00:00Z")
            self.assertRaises(Invalid, self.send, "owner", "approve", **approval)
            self.assertRaises(Invalid, self.send, "owner", "approve", **approval, base=prior["restored_commit"])
            grant = self.send("owner", "approve", **approval, base=prior["merged_commit"])
            self.assertEqual(grant["recovery"], prior["restored_commit"])
            self.send("rudolph", op, **record)
        self.assertEqual(self.task("W2")["status"], "live")
        self.assertEqual(manual("W3")["decision"]["grant"], "demo-copy")
