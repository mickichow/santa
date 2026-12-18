"""Offline Git and HTTP delivery, authorization, readback and recovery checks."""

from contextlib import ExitStack
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from runtime import agent
from runtime.rudolph import deliver
from runtime.rudolph_demo import grant, sandbox
from runtime.rules import Invalid


class DeliveryTest(unittest.TestCase):
    def fixture(self, fault=False, actions=("merge", "deploy", "rollback")):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.args, self.send, self.folder = stack.enter_context(sandbox(fault))
        if actions:
            grant(self.send, list(actions))
        self.base = self.task()["source"]["base"]
        self.sha = self.task()["candidate"]

    def task(self):
        return self.send("owner", "show", id="W1")

    def queue(self):
        return self.send("owner", "deliveries")

    def step(self, **args):
        return deliver(**(self.args | dict(execute=True) | args))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.folder / "target.git", text=True).strip()

    def cli(self, *flags):
        a = self.args
        cmd = [sys.executable, "-m", "runtime", "rudolph", str(a["board"]),
               str(a["board"] / "rudolph.key"), str(a["repo"]), "--project", "demo/atlas",
               "--branch", "main", "--environment", "sandbox", "--driver", a["driver"],
               "--probe", a["probe"], *flags]
        return json.loads(subprocess.check_output(cmd, timeout=25))

    def test_preview_then_merge_then_verified_live(self):
        self.fixture()
        history = self.send("owner", "history")
        self.assertEqual(self.cli()["status"], "preview")
        self.assertEqual(history, self.send("owner", "history"))
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.cli("--execute")["status"], "merged")
        self.assertEqual(self.git("rev-parse", "main"), self.sha)
        self.assertEqual((self.folder / "active").read_text(), self.base)
        self.assertEqual(self.cli("--execute")["status"], "live")
        self.assertEqual((self.folder / "cache").read_text(), self.sha)
        self.assertEqual(self.task()["status"], "live")
        self.assertEqual(self.step()["status"], "idle")

    def test_failed_live_check_restores_cache_and_prior_revision_only(self):
        self.fixture(fault=True)
        self.assertEqual(self.step()["status"], "merged")
        result = self.step()
        self.assertEqual(result["status"], "rolled_back")
        self.assertEqual(result["revision"], self.base)
        self.assertIn("preserve", self.task()["failed_live_check"])
        self.assertEqual((self.folder / "active").read_text(), self.base)
        self.assertEqual((self.folder / "cache").read_text(), self.base)
        self.assertEqual(self.git("rev-parse", "main"), self.sha)
        self.assertEqual(self.step()["status"], "idle")

    def test_missing_grants_and_wrong_target_never_invoke_adapters(self):
        self.fixture(actions=())
        with patch("runtime.agent.run") as run:
            self.assertEqual(self.step()["status"], "blocked")
            for key, value in (("environment", "elsewhere"), ("branch", "other"), ("project", "demo/other"),
                               ("token", (self.args["board"] / "owner.key").read_text().strip())):
                self.assertRaises(Invalid, self.step, **{key: value})
            self.send("owner", "pause")
            self.assertEqual(self.step()["status"], "paused")
            run.assert_not_called()

    def test_deploy_requires_separate_rollback_authority(self):
        self.fixture(actions=("merge", "deploy"))
        self.assertEqual(self.step()["status"], "merged")
        self.assertEqual(self.step()["status"], "blocked")
        grant(self.send, ["rollback"], "rescue")
        self.assertEqual(self.step(execute=False)["action"], "deploy")
        self.assertRaises(Invalid, self.step, probe=self.args["driver"])

    def test_version_specific_permissions_and_revocation(self):
        self.fixture(actions=())

        def approve(action, key):
            self.send("owner", "approve", id="W1", version=self.task()["version"], project="demo/atlas",
                      action=action, approval=key, until="2099-01-01T00:00:00Z")

        approve("merge", "one")
        self.assertEqual(self.step()["status"], "merged")
        self.assertRaises(Invalid, approve, "merge", "again")
        approve("deploy", "two")
        self.assertEqual(self.step()["status"], "blocked")
        approve("rollback", "three")
        self.assertEqual(self.step(execute=False)["status"], "preview")
        self.send("owner", "revoke", id="three")
        self.assertEqual(self.step()["status"], "blocked")

    def test_remote_base_drift_is_detected_before_writes(self):
        self.fixture()
        self.git("update-ref", "refs/heads/main", self.sha, self.base)
        self.assertEqual(self.step()["status"], "preflight_failed")
        self.assertIsNone(self.queue()["pending"])
        self.assertEqual(self.task()["status"], "verified")

    def test_uncertain_merge_excludes_retries_until_reconciled(self):
        self.fixture()
        original = agent.run

        def lost_reply(program, request, *args):
            response = original(program, request, *args)
            if request["op"] == "merge":
                raise Invalid("Lost acknowledgement")
            return response

        with patch("runtime.agent.run", side_effect=lost_reply):
            self.assertEqual(self.step()["status"], "held")
        lock = self.queue()["pending"]
        self.assertEqual(self.git("rev-parse", "main"), self.sha)
        with patch("runtime.agent.run") as runner:
            self.assertEqual(self.step()["status"], "held")
            runner.assert_not_called()
        fields = dict(id="W1", version=lock["version"], run=lock["run"], result="merged",
                      revision=self.sha, evidence="Checked exact ref and tree")
        self.assertRaises(Invalid, self.send, "owner", "reset", id="W1", version=lock["version"], reason="lost")
        self.assertRaises(Invalid, self.send, "rudolph", "reconcile", **fields)
        self.send("owner", "reconcile", **fields)
        self.assertIsNone(self.queue()["pending"])
        self.assertEqual(self.task()["status"], "merged")

    def test_changed_tree_never_counts_as_reviewed(self):
        self.fixture()
        original = agent.run

        def wrong_tree(program, request, *args):
            result = original(program, request, *args)
            if result.get("head") == self.sha:
                result["tree"] = "0" * 40
            return result

        with patch("runtime.agent.run", side_effect=wrong_tree):
            self.assertEqual(self.step()["status"], "held")
        self.assertEqual(self.task()["status"], "verified")

    def test_no_blind_rollback_on_stale_or_missing_observation(self):
        self.fixture()
        self.step()
        original = agent.run
        ops = []

        def unknown(program, request, *args):
            ops.append(request["op"])
            result = original(program, request, *args)
            if request.get("mode") == "live":
                result["observed"] = self.base
                result["health"] = "fail"
            return result

        with patch("runtime.agent.run", side_effect=unknown):
            self.assertEqual(self.step()["status"], "held")
        self.assertNotIn("rollback", ops)
        self.assertEqual(self.task()["status"], "merged")

    def test_changed_content_after_rollback_keeps_reservation(self):
        self.fixture(fault=True)
        self.step()
        original = agent.run

        def altered(program, request, *args):
            result = original(program, request, *args)
            if request.get("mode") == "restored":
                result["fingerprint"] = "0" * 64
            return result

        with patch("runtime.agent.run", side_effect=altered):
            self.assertEqual(self.step()["status"], "held")
        self.assertEqual(self.queue()["pending"]["action"], "rollback")
        self.assertEqual(self.task()["status"], "merged")

    def test_reservation_prevents_parallel_claim_and_manual_shortcut(self):
        self.fixture()
        version = self.task()["version"]
        fields = dict(id="W1", version=version, candidate=self.sha)
        self.assertRaises(Invalid, self.send, "rudolph", "record_merge", **fields,
                          merged_commit=self.sha, branch="main", evidence="Unconfirmed")
        self.send("rudolph", "reserve_delivery", **fields, run="first", action="merge")
        self.assertRaises(Invalid, self.send, "rudolph", "reserve_delivery", **fields, run="other", action="merge")
        self.send("owner", "revoke", id="release")
        self.assertRaises(Invalid, self.send, "rudolph", "finish_delivery", id="W1", version=version,
                          run="first", result="merged", revision=self.sha, evidence="Observed")
        self.send("owner", "reconcile", id="W1", version=version, run="first", result="unchanged",
                  revision=self.base, evidence="No write occurred")
        grant(self.send, ["merge"], "another")
        self.assertEqual(self.step()["status"], "blocked")

    def test_driver_cannot_move_a_draft_or_skip_branch_checks(self):
        self.fixture()
        original = agent.run

        def draft(program, request, *args):
            self.assertEqual(request["op"], "inspect")
            return original(program, request, *args) | {"ready": False}

        with patch("runtime.agent.run", side_effect=draft):
            self.assertEqual(self.step()["status"], "preflight_failed")
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertIsNone(self.queue()["pending"])

    def test_incomplete_live_proof_never_marks_done(self):
        self.fixture()
        self.step()
        original = agent.run

        def partial(program, request, *args):
            result = original(program, request, *args)
            if request.get("mode") == "live":
                self.assertEqual(request["criteria"]["preserve"], "Keep the #help destination")
                result["proof"] = "unknown"
            return result

        with patch("runtime.agent.run", side_effect=partial):
            self.assertEqual(self.step()["status"], "held")
        self.assertEqual(self.queue()["pending"]["action"], "deploy")
        self.assertEqual(self.task()["status"], "merged")
