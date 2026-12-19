"""Exercise the local state machine with synthetic data and separate connections."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from runtime.board import apply, init
from runtime.rules import HIGH, Invalid

PROJECT = "demo/atlas"
HEAD, MERGE = "a" * 40, "b" * 40
UNTIL = "2030-01-02T00:00:00Z"


class BoardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "board"
        init(self.root, PROJECT)
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def call(self, role, op, **args):
        token = (self.root / (role + ".key")).read_text().strip()
        return apply(self.root, token, dict(op=op, **args), clock=lambda: self.now)

    def show(self, key="A"):
        return self.call("wish", "show", id=key)

    def add(self, key="A", requester="editor"):
        return self.call("wish", "add", id=key, title="Correct Help label", requester=requester, priority=2)

    def plan(self, key="A", **overrides):
        data = dict(id=key, version=self.show(key)["version"], kind="copy", isolated=True,
                    reversible=True, effects=[], files=["docs/" + key + ".md"],
                    depends_on=[], proof="Read the heading", preserve="Same link", outcome="Show Help")
        return self.call("santa", "plan", **(data | overrides))

    def grant(self, **overrides):
        data = dict(id="G", project=PROJECT, requester="editor", scope="docs", kind="copy",
                    actions=["work", "merge", "deploy"], until=UNTIL)
        return self.call("owner", "grant", **(data | overrides))

    def approve(self, action="work", **overrides):
        data = dict(id="A", project=PROJECT, version=self.show()["version"], approval="once",
                    action=action, until=UNTIL)
        return self.call("owner", "approve", **(data | overrides))

    def claim(self, key="A", version=2):
        return self.call("workshop", "claim", id=key, version=version)

    def submit(self, **overrides):
        data = dict(id="A", candidate=HEAD, version=3, files=["docs/A.md"], effects=[])
        return self.call("workshop", "submit", **(data | overrides))

    def review(self, role="reviewer", **overrides):
        data = dict(id="A", version=4, candidate=HEAD, result="verified", evidence="Heading matches")
        return self.call(role, "review", **(data | overrides))

    def merge(self, **overrides):
        data = dict(id="A", version=5, candidate=HEAD, branch="main",
                    merged_commit=MERGE, evidence="Target branch inspected")
        return self.call("rudolph", "record_merge", **(data | overrides))

    def live(self, **overrides):
        data = dict(id="A", version=6, merged_commit=MERGE, environment="production",
                    evidence="Observed Help on the deployed version")
        return self.call("rudolph", "record_live", **(data | overrides))

    def ready(self):
        self.add()
        self.plan()
        self.grant()

    def test_complete_delivery_and_audit(self):
        self.ready()
        self.assertEqual(self.claim()["status"], "working")
        self.assertEqual(self.submit()["status"], "review")
        self.assertEqual(self.review()["status"], "verified")
        self.assertEqual(self.merge()["status"], "merged")
        self.assertEqual(self.live()["status"], "live")
        self.assertRaises(Invalid, self.live)
        history = self.call("owner", "history")
        self.assertEqual([e["status"] for e in history if e["status"]],
                         ["new", "ready", "working", "review", "verified", "merged", "live"])
        self.assertEqual(history[-1]["grant_used"], "G")
        self.assertNotIn("keys", self.call("wish", "list"))

    def test_no_default_authority_or_role_injection(self):
        self.add()
        self.assertRaises(Invalid, self.claim, version=1)
        self.assertFalse(self.plan()["decision"]["allowed"])
        self.assertRaises(Invalid, self.claim)
        self.assertRaises(Invalid, self.call, "wish", "history")
        self.assertRaises(Invalid, self.call, "workshop", "pause")
        self.assertRaises(Invalid, self.call, "wish", "show", id="A", actor="owner")
        self.assertRaises(Invalid, apply, self.root, "invalid", {"op": "list"})
        self.assertRaises(FileExistsError, init, self.root, PROJECT)

    def test_question_does_not_block_others(self):
        self.ready()
        self.call("santa", "ask", id="A", version=2, question="Which label?")
        self.assertEqual(self.show()["status"], "needs_answer")
        self.assertRaises(Invalid, self.claim, version=3)
        self.add("B")
        self.plan("B")
        self.claim("B")
        self.call("wish", "answer", id="A", version=3, answer="Help")
        self.assertEqual(self.show()["answers"][0]["answer"], "Help")
        self.assertEqual(self.show()["status"], "new")
        self.assertRaises(Invalid, self.claim, version=4)

    def test_joint_work_grant_is_exact_revocable_and_local(self):
        self.add()
        pair = ["src/code.py","tests/test_code.py"]
        self.grant(scope=pair,actions=["work"])
        for files in (pair[:1],pair+["more.py"],[pair[0]+"/child",pair[1]]):
            self.assertFalse(self.plan(files=files)["decision"]["allowed"])
        self.assertTrue(self.plan(files=pair[::-1])["decision"]["allowed"])
        self.claim(version=self.show()["version"])
        self.assertRaises(Invalid,self.submit,version=self.show()["version"],files=pair[:1])
        self.call("owner","revoke",id="G")
        self.assertRaises(Invalid,self.submit,version=self.show()["version"],files=pair)

    def test_joint_grant_rejects_high_risk_aliases_and_delivery(self):
        pair = ["src/code.py","tests/test_code.py"]
        for bad in [pair[:1],pair*2,["A","a"],["a","../b"],["a","**"]]:
            self.assertRaises(Invalid,self.grant,scope=bad,actions=["work"])
        self.assertRaises(Invalid,self.grant,scope=pair)
        self.grant(scope=pair,actions=["work"])
        self.add()
        self.assertFalse(self.plan(files=pair,effects=["payments"])["decision"]["allowed"])

    def test_grant_scope_and_strict_validation(self):
        self.add()
        self.plan()
        for bad in [{"scope": "."}, {"scope": "docs/../other"}, {"scope": "/docs"},
                    {"scope": "docs/*"}, {"scope": "docs\\"}, {"scope": "docs//x"},
                    {"actions": ["publish"]}, {"actions": []}, {"project": "demo/other"},
                    {"kind": "access"}, {"until": "2029-01-01T00:00:00Z"}]:
            with self.subTest(bad=bad):
                self.assertRaises(Invalid, self.grant, **bad)
        self.grant(actions=["work"])
        for files in (["docs-old/f.md"], ["docs/f.md", "other/g.md"]):
            self.assertFalse(self.plan(files=files)["decision"]["allowed"])
        self.add("B", "stranger")
        self.assertFalse(self.plan("B")["decision"]["allowed"])
        self.assertFalse(self.plan(kind="layout")["decision"]["allowed"])

    def test_unknown_and_sensitive_changes_never_inherit_low_grant(self):
        self.ready()
        for effect in HIGH:
            with self.subTest(effect=effect):
                self.add(effect)
                decision = self.plan(effect, effects=[effect])["decision"]
                self.assertEqual(decision["risk"], "high")
                self.assertFalse(decision["allowed"])
        for i, file in enumerate(["docs/login.js", "docs/manageRoles.js", "docs/payments.md",
                                  "docs/.github/workflows/test.yml", "docs/schema.sql"]):
            key = "S" + str(i)
            self.add(key)
            self.assertEqual(self.plan(key, files=[file])["decision"]["risk"], "high")
        self.assertRaises(Invalid, self.plan, effects=["not_real"])
        self.assertRaises(Invalid, self.plan, isolated="false")
        self.assertEqual(self.plan(isolated=False)["decision"]["risk"], "medium")
        self.assertEqual(self.plan(reversible=False)["decision"]["risk"], "high")
        self.assertFalse(self.plan()["decision"]["allowed"])

    def test_manual_approval_expires_on_change_and_is_action_specific(self):
        self.add()
        self.plan(effects=["access"])
        self.assertRaises(Invalid, self.approve, project="demo/wrong")
        self.assertRaises(Invalid, self.approve, "merge")
        self.approve()
        self.assertTrue(self.show()["decision"]["allowed"])
        self.assertFalse(self.plan(outcome="Changed")["decision"]["allowed"])
        self.approve(approval="twice")
        self.claim(version=3)
        self.submit(version=4)
        self.review(version=5)
        self.assertRaises(Invalid, self.merge, version=6)
        self.approve("merge", approval="merge-once")
        self.merge(version=6)
        self.assertRaises(Invalid, self.live, version=7)

    def test_expiry_revocation_pause_and_recovery(self):
        self.ready()
        self.call("owner", "pause")
        self.assertFalse(self.show()["decision"]["allowed"])
        self.assertRaises(Invalid, self.claim)
        self.call("owner", "resume")
        self.claim()
        self.call("owner", "revoke", id="G")
        self.assertRaises(Invalid, self.submit)
        self.call("owner", "reset", id="A", version=3, reason="Interrupted")
        self.plan()
        self.assertFalse(self.show()["decision"]["allowed"])
        self.grant(id="G2")
        self.now += timedelta(days=1)
        self.assertFalse(self.show()["decision"]["allowed"])
        self.assertRaises(Invalid, self.claim, version=5)

    def test_dependency_graph_and_release(self):
        self.ready()
        self.add("B")
        self.add("C")
        self.plan("B", depends_on=["A"])
        self.plan("C", depends_on=["B"])
        for bad in (["A"], ["C"], ["missing"], ["B", "B"]):
            self.assertRaises(Invalid, self.plan, depends_on=bad)
        self.assertEqual(self.show()["version"], 2)
        self.assertRaises(Invalid, self.claim, "B")
        self.claim()
        self.submit()
        self.review()
        self.assertEqual(self.show("B")["decision"]["blockers"], ["dependency:A"])
        self.merge()
        self.claim("B")
        self.assertRaises(Invalid, self.claim, "C")

    def test_concurrent_claim_and_cross_task_collision(self):
        self.ready()
        self.add("B")
        self.plan("B", files=["docs/a.md"])
        def compete(key):
            try:
                return self.claim(key)["id"]
            except Invalid:
                return None
        with ThreadPoolExecutor(4) as pool:
            wins = list(pool.map(compete, ["A", "B", "A", "B"]))
        self.assertEqual(sum(bool(x) for x in wins), 1)
        self.assertEqual(len([e for e in self.call("owner", "history") if e["status"] == "working"]), 1)

    def test_new_path_and_risk_force_replanning(self):
        self.ready()
        self.claim()
        held = self.submit(files=["docs/A.md", "src/login.js"], effects=["access"])
        self.assertEqual(held["status"], "new")
        self.assertNotIn("candidate", held)
        self.assertIn("access", held["decision"]["reasons"])
        self.assertRaises(Invalid, self.review)
        self.assertFalse(self.plan()["decision"]["allowed"])

    def test_failed_review_does_not_unlock_merge(self):
        self.ready()
        self.claim()
        self.submit()
        self.assertRaises(Invalid, self.review, "workshop")
        self.assertRaises(Invalid, self.review, candidate=MERGE)
        self.assertRaises(Invalid, self.review, result="supplied")
        self.assertRaises(Invalid, self.review, evidence="")
        self.review(result="failed")
        self.assertRaises(Invalid, self.merge)
        self.assertEqual(self.show()["status"], "failed")
        self.assertNotIn("candidate", self.plan())

    def test_delivery_matches_target_and_commit(self):
        self.ready()
        self.claim()
        self.submit()
        self.review()
        self.assertRaises(Invalid, self.merge, candidate=MERGE)
        self.assertRaises(Invalid, self.merge, branch="other")
        self.assertRaises(Invalid, self.merge, merged_commit="unverified")
        self.merge()
        self.assertRaises(Invalid, self.live, environment="test")
        self.assertRaises(Invalid, self.live, merged_commit=HEAD)
        self.live()

    def test_cli_persistence_and_error_contract(self):
        self.ready()
        cmd = [sys.executable, "-m", "runtime", "call", str(self.root), str(self.root / "workshop.key")]
        result = subprocess.run(cmd, input='{"op":"claim","id":"A","version":2}', text=True,
                                capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["status"], "working")
        self.assertEqual(self.show()["version"], 3)
        stale = subprocess.run(cmd + ['{"op":"claim","id":"A","version":2}'],
                               text=True, capture_output=True)
        self.assertEqual(stale.returncode, 1)
        self.assertIn("Stale", json.loads(stale.stderr)["error"])

    def test_medium_grant_is_limited_to_work(self):
        self.add()
        self.plan(kind="feature")
        self.assertRaises(Invalid, self.grant, kind="feature")
        self.grant(kind="feature", actions=["work"])
        self.assertEqual(self.show()["decision"]["risk"], "medium")
        self.claim()
        self.submit()
        self.review()
        self.assertFalse(self.show()["decision"]["allowed"])
        self.assertRaises(Invalid, self.merge)

    def test_escalation_before_delivery_invalidates_release_authority(self):
        self.ready()
        self.claim()
        self.submit()
        self.review()
        self.merge()
        held = self.call("rudolph", "escalate", id="A", version=6,
                         effects=["personal_data"], reason="Sensitive impact found")
        self.assertEqual(held["status"], "merged")
        self.assertEqual(held["decision"]["risk"], "high")
        self.assertRaises(Invalid, self.live, version=7)
        self.approve("deploy")
        self.live(version=7)

    def test_reviewer_can_stop_work_without_waiting_for_new_code(self):
        self.ready()
        self.claim()
        self.submit()
        self.call("reviewer", "escalate", id="A", version=4, effects=["security"],
                  reason="Access change requires review")
        self.assertRaises(Invalid, self.review, version=5)
        self.assertFalse(self.plan()["decision"]["allowed"])

    def test_standing_grant_works_across_matching_tasks_only(self):
        self.ready()
        self.add("B")
        self.plan("B")
        self.claim()
        self.claim("B")
        self.call("owner", "revoke", id="G")
        for key in ("A", "B"):
            self.assertIn("work_authority_lost", self.show(key)["decision"]["blockers"])

    def test_time_and_board_boundaries(self):
        self.ready()
        self.claim()
        self.now += timedelta(days=2)
        self.assertRaises(Invalid, self.submit)
        other = self.root.parent / "other"
        init(other, "demo/other")
        self.assertRaises(Invalid, apply, other, (self.root / "owner.key").read_text().strip(),
                          {"op": "list"})

    def test_title_can_raise_risk_but_cannot_grant_access(self):
        item = self.call("wish", "add", id="A", title="Change payment settings", requester="editor")
        self.assertEqual(item["priority"], 3)
        self.grant()
        held = self.plan()
        self.assertIn("payments", held["decision"]["reasons"])
        self.assertFalse(held["decision"]["allowed"])

    def test_default_board_demo(self):
        result = subprocess.run([sys.executable, "-B", "-m", "runtime.demo"], check=True,
                                capture_output=True, text=True)
        for expected in ("dependency:W1", "approval:work", "approval:deploy", "W2  working"):
            self.assertIn(expected, result.stdout)
