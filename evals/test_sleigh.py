"""Public CLI tests on disposable existing projects. No external services."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from runtime.copy_proof import check, requested
from runtime.flow import run

from runtime.board import apply
from runtime.review_demo import REVIEWER
from runtime.workshop_demo import executable, prepare


WISH = '- Replace "Hlep" with "Help"'
PLANNER = '''
import json, sys
task = json.load(sys.stdin)
if task["title"] == "Improve the guide" and not task["answers"]:
    decision = dict(op="ask", question="Which spelling?")
else:
    decision = dict(op="plan", kind="copy", files=["README.md"], effects=[], depends_on=[],
                    isolated=True, reversible=True, outcome="Correct Hlep to Help",
                    preserve="Keep other text", proof="Read the committed change")
print(json.dumps(dict(decision=decision)))
'''
AUTHOR = '''
import json, sys
doc = json.load(sys.stdin)["before"]["README.md"]
print(json.dumps(dict(edits=[dict(path="README.md", content=doc.replace("Hlep", "Help"))], effects=[])))
'''


class SleighFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fixture = dict(path="README.md", content="Hlep with books\n")
        settings, self.git, _ = prepare(self.root, fixture=fixture, empty=True)
        self.source = settings["repo"]
        self.home = self.root / "private workspace"
        self.board = self.home / "board"
        self.wishes = self.home / "WISHLIST.md"
        self.report = self.home / "STATUS.md"
        self.profile = self.home / "runner.json"
        self.planner = executable(self.root, "plan", PLANNER)
        self.author = executable(self.root, "write", AUTHOR)
        reviewer = executable(self.root, "assess", REVIEWER.replace('extra=["target"]', 'extra=[]'))
        self.options = ["sleigh-ride", self.source, "--home", self.home,
                        "--agents", self.planner, self.author, reviewer]

    def cli(self, *args, error=False, code=None):
        result = subprocess.run([sys.executable, "-B", "-m", "runtime", *args],
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, int(error) if code is None else code, result.stdout + result.stderr)
        if args[0] == "run":
            if error:
                return json.loads(result.stderr)
            return [json.loads(row) for row in result.stdout.splitlines()]
        return json.loads(result.stdout)

    def setup_home(self, *options):
        preview = self.cli(*self.options, *options)
        self.confirmed = [*self.options, *options, "--apply", preview["approval"]]
        result = self.cli(*self.confirmed)
        self.assertEqual(result["smoke"], "passed")
        return result

    def owner(self, op, **options):
        return apply(self.board, (self.board / "owner.key").read_text().strip(), dict(op=op, **options))


class SleighTest(SleighFixture):
    def test_preview_discovers_stack_and_preserves_original(self):
        for name in ("package.json", "test_library.py", "payments.py", "AGENTS.md", ".env"):
            (self.source / name).write_text("private fixture content")
        self.git("add", ".")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Markers")
        (self.source / "README.md").write_text("unsaved local draft")
        state = self.git("status", "--porcelain")
        preview = self.cli(*self.options)
        self.assertFalse(self.home.exists())
        self.assertEqual(preview["findings"]["stack"], ["Node"])
        self.assertIn("payments", preview["findings"]["sensitive"])
        self.assertEqual(preview["findings"]["tests"], ["test_library.py"])
        self.assertNotIn("private fixture content", json.dumps(preview))
        self.assertEqual(preview["profile"]["files"], ["README.md"])
        self.cli(*self.options, "--apply", preview["approval"], "--allow-work", "copy", "1", error=True)
        self.assertFalse(self.home.exists())
        self.cli(*self.options, "--apply", preview["approval"])
        self.assertEqual(self.owner("grants"), [])
        self.assertEqual(self.git("status", "--porcelain"), state)
        self.assertEqual((self.source / "README.md").read_text(), "unsaved local draft")
        self.assertFalse((self.home / "checkout" / ".env").exists())
        self.assertEqual(self.home.stat().st_mode & 0o077, 0)

    def test_private_bullets_replay_and_repair(self):
        self.setup_home("--allow-work", "copy", "2")
        self.wishes.write_text("# Books\n- Improve the guide\n" + WISH + "\n")
        before = self.owner("history")
        preview = self.cli("elf-check", self.home)
        self.assertFalse(preview["running"])
        self.assertEqual(preview["pending"], 2)
        self.assertEqual(before, self.owner("history"))
        events = self.cli("run", self.profile, "--execute")
        self.assertCountEqual(events[-1]["tasks"].values(), ["needs_answer", "verified"])
        self.assertIn("Verified. Awaiting merge", self.report.read_text())
        self.assertEqual(self.git("branch", "--list", "workshop/*"), "")
        sha = self.git("rev-parse", "HEAD")
        self.assertEqual(sha, subprocess.check_output(["git", "rev-parse", "HEAD"],
                         cwd=self.home / "checkout", text=True).strip())
        self.assertIn("Which exact edit?", self.report.read_text())
        history = self.owner("history")
        original = self.report.read_text()
        self.report.unlink()
        self.assertEqual(self.cli("elf-check", self.home, error=True)["status"], "blocked")
        self.assertFalse(self.report.exists())
        fixed = self.cli("elf-check", self.home, "--repair")
        self.assertEqual(fixed["repaired"], ["STATUS.md"])
        self.assertEqual(self.report.read_text(), original)
        self.assertIn("low risk, reversible", next(iter(fixed["merge_risk"].values())))
        self.assertTrue(self.cli(*self.confirmed)["reused"])
        self.assertEqual(len(self.cli("run", self.profile, "--execute")), 1)
        self.assertEqual(history, self.owner("history"))
        self.wishes.write_text(WISH + "\n")
        self.cli("elf-check", self.home, error=True)

    def test_copy_grant_never_authorizes_high_risk_work(self):
        self.setup_home("--allow-work", "copy", "2")
        self.wishes.write_text('- Replace "payment access" with "new permissions"\n')
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "ready")
        self.assertEqual(item["decision"]["risk"], "high")
        self.assertFalse(item["decision"]["allowed"])
        self.assertEqual(item["attempts"], 0)

    def test_reject_unsafe_destinations_and_unsupported_scopes(self):
        self.cli(*self.options, "--home", self.source / "santa", error=True)
        alias = self.source.with_name(self.source.name.upper())
        if alias.exists() and alias.samefile(self.source):
            self.cli(*self.options, "--home", alias / "new" / "santa", error=True)
            self.assertFalse((self.source / "new").exists())
        self.cli(*self.options, "--file", ".env", error=True)
        self.cli(*self.options, "--file", "../another", error=True)
        self.cli(*self.options, "--probe", self.author, error=True)
        self.cli(*self.options, "--codex", self.author, error=True)
        self.home.mkdir()
        (self.home / "keep").write_text("existing")
        approval = self.cli(*self.options)["approval"]
        self.cli(*self.options, "--apply", approval, error=True)
        self.assertEqual((self.home / "keep").read_text(), "existing")

    def test_missing_proof_cannot_verify(self):
        self.setup_home("--allow-work", "copy", "1")
        self.wishes.write_text("- Please correct my typo\n")
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "needs_answer")
        self.assertEqual(item["attempts"], 0)
        answer = item["id"] + "/" + str(item["question_version"]) + " | " + WISH[2:]
        with self.wishes.open("a") as out:
            out.write(answer + "\n")
        self.cli("run", self.profile, "--execute")
        self.assertEqual(self.owner("list")["tasks"][0]["status"], "verified")

    def test_doctor_refuses_key_drift_and_missing_wishes(self):
        self.setup_home()
        original = (self.board / "member-check.key").read_text()
        (self.board / "member-check.key").write_text("bad")
        result = self.cli("elf-check", self.home, "--repair", error=True)
        self.assertNotIn(original.strip(), json.dumps(result))
        self.assertEqual((self.board / "member-check.key").read_text(), "bad")
        (self.board / "member-check.key").write_text(original)
        self.wishes.unlink()
        self.cli("elf-check", self.home, "--repair", error=True)
        self.assertFalse(self.wishes.exists())

    def test_program_drift_before_run(self):
        self.setup_home()
        self.wishes.write_text(WISH)
        Path(self.planner).write_text("changed")
        self.cli("elf-check", self.home, error=True)
        self.cli("run", self.profile, "--execute", error=True)
        self.assertEqual(self.owner("list")["tasks"], [])

    def test_watch_uses_one_runner_and_stops_cleanly(self):
        result = self.setup_home("--allow-work", "copy", "1", "--watch")
        try:
            self.assertTrue(result["running"])
            self.cli("elf-check", self.home, "--start", error=True)
            self.wishes.write_text(WISH + "\n")
            deadline = time.monotonic() + 35
            while "Verified. Awaiting merge" not in self.report.read_text() and time.monotonic() < deadline:
                time.sleep(0.25)
            self.assertIn("Verified. Awaiting merge", self.report.read_text())
            self.assertEqual(self.owner("list")["tasks"][0]["attempts"], 1)
        finally:
            self.cli("elf-check", self.home, "--stop")
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                if not self.cli("elf-check", self.home)["running"]:
                    break
                time.sleep(0.5)
            self.assertFalse(self.cli("elf-check", self.home)["running"])
        with self.wishes.open("a") as out:
            out.write("- Improve the guide\n")
        result = self.cli("run", self.profile, "--execute")
        self.assertIn("needs_answer", result[-1]["tasks"].values())

    def test_revision_and_approval_drift_never_start(self):
        old = self.cli(*self.options)
        (self.source / "README.md").write_text("New revision\n")
        self.git("add", "README.md")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Move branch")
        self.cli(*self.options, "--apply", old["approval"], error=True)
        self.assertFalse(self.home.exists())
        self.setup_home()
        self.wishes.write_text(WISH)
        item = self.cli("run", self.profile, "--execute")[-1]
        self.assertEqual(list(item["tasks"].values()), ["ready"])
        self.assertEqual(self.owner("list")["tasks"][0]["attempts"], 0)

    def test_check_refuses_an_unrelated_change(self):
        Path(self.author).write_text(Path(self.author).read_text().replace('content=doc.', 'content="Extra " + doc.'))
        self.setup_home("--allow-work", "copy", "1")
        self.wishes.write_text(WISH)
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "failed")
        self.assertIn("check", item["reason"])
        self.assertNotIn("candidate", item)
        refs = subprocess.check_output(["git", "branch", "--list", "workshop/*"],
                                       cwd=self.home / "checkout", text=True)
        self.assertEqual(refs, "")

    def test_custom_check_and_probe_are_never_run_by_setup(self):
        signal = self.root / "touched"
        check = executable(self.root, "external", f"open({str(signal)!r}, 'w').close()")
        self.setup_home("--check", check, "--probe", self.author)
        self.cli("elf-check", self.home)
        self.assertFalse(signal.exists())
        self.assertEqual(json.loads(self.profile.read_text())["check"], check)
        self.report.unlink()
        self.report.symlink_to(self.wishes)
        self.cli("elf-check", self.home, "--repair", error=True)
        self.assertEqual(self.wishes.read_text(), "# Wish list\n\n")

    def test_partial_clone_refused_before_reading_blobs(self):
        self.git("config", "remote.origin.promisor", "true")
        result = self.cli(*self.options, error=True)
        self.assertIn("complete local clone", result["issues"][0])
        self.assertFalse(self.home.exists())

    def test_overlapping_matches_cannot_prove_a_unique_edit(self):
        result = check(dict(op="run", issue=dict(title='Replace "aaa" with "b"'),
                            before={"a.txt": "aaaa"}, after={"a.txt": "ba"}, ids=["unique"],
                            run="test", candidate="abc"))
        self.assertEqual(result["observations"]["unique"]["status"], "failed")

    def test_idle_approval_rechecks_program_without_new_input(self):
        self.setup_home()
        self.wishes.write_text(WISH)
        stream = run(self.profile, execute=True, interval=1)
        self.addCleanup(stream.close)
        for event in stream:
            if event["status"] == "idle":
                break
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "ready")
        Path(self.author).write_text("different author")
        self.owner("approve", approval="once", id=item["id"], version=item["version"],
                   project="demo/atlas", action="work", until="2099-01-01T00:00:00Z")
        with patch("runtime.flow.work") as worker, patch("runtime.flow.time.sleep"):
            self.assertRaisesRegex(ValueError, "program changed", next, stream)
            worker.assert_not_called()
        self.assertEqual(self.owner("list")["tasks"][0]["attempts"], 0)

    def test_application_checks_and_limited_feature_work(self):
        from runtime.review_demo import AUTHOR, CHECK, PAGE, PROBE
        (self.source / "index.html").write_text(PAGE)
        self.git("add", "index.html")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Existing site")
        Path(self.planner).write_text(Path(self.planner).read_text().replace("README.md", "index.html")
                                    .replace('kind="copy"', 'kind="feature"'))
        executable(self.root, "write", "broken = False\n" + AUTHOR)
        check_site = executable(self.root, "check-site", CHECK)
        probe_site = executable(self.root, "probe-site", "baseline = " + repr(PAGE) + "\n" + PROBE)
        args = ["--file", "index.html", "--check", check_site, "--probe", probe_site]
        self.cli(*self.options, *args, "--allow-work", "payments", "24", error=True)
        self.setup_home(*args, "--allow-work", "feature", "24")
        self.wishes.write_text("- Correct the Help link\n")
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["decision"]["risk"], "medium")
        self.assertEqual(item["decision"]["blockers"], ["approval:merge"])
        self.assertEqual(self.owner("grants")[0]["actions"], ["work"])
        self.assertEqual((self.source / "index.html").read_text(), PAGE)

    def test_clarification_overrides_a_well_formed_but_wrong_title(self):
        planner = Path(self.planner)
        planner.write_text(planner.read_text().replace('task["title"] == "Improve the guide"',
                                                        '"Hlepp" in task["title"]'))
        self.setup_home("--allow-work", "copy", "1")
        self.wishes.write_text('- Replace "Hlepp" with "Help"\n')
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "needs_answer")
        with self.wishes.open("a") as out:
            out.write(item["id"] + "/" + str(item["question_version"]) + " | Wait, use another word\n")
        self.cli("run", self.profile, "--execute")
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "needs_answer")
        self.assertEqual(item["attempts"], 0)
        with self.wishes.open("a") as out:
            out.write(item["id"] + "/" + str(item["question_version"]) + " | " + WISH[2:] + "\n")
        self.cli("run", self.profile, "--execute")
        self.assertEqual(self.owner("list")["tasks"][0]["status"], "verified")

    def test_diagnostics_detect_stale_review_after_both_branches_move(self):
        self.setup_home("--allow-work", "copy", "1")
        self.wishes.write_text(WISH)
        self.cli("run", self.profile, "--execute", "--steps", "2", code=2)
        item = self.owner("list")["tasks"][0]
        self.assertEqual(item["status"], "review")
        history = self.owner("history")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "--allow-empty", "-qm", "Next revision")
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "fetch", "--update-head-ok",
                        str(self.source), "main:main"], cwd=self.home / "checkout",
                       check=True, capture_output=True)
        result = self.cli("elf-check", self.home, error=True)
        self.assertIn(item["id"], result["issues"][0])
        self.assertIn("Base changed", result["issues"][0])
        self.assertEqual(self.owner("history"), history)

    def test_stop_after_intake_prevents_new_role(self):
        self.setup_home("--allow-work", "copy", "1")
        self.wishes.write_text(WISH)
        stream = run(self.profile, execute=True)
        self.addCleanup(stream.close)
        self.assertEqual(next(stream)["stage"], "wish")
        self.assertEqual(self.cli("elf-check", self.home, "--stop")["status"], "stop_requested")
        with patch("runtime.flow.plan") as planner:
            self.assertEqual([x["status"] for x in stream], ["stopped"])
            planner.assert_not_called()
        self.assertFalse((self.home / "stop").exists())
        self.assertEqual(self.owner("list")["tasks"][0]["status"], "new")

    def test_unrelated_legacy_filename_does_not_block_setup(self):
        blob = self.git("rev-parse", "HEAD:README.md")
        self.git("update-index", "--add", "--cacheinfo", "100644", blob, b"legacy-\xe9.txt")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Legacy filename")
        preview = self.cli(*self.options, "--file", "README.md")
        self.assertEqual(preview["findings"]["skipped_names"], 1)
        self.assertEqual(preview["profile"]["files"], ["README.md"])

    def test_latest_answer_never_falls_back_to_original_instructions(self):
        issue = dict(title=WISH[2:], answers=[dict(answer='Replace "Hlep" with "' + "x" * 121 + '"')])
        self.assertEqual(requested(issue), ("Hlep", "x" * 121, None))
        issue["answers"].append(dict(answer="That was not the intended correction"))
        self.assertIsNone(requested(issue))
