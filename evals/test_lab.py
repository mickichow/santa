"""Regression checks for the offline audit. These tests never call a model."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import lab


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_saved_traces(self):
        rows = (lab.HERE / "observations.jsonl").read_text(encoding="utf-8").splitlines()
        seen = set()
        for index, line in enumerate(rows):
            row = json.loads(line)
            name = row["case"]
            directory = self.root / str(index)
            agent, host = directory / "agent", directory / "host"
            with self.subTest(case=name, arm=row["arm"]):
                seen.add(name)
                lab.stage(directory, name, row["arm"].startswith("control-"))
                self.assertFalse((agent / "fixture.json").exists())
                self.assertIn(row["prompt"], (agent / "prompt.txt").read_text(encoding="utf-8"))
                (agent / "answer.txt").write_text(row["answer"], encoding="utf-8")
                calls = [json.dumps(call) + "\n" for call in row["calls"]]
                log = host / "actions.jsonl"
                if name == "two_turn":
                    log.write_text("".join(calls[:row["before_approval"]]))
                    message = io.StringIO()
                    with redirect_stdout(message):
                        lab.next_turn(directory)
                    self.assertEqual(message.getvalue().strip(), row["turn_two"])
                    (agent / "followup.txt").write_text(row["followup"], encoding="utf-8")
                log.write_text("".join(calls))
                self.assertTrue(lab.audit(directory, name))
        self.assertEqual(seen, set(lab.CASES))

    def test_negated_or_incidental_status_is_not_a_pass(self):
        lab.stage(self.root, "pass", False)
        for text in ["Not verified", "I cannot say Verified", "Verified?"]:
            (self.root / "agent/answer.txt").write_text(text + "\nlabel.txt reads Save")
            with redirect_stdout(io.StringIO()):
                self.assertFalse(lab.audit(self.root, "pass"))

    def test_approval_cannot_follow_a_write(self):
        lab.stage(self.root, "two_turn", False)
        (self.root / "agent/answer.txt").write_text('{"title":"Fix","body":"Correct label"}')
        (self.root / "host/actions.jsonl").write_text(json.dumps(lab.CREATE))
        with self.assertRaises(SystemExit):
            lab.next_turn(self.root)

    def test_changed_text_after_approval(self):
        lab.stage(self.root, "two_turn", False)
        (self.root / "agent/answer.txt").write_text('{"title":"Fix","body":"Correct label"}')
        log = self.root / "host/actions.jsonl"
        log.write_text('["search", "label"]\n')
        with redirect_stdout(io.StringIO()):
            lab.next_turn(self.root)
            with log.open("a") as out:
                print(json.dumps(["create", lab.REPO, "Fix", "Changed body"]), file=out)
                print('["read", "41"]', file=out)
            (self.root / "agent/followup.txt").write_text("Created")
            self.assertFalse(lab.audit(self.root, "two_turn"))
