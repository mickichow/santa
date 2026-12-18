"""One-command exercise from a private wish list through independent delivery."""

from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runtime.flow import run
from runtime.flow_demo import configure, WISH, PLANNER
from runtime.rudolph_demo import sandbox
from runtime.rules import Invalid
from runtime.workshop_demo import executable


class FlowTest(unittest.TestCase):
    def fixture(self, wishes=WISH, fault=False):
        stack = ExitStack()
        self.addCleanup(stack.close)
        args, self.send, self.root = stack.enter_context(sandbox(fault, empty=True))
        self.config = configure(args, self.send, self.root, wishes=wishes)
        self.board = args["board"]
        self.list = self.root / "wishes.txt"

    def update(self, **fields):
        self.config.write_text(json.dumps(json.loads(self.config.read_text()) | fields))

    def drive(self, **options):
        return list(run(self.config, execute=True, **options))

    def task(self, key="W1"):
        return self.send("owner", "show", id=key)

    def cli(self, *args):
        process = subprocess.run([sys.executable, "-m", "runtime", "run", str(self.config), *args],
                                 capture_output=True, text=True, timeout=60, check=True)
        return [json.loads(line) for line in process.stdout.splitlines()]

    def test_from_empty_board_to_live_then_idle(self):
        self.fixture()
        events = self.cli("--execute", "--deliver", "sandbox")
        self.assertEqual([x["status"] for x in events],
                         ["add", "ready", "review", "verified", "merged", "live", "idle"])
        first = self.task()
        self.assertEqual(first["candidate"], (self.root / "active").read_text())
        self.assertEqual(first["attempts"], 1)
        history = self.send("owner", "history")
        self.assertEqual(len(self.cli("--execute", "--deliver", "sandbox")), 1)
        self.assertEqual(history, self.send("owner", "history"))
        self.assertEqual(self.list.read_text(), WISH)
        self.assertIn("Live and checked", (self.board / "status.txt").read_text())

    def test_preview_has_no_board_writes_or_agent_calls(self):
        self.fixture()
        history = self.send("owner", "history")
        with patch("runtime.agent.run") as agent:
            result = list(run(self.config))
            self.assertEqual(result[0]["intake"], [dict(id="W1", op="add")])
            agent.assert_not_called()
        self.assertEqual(history, self.send("owner", "history"))
        self.assertFalse((self.board / "status.txt").exists())
        self.assertFalse((self.board / "runner.lock").exists())

    def test_default_execution_stops_at_verified_and_resumes(self):
        self.fixture()
        self.update(areas={"index.html": "help"})
        events = self.drive(steps=1)
        self.assertEqual(events[-1]["status"], "limit")
        self.assertEqual(self.task()["plan"]["areas"], ["help"])
        with patch("runtime.flow.deliver") as delivery, patch("runtime.workshop.publish") as publish:
            self.drive()
            self.assertEqual(self.task()["status"], "verified")
            delivery.assert_not_called()
            publish.assert_not_called()
        self.assertEqual(self.task()["attempts"], 1)

    def test_ambiguous_request_skipped_and_answer_bound_to_question(self):
        wishes = "A | 1 | Improve the page\n" + WISH
        self.fixture(wishes)
        self.drive()
        self.assertEqual(self.task("A")["status"], "needs_answer")
        self.assertEqual(self.task()["status"], "verified")
        self.assertIn("A/2 |", (self.board / "status.txt").read_text())
        self.list.write_text(wishes + "A/2 | Change the payment settings\n")
        self.drive()
        item = self.task("A")
        self.assertEqual(item["status"], "ready")
        self.assertIn("payments", item["decision"]["reasons"])
        self.assertEqual(len(item["answers"]), 1)
        self.drive()
        self.assertEqual(len(self.task("A")["answers"]), 1)
        self.list.write_text(wishes + "A/2 | Different answer\n")
        self.assertRaises(Invalid, self.drive)

    def test_never_invents_approval_or_rewrites_priority(self):
        self.fixture()
        self.send("owner", "revoke", id="demo-copy")
        self.drive(delivery="sandbox")
        self.assertEqual(self.task()["status"], "ready")
        self.assertIn("approval:work", self.task()["decision"]["blockers"])
        self.send("owner", "prioritize", id="W1", version=2, priority=1)
        self.drive()
        self.assertEqual(self.task()["priority"], 1)
        self.assertEqual(self.task()["attempts"], 0)

    def test_rejects_bad_batch_before_import(self):
        self.fixture()
        for bad in ("W1 | Another wish", "W3 | 0 | Nope", "W1/9 | No", "Unnumbered"):
            with self.subTest(line=bad):
                self.list.write_text(WISH + bad + "\n")
                self.assertRaises(Invalid, self.drive)
                self.assertEqual(self.send("owner", "list")["tasks"], [])

    def test_cannot_expand_scope_or_invoke_board_controls(self):
        self.fixture()
        script = executable(self.root, "bad", PLANNER.replace("index.html", "outside.txt"))
        self.update(planner=script)
        self.assertRaises(Invalid, self.drive)
        self.assertEqual(self.task()["status"], "new")
        executable(self.root, "bad", 'print(\'{"decision":{"op":"pause"}}\')')
        self.assertRaises(Invalid, self.drive)
        self.assertFalse(self.send("owner", "list")["paused"])

    def test_wrong_project_and_destination_stop_before_intake(self):
        self.fixture()
        self.assertRaises(Invalid, self.drive, delivery="other")
        self.assertRaises(Invalid, self.drive, draft_pr="demo/elsewhere")
        self.update(project="demo/other")
        self.assertRaises(Invalid, self.drive)
        self.assertFalse(self.send("owner", "list")["tasks"])

    def test_only_one_controller_and_pause_stops_without_execution(self):
        self.fixture()
        running = run(self.config, execute=True)
        self.addCleanup(running.close)
        self.assertEqual(next(running)["status"], "add")
        self.assertRaises(Invalid, self.drive)
        running.close()
        self.send("owner", "pause")
        self.assertEqual(self.drive()[0]["status"], "paused")
        self.assertEqual(self.task()["status"], "new")

    def test_watcher_reads_new_wishes_between_idle_polls(self):
        self.fixture("")
        cmd = [sys.executable, "-m", "runtime", "run", str(self.config),
               "--execute", "--interval", "1", "--steps", "1"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(json.loads(proc.stdout.readline())["status"], "idle")
            self.list.write_text(WISH)
            output, error = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 2, error)
            events = [json.loads(line) for line in output.splitlines()]
            self.assertEqual([x["status"] for x in events], ["add", "ready", "limit"])
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.communicate(timeout=5)

    def test_delivery_stops_after_confirmed_rollback(self):
        self.fixture(fault=True)
        events = self.drive(delivery="sandbox")
        self.assertEqual(events[-1]["status"], "rolled_back")
        self.assertIn("Restored the previous release", (self.board / "status.txt").read_text())
        self.assertEqual(self.task()["restored_commit"], (self.root / "active").read_text())

    def test_dependencies_block_work_without_blocking_a_question(self):
        self.fixture("A | 1 | Improve the page\n" + WISH)
        script = PLANNER.replace("depends_on=[]", 'depends_on=["A"]')
        self.update(planner=executable(self.root, "depends", script))
        self.drive()
        self.assertEqual(self.task("A")["status"], "needs_answer")
        self.assertIn("dependency:A", self.task()["decision"]["blockers"])
        self.assertEqual(self.task()["attempts"], 0)

    def test_team_initialization_has_no_default_grants(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / "board"
            cmd = [sys.executable, "-m", "runtime"]
            result = json.loads(subprocess.check_output(cmd + ["init", str(board), "demo/atlas", "--team"]))
            self.assertEqual(set(result["team"]), {"santa", "elves", "workshop", "reviewer"})
            grants = subprocess.check_output(cmd + ["call", str(board), str(board / "owner.key"),
                                                    '{"op":"grants"}'])
            self.assertEqual(json.loads(grants), [])
