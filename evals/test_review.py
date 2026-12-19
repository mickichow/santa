"""Offline Check It Twice acceptance tests. No network, model or browser needed."""

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runtime import agent
from runtime.evidence import CRITERIA, assess
from runtime.review import review
from runtime.review_demo import PAGE, PROBE, REVIEWER, setup
from runtime.rules import Invalid
from runtime.wishlist import describe
from runtime.workshop_demo import executable


class ReviewTest(unittest.TestCase):
    def fixture(self, broken=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.args, self.git, self.send = setup(self.root, broken)
        offer = self.send("member-check", "inbox")["offer"]
        self.identity = dict(id="W1", version=offer["version"], ticket=offer["ticket"],
                             candidate=self.task()["candidate"])

    def task(self):
        return self.send("owner", "show", id="W1")

    def change_probe(self, change):
        source = PROBE.replace("    print(json.dumps(dict(candidate=", "    " + change +
                               "\n    print(json.dumps(dict(candidate=")
        self.args["probe"] = executable(self.root, "custom", "baseline = " + repr(PAGE) + "\n" + source)

    def cli(self):
        key = self.args["board"] / "member-check.key"
        return subprocess.run([sys.executable, "-m", "runtime", "check-it-twice",
                               str(self.args["board"]), str(key), str(self.args["repo"]),
                               "--project", "demo/atlas", "--agent", self.args["program"],
                               "--probe", self.args["probe"]], capture_output=True, timeout=20)

    def test_codex_finding_is_bounded_and_never_grants_a_verdict(self):
        self.fixture(broken=True)
        run = agent.run

        def session(program, payload, *args, **kwargs):
            if kwargs.get("codex"):
                if payload["op"] == "select":
                    return dict(extra=[])
                self.assertIn("finding", kwargs["schema"]["properties"])
                return dict(outcome="verified", preserve="failed", proof="verified",
                            finding="Link changed.\n" + "Recheck the target. " * 20)
            return run(program, payload, *args, **kwargs)

        with patch("runtime.review.agent.run", session):
            result = review(**self.args, codex=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["report"]["finding"]), 240)
        self.assertNotIn("\n", result["report"]["finding"])
        self.assertEqual(result["report"], self.task()["review_report"])

    def test_status_points_to_private_finding_without_repeating_it(self):
        for held, field in ((False, "finding"), (True, "specialist_finding")):
            report = {"cases": [{"status": "verified"}], field: "Private model output"}
            line = describe(dict(status="review" if held else "failed",
                                 review_hold=held, review_report=report))
            self.assertIn("private review report", line)
            self.assertNotIn(report[field], line)

    def test_cli_fresh_review_of_exact_commit_preserves_checkout(self):
        self.fixture()
        (self.args["repo"] / "index.html").write_text("dirty")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)["report"]
        self.assertEqual(report["verdict"], "verified")
        self.assertEqual(report["candidate"], self.identity["candidate"])
        self.assertEqual(report["reviewer"], "check")
        self.assertEqual(self.task()["review_report"], report)
        self.assertEqual(self.git("status", "--porcelain"), "M index.html")
        self.assertEqual(self.task()["decision"]["blockers"], ["approval:merge"])
        self.assertEqual(review(**self.args)["status"], "idle")

    def test_broken_invariant_fails_even_if_reviewer_rubber_stamps(self):
        self.fixture(broken=True)
        self.args["program"] = executable(self.root, "optimist", REVIEWER.replace("if mismatch", "if False"))
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        report = self.task()["review_report"]
        self.assertEqual(report["assessment"]["preserve"], "verified")
        self.assertEqual(report["criteria"]["outcome"], "verified")
        self.assertEqual(report["criteria"]["preserve"], "failed")
        self.assertEqual(self.task()["status"], "failed")
        self.assertFalse(self.task()["decision"]["allowed"])

    def test_no_workshop_context_and_fresh_process_per_stage(self):
        self.fixture()
        marker = self.root / "sessions"
        custom = REVIEWER.replace('if request["op"]', f'''
import os
with open({str(marker)!r}, "a") as out:
    print(os.getcwd(), file=out)
assert "GH_TOKEN" not in os.environ
assert set(request["issue"]) == {{"title", "answers", "outcome", "proof", "preserve"}}
if request["op"] == "select":
    assert set(request) == {{"op","issue","instructions","cases"}}
else:
    assert set(request) == {{"op","issue","instructions","cases","before","after","base","candidate"}}
    assert all("status" not in row for row in request["cases"])
if request["op"]''')
        self.args["program"] = executable(self.root, "independent", custom)
        with patch.dict(os.environ, {"GH_TOKEN": "fixture"}):
            self.assertEqual(review(**self.args)["status"], "verified")
        self.assertEqual(len(set(marker.read_text().splitlines())), 2)

    def test_missing_measurement_parks_until_owner_retries(self):
        self.fixture()
        original = self.args["probe"]
        self.change_probe('rows.pop("page")')
        self.assertEqual(self.cli().returncode, 2)
        task = self.task()
        self.assertEqual(task["status"], "review")
        self.assertTrue(task["review_hold"])
        self.assertEqual(self.send("member-router", "dispatch")["offers"], [])
        self.assertRaises(Invalid, self.send, "member-check", "retry_review", id="W1", version=task["version"])
        self.send("owner", "retry_review", id="W1", version=task["version"])
        self.send("member-router", "dispatch")
        self.args["probe"] = original
        self.assertEqual(review(**self.args)["status"], "verified")

    def test_supplied_cannot_be_promoted_by_model(self):
        self.fixture()
        self.change_probe('rows["link"]["status"] = "supplied"')
        result = review(**self.args)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["report"]["verdict"], "supplied")

    def test_missing_proof_from_reviewer_is_not_verified(self):
        self.fixture()
        self.args["program"] = executable(self.root, "unsure", REVIEWER.replace(
            "print(json.dumps(result))", 'result["proof"]="not_checked"; print(json.dumps(result))'))
        self.assertEqual(review(**self.args)["report"]["verdict"], "not_checked")

    def test_mandatory_checks_run_when_no_extras_selected(self):
        self.fixture()
        self.args["program"] = executable(self.root, "minimal", REVIEWER.replace('["target"]', '[]'))
        result = review(**self.args)
        self.assertEqual([x["id"] for x in result["report"]["cases"]], ["label", "link", "page"])
        self.assertEqual(result["status"], "verified")

    def test_stale_nonce_or_candidate_is_not_evidence(self):
        for key in ("run", "candidate"):
            with self.subTest(key=key):
                self.fixture()
                self.change_probe(f'data["{key}"] = "stale"')
                self.assertEqual(review(**self.args)["report"]["verdict"], "not_checked")

    def test_no_reuse_of_ticket_or_generic_signoff(self):
        self.fixture()
        call = self.send
        self.assertRaises(Invalid, call, "member-check", "review", **self.identity,
                          result="verified", evidence="CI passed")
        self.assertRaises(Invalid, call, "member-north", "begin_review", **self.identity)
        self.assertRaises(Invalid, call, "member-check", "finish_review", **self.identity, report={})
        call("member-check", "begin_review", **self.identity)
        self.assertRaises(Invalid, call, "member-check", "begin_review", **self.identity)
        self.assertEqual(review(**self.args)["status"], "occupied")
        call("owner", "pause")
        call("owner", "resume")
        call("member-router", "dispatch")
        self.assertRaises(Invalid, call, "member-check", "finish_review", **self.identity, report={})

    def test_wrong_project_does_not_run_or_claim(self):
        self.fixture()
        with patch("runtime.agent.run") as run:
            self.assertRaises(Invalid, review, **(self.args | dict(project="demo/other")))
            run.assert_not_called()
        self.assertNotIn("checking", self.send("member-check", "inbox")["offer"])

    def test_revision_change_during_assessment_blocks_verification(self):
        self.fixture()
        original = agent.run

        def move(program, request, *args, **kwargs):
            result = original(program, request, *args, **kwargs)
            if request["op"] == "assess":
                self.git("branch", "-f", self.task()["source"]["branch"], "main")
            return result

        with patch("runtime.agent.run", side_effect=move):
            self.assertEqual(review(**self.args)["report"]["verdict"], "not_checked")

    def test_pause_invalidates_running_review(self):
        self.fixture()

        def pause(*args, **kwargs):
            self.send("owner", "pause")
            raise Invalid("Paused")

        with patch("runtime.agent.run", side_effect=pause):
            self.assertEqual(review(**self.args)["status"], "stale")
        self.assertNotIn("review_report", self.task())

    def test_invalid_selection_never_runs_unapproved_check(self):
        self.fixture()
        self.args["program"] = executable(self.root, "extra", REVIEWER.replace('["target"]', '["other"]'))
        result = review(**self.args)
        self.assertEqual(result["report"]["cases"][0]["id"], "selection")
        self.assertEqual(result["status"], "review")

    def test_timeout_does_not_turn_into_failure_or_success(self):
        self.fixture()
        self.args["probe"] = executable(self.root, "slow", "import time\ntime.sleep(10)")
        result = review(**self.args, timeout=1)
        self.assertEqual(result["status"], "review")
        self.assertTrue(self.task()["review_hold"])

    def test_no_incomplete_or_duplicate_records(self):
        assessment = dict.fromkeys(CRITERIA, "verified")
        row = dict(id="A", criterion="outcome", status="verified", observation="Visible")
        self.assertRaises(Invalid, assess, dict(cases=[row, row], assessment=assessment))
        self.assertRaises(Invalid, assess, dict(cases=[row], assessment={}))
        self.assertEqual(assess(dict(cases=[row], assessment=assessment))["proof"], "not_checked")
