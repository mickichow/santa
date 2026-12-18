"""Offline Workshop tests with real Git, worker processes and a simulated GitHub boundary."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from runtime.board import enroll
from runtime.candidate import Candidate
from runtime.rules import Invalid
from runtime.workshop import work
from runtime.workshop_demo import AGENT, executable, prepare


class WorkshopTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.args, self.git, self.send = prepare(self.root)
        self.repo = self.args["repo"]
        self.board = self.args["board"]
        self.base = self.git("rev-parse", "main")
        self.branch = "workshop/job-1-" + self.base[:10]

    def task(self):
        return self.send("owner", "show", id="W1")

    def build(self, **kwargs):
        return work(**(self.args | kwargs))

    def script(self, source):
        return executable(self.root, "fixture", source)

    def cli(self):
        return [sys.executable, "-m", "runtime", "workshop", str(self.board),
                str(self.board / "member-north.key"), str(self.repo), "--project", "demo/atlas",
                "--agent", self.args["program"], "--check", self.args["check"]]

    def test_cli_build_preserves_index_worktree_and_hands_exact_commit_to_review(self):
        (self.repo / "scratch").write_text("private")
        self.git("add", "scratch")
        (self.repo / "labels.py").write_text("local edits")
        status = self.git("status", "--porcelain")
        with patch("runtime.workshop.publish") as publish:
            result = json.loads(subprocess.check_output(self.cli()))
            self.assertEqual(self.build()["status"], "idle")
            publish.assert_not_called()
        self.assertEqual(result["status"], "review")
        self.assertNotIn("pr", result)
        self.assertEqual(self.git("rev-parse", self.branch), result["candidate"])
        self.assertEqual(self.git("rev-parse", self.branch + "^"), self.base)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), status)
        self.assertEqual(self.git("diff", "--name-only", "main", self.branch), "labels.py")
        self.assertIn('return "1 item" if n == 1 else f"{n} items"', self.git("show", self.branch + ":labels.py"))
        self.send("member-router", "dispatch")
        review = self.send("member-check", "inbox")["task"]
        self.assertEqual(review["candidate"], result["candidate"])
        self.assertEqual(review["source"], dict(base=self.base, branch=self.branch))

    def test_other_project_worker_or_remote_cannot_start(self):
        with patch("runtime.agent.run") as start:
            self.assertRaises(Invalid, self.build, project="demo/elsewhere")
            self.assertRaises(Invalid, self.build, draft_pr="demo/elsewhere")
            self.assertRaises(Invalid, self.build, token=(self.board / "member-check.key").read_text().strip())
            self.git("remote", "set-url", "origin", "wrong")
            self.assertRaises(Invalid, self.build)
            start.assert_not_called()
        self.assertEqual(self.task()["attempts"], 0)

    def test_concurrent_processes_only_one_claim(self):
        def run():
            return subprocess.run(self.cli(), capture_output=True, timeout=20)
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(lambda i: run(), range(2)))
        self.assertEqual(sum(b'"status": "review"' in r.stdout for r in outcomes), 1)
        self.assertEqual(self.task()["attempts"], 1)

    def test_revoked_offer_never_starts(self):
        self.send("owner", "revoke", id="labels")
        with patch("runtime.agent.run") as start:
            self.assertEqual(self.build()["status"], "idle")
            start.assert_not_called()

    def test_revocation_kills_running_agent_and_holds_work(self):
        marker = self.root / "started"
        sleeper = self.script(f'import time\nopen({str(marker)!r}, "w").close()\ntime.sleep(12)')
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.build, program=sleeper, timeout=6)
            for _ in range(150):
                if marker.exists():
                    break
                time.sleep(0.02)
            self.assertTrue(marker.exists())
            self.send("owner", "revoke", id="labels")
            self.assertEqual(future.result(timeout=3)["status"], "held")
        self.assertEqual(self.task()["status"], "working")
        self.assertEqual(self.build()["status"], "occupied")
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")

    def test_timeout_and_attempt_limit_release_the_worker(self):
        result = self.build(program=self.script("import time\ntime.sleep(10)"), timeout=1)
        self.assertEqual(result["status"], "failed")
        task = self.task()
        self.send("owner", "plan", id="W1", version=task["version"], depends_on=[], **task["plan"])
        self.send("member-router", "dispatch")
        with patch("runtime.agent.run") as start:
            self.assertIn("limit", self.build(attempts=1)["reason"])
            start.assert_not_called()
        self.assertEqual(self.task()["attempts"], 1)
        self.assertEqual(self.task()["status"], "failed")
        self.assertIsNone(self.send("member-north", "inbox")["offer"])

    def test_agent_has_scoped_payload_and_filtered_environment(self):
        script = self.script('''
import json, os, sys
data = json.load(sys.stdin)
assert set(data) == {"instructions", "title", "answers", "plan", "before"}
assert list(data["before"]) == ["labels.py"]
assert "GH_TOKEN" not in os.environ and "BOARD" not in os.environ
assert not os.path.exists(".git")
''' + AGENT.replace("json.load(sys.stdin)", "data"))
        with patch.dict(os.environ, {"GH_TOKEN": "fixture", "BOARD": "fixture"}):
            self.assertEqual(self.build(program=script)["status"], "review")

    def test_outside_plan_is_held_even_if_another_edit_is_valid(self):
        script = self.script(AGENT.replace('{"path": "labels.py"', '{"path":"other","content":"x"}, {"path": "labels.py"'))
        self.assertEqual(self.build(program=script)["status"], "new")
        self.assertEqual(self.task()["decision"]["risk"], "high")
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")

    def test_followup_risk_from_check_requires_replanning(self):
        script = self.script('print(\'{"effects":["payments"]}\')')
        self.assertEqual(self.build(check=script)["status"], "new")
        self.assertEqual(self.task()["discovered"], ["payments"])

    def test_wrong_invariant_blocks_publication_and_keeps_agent_output_private(self):
        bad = self.script(AGENT.replace('source.replace', 'source.replace("1 item", "wrong").replace'))
        with patch("runtime.workshop.publish") as publish:
            result = self.build(program=bad, draft_pr="demo/atlas")
            publish.assert_not_called()
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("wrong", json.dumps(self.send("owner", "history")))
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")

    def test_missing_dependency_and_unsafe_inputs_refused(self):
        (self.repo / "link").symlink_to("labels.py")
        self.git("add", "link")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Link")
        source = Candidate(self.repo, "demo/atlas", "main")
        for path in ("link", "link/nested", ".git/config", ".env", ".github/workflows/test.yml"):
            self.assertRaises(Invalid, source.read, [path], {})
        self.assertRaises(Invalid, source.read, ["labels.py"], {"other": "a" * 40})
        self.assertEqual(source.read(["new/label.py"], {}), {"new/label.py": None})

    def test_branch_collision_never_overwrites_or_retries(self):
        self.git("branch", self.branch, "main")
        self.assertEqual(self.build()["status"], "held")
        self.assertEqual(self.git("rev-parse", self.branch), self.base)
        self.assertEqual(self.build()["status"], "occupied")

    def test_changed_base_rejected_atomically(self):
        source = Candidate(self.repo, "demo/atlas", "main")
        source.read(["labels.py"], {})
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "--allow-empty", "-qm", "Advance")
        self.assertRaises(Invalid, source.build, {"labels.py": "changed\n"}, self.branch, lambda: None)
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")

    def test_nonzero_agent_cannot_submit(self):
        failure = self.script('import sys\nprint("private diagnostics", file=sys.stderr)\nsys.exit(1)')
        self.assertEqual(self.build(program=failure)["status"], "failed")
        self.assertNotIn("private diagnostics", json.dumps(self.send("owner", "history")))

    def test_noop_does_not_create_empty_commit(self):
        noop = self.script('print(\'{"edits":[],"effects":[]}\')')
        self.assertEqual(self.build(program=noop)["status"], "failed")
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")

    def simulate(self, failure=None):
        # The transport points exclusively at a disposable bare repository.
        remote = self.root / "remote.git"
        self.git("init", "--bare", "-q", str(remote))
        self.git("push", "-q", str(remote), "main")
        source = Candidate(self.repo, "demo/atlas", "main")
        source.url = str(remote)
        requests = []

        def api(project, endpoint, data=None):
            self.assertEqual(project, "demo/atlas")
            requests.append(endpoint)
            if not endpoint:
                return dict(full_name=project)
            if endpoint.startswith("git/ref/heads/"):
                sha = self.git("--git-dir=" + str(remote), "rev-parse", endpoint[8:])
                if failure == "base":
                    sha = "0" * 40
                return dict(object=dict(sha=sha))
            self.assertEqual(endpoint, "pulls")
            self.assertEqual(data["head"], self.branch)
            self.assertEqual(data["base"], "main")
            self.assertTrue(data["draft"])
            self.assertNotIn("labels.py", json.dumps(data))
            if failure == "timeout":
                raise Invalid("Lost response")
            repo = dict(full_name=project)
            return dict(head=dict(sha=self.git("rev-parse", self.branch), ref=self.branch, repo=repo),
                        base=dict(sha=self.base, ref="main", repo=repo), number=3, draft=True)

        with patch("runtime.workshop.Candidate", return_value=source), patch("runtime.draft.github", api):
            result = self.build(draft_pr="demo/atlas")
            self.assertIn(self.build(draft_pr="demo/atlas")["status"], ("idle", "occupied"))
        self.assertEqual(self.git("--git-dir=" + str(remote), "rev-parse", "main"), self.base)
        return result, requests

    def test_explicit_draft_push_and_checked_response(self):
        result, calls = self.simulate()
        self.assertEqual(result["status"], "review")
        self.assertEqual(calls.count("pulls"), 1)
        self.assertEqual(self.task()["source"]["pr"], 3)

    def test_uncertain_publication_requires_reconciliation(self):
        result, calls = self.simulate("timeout")
        self.assertEqual(result["status"], "held")
        self.assertEqual(calls.count("pulls"), 1)
        self.assertEqual(self.task()["status"], "working")

    def test_remote_base_drift_prevents_push_and_pr(self):
        result, calls = self.simulate("base")
        self.assertEqual(result["status"], "held")
        self.assertNotIn("pulls", calls)
        remote = str(self.root / "remote.git")
        self.assertEqual(self.git("--git-dir=" + remote, "branch", "--list", "workshop/*"), "")

    def test_bad_preflight_releases_slot_without_starting_agent(self):
        with patch.object(Candidate, "read", side_effect=Invalid("Rejected")), patch("runtime.agent.run") as start:
            self.assertEqual(self.build()["status"], "failed")
            start.assert_not_called()
        self.assertEqual(self.task()["attempts"], 0)
        self.assertIsNone(self.send("member-north", "inbox")["offer"])

    def test_polling_receives_a_later_assignment(self):
        self.send("owner", "pause")
        proc = subprocess.Popen(self.cli() + ["--interval", "1"], stdout=subprocess.PIPE,
                                text=True)
        try:
            self.assertEqual(json.loads(proc.stdout.readline())["status"], "paused")
            self.send("owner", "resume")
            self.send("member-router", "dispatch")
            for _ in range(150):
                if self.task()["status"] == "review":
                    break
                time.sleep(0.05)
            self.assertEqual(self.task()["status"], "review")
            self.assertEqual(self.task()["attempts"], 1)
        finally:
            proc.terminate()
            proc.communicate(timeout=5)
