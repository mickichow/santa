"""Exercise the actual Sleigh Ride entry points on a disposable repository."""

import json
import os
import sys
import unittest
from unittest.mock import patch

from evals.test_sleigh import SleighFixture
from runtime import agent, explore
from runtime.sleigh import inspect

WISH = "Let the label helper capitalize only on request."
PROOF = """from labels import label

def test_change():
    assert label("milk", upper=True) == "MILK"

def test_control():
    assert label("milk") == "milk"
"""
FAKE = """
import json, sys
p = json.load(sys.stdin)
if "excerpts" in p:
    assert "labels.py" in p["excerpts"] and "test_labels.py" in p["excerpts"]
    assert all("do not send" not in repr(v) for v in p["excerpts"].values())
    response = dict(question="", files=["labels.py"], tests=["test_labels.py"], reason="Covers label")
else:
    assert set(p["selected"]) == {"labels.py", "test_labels.py"}
    response = dict(question="", outcome="Uppercase on request", preserve="Keep default",
                    proof="Compare milk with MILK", pytest=PROOF)
with open("reply.json", "w") as out:
    json.dump(response, out)
"""


class DiscoveryTest(SleighFixture):
    def setUp(self):
        super().setUp()
        from runtime.workshop_demo import executable
        self.codex = executable(self.root, "codex", "PROOF = " + repr(PROOF) + "\n" + FAKE)
        self.args = ["sleigh-ride", self.source, "--explore", WISH, "--codex", self.codex]
        self.record = self.root / "proposal.json"
        for name in ("labels.py", "test_labels.py", "password.py", "private/auth.py", ".env.py",
                     "token.py", "node_modules/code.js", "innocent.py", "binary.py"):
            target = self.source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text({"labels.py": "def label(word): return word\n",
                               "test_labels.py": "from labels import label\ndef test_initial(): assert label('a') == 'a'\n",
                               "innocent.py": "api_key = 'do not send'",
                               "binary.py": "do not send\x00"}.get(name, "do not send"))
        (self.source / "alias.py").symlink_to(self.source / "labels.py")
        self.commit()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Fixture")

    def proposal(self):
        preview = self.cli(*self.args)
        self.assertEqual(preview["status"], "local")
        self.assertEqual(set(preview["candidates"]), {"README.md", "labels.py", "test_labels.py"})
        data = self.cli(*self.args, "--share", preview["share"])
        self.assertEqual(data["tests"], ["test_labels.py"])
        self.record.write_text(json.dumps(data))
        return data

    def test_share_exact_snapshot_only(self):
        (self.source / "labels.py").write_text("do not send")
        (self.source / "untracked.py").write_text("do not send")
        preview = self.cli(*self.args)
        self.proposal()
        self.assertFalse(self.home.exists())
        self.cli(*self.args, "--share", "wrong", error=True)
        self.cli(*self.args, "--apply", "wrong", error=True)
        self.cli(*self.args, "--root", "labels.py", error=True)
        self.commit()
        self.cli(*self.args, "--share", preview["share"], error=True)

    def test_no_invented_path_or_swapped_test(self):
        source = inspect(self.source, "main")
        good = self.proposal()
        for change in (dict(files=["../other"]), dict(tests=["labels.py"]), dict(files=["password.py"]),
                       dict(tests=[]), dict(tests=["test_ghost.py"]), dict(branch="changed"),
                       dict(revision="0" * 40), dict(wish="first\n- second"), dict(command="ignored")):
            with self.assertRaises(ValueError):
                explore.validate(source, good | change)
        with patch.object(agent, "run", return_value={"question": "Which label?"}):
            from argparse import Namespace
            args = Namespace(explore=WISH, root=[], share=None, codex=self.codex, model=None,
                             apply=None, proposal=None, pytest_python=None, agents=None,
                             allow_work=[], autopilot=None, watch=False, file=None)
            args.share = explore.explore(args, source)["share"]
            self.assertEqual(explore.explore(args, source)["status"], "needs_answer")

    def test_limit_to_named_non_python_roots(self):
        for name in ("web/items.ts", "web/items.test.ts", "unrelated/ignored.ts"):
            target = self.source / name
            target.parent.mkdir(exist_ok=True)
            target.write_text("export const item = 1")
        self.commit()
        args = [*self.args, "--root", "web"]
        preview = self.cli(*args)
        self.assertEqual(preview["candidates"], {"web/items.ts": "files", "web/items.test.ts": "tests"})
        self.cli(*self.args, "--share", preview["share"], error=True)
        self.cli(*self.args, "--root", "../other", error=True)
        self.cli(*self.args, "--root", "unrelated", error=True)
        self.cli(*self.args, "--root", "private", error=True)

    def test_large_shortlist_retains_relevant_code(self):
        for i in range(50):
            (self.source / ("sample" + str(i) + ".py")).write_text("def add(x): return x + 1")
        self.commit()
        data = self.cli(*self.args)
        self.assertEqual(data["outside_shortlist"], 11)
        self.assertIn("labels.py", data["candidates"])
        self.assertIn("test_labels.py", data["candidates"])

    def test_apply_and_doctor_lock_the_wish(self):
        data = self.proposal()
        options = [*self.options, "--proposal", self.record, "--check", self.author, "--probe", self.planner]
        preview = self.cli(*options)
        self.assertEqual(preview["work_hours"], {})
        self.assertEqual(preview["profile"]["files"], ["labels.py"])
        self.cli(*options, "--file", "other", error=True)
        self.cli(*options, "--driver", self.author, error=True)
        self.record.write_text(json.dumps(data | dict(proof="Changed")))
        self.cli(*options, "--apply", preview["approval"], error=True)
        self.record.write_text(json.dumps(data))
        self.cli(*options, "--apply", preview["approval"])
        self.assertEqual(self.cli("elf-check", self.home)["status"], "ready")
        self.assertIn(WISH, self.wishes.read_text())
        self.cli("run", self.profile, "--execute", "--draft-pr", "demo/atlas", error=True)
        self.wishes.write_text("- A different request")
        self.cli("elf-check", self.home, error=True)

    def test_planner_cannot_replace_the_approved_examples(self):
        from runtime.workshop_demo import executable
        data = self.proposal()
        planner = executable(self.root, "plan_other", """
import json
print(json.dumps(dict(decision=dict(op="plan", kind="feature", reversible=True, isolated=True,
    files=["labels.py"], effects=[], outcome="Uppercase on request",
    proof="Unapproved input", preserve="A different control"))))
""")
        self.options[self.options.index(self.planner)] = planner
        self.setup_home("--proposal", self.record, "--check", self.author, "--probe", self.planner)
        self.cli("run", self.profile, "--execute")
        task = self.owner("list")["tasks"][0]
        self.assertEqual(task["status"], "ready")
        self.assertEqual(task["plan"]["proof"], data["proof"])
        self.assertEqual(task["plan"]["preserve"], data["preserve"])
        self.assertEqual(task["decision"]["blockers"], ["approval:work"])

    @unittest.skipUnless(sys.platform == "darwin" and os.environ.get("SANTA_PYTEST_PYTHON"),
                         "Provide a dedicated macOS pytest environment")
    def test_real_pytest_adapter(self):
        from runtime.pytest_proof import measure
        data = self.proposal()
        python = os.environ["SANTA_PYTEST_PYTHON"]
        opts = [*self.options, "--proposal", self.record, "--pytest-python", python]
        preview = self.cli(*opts)
        self.cli(*opts, "--apply", preview["approval"])
        source = inspect(self.source, "main")
        payload = dict(base=source.base, before=source.read(data["files"], {}),
                       after={"labels.py": "def label(word, upper=False): return word.upper() if upper else word\n"})
        result, count = measure(source, python, data, payload)
        self.assertTrue(all(result.values()))
        self.assertEqual(count, 1)
        payload["after"]["labels.py"] = "def label(word, upper=False): return word.upper()\n"
        self.assertEqual(measure(source, python, data, payload)[0],
                         {"change": True, "control": False, "suite": False})
        with self.assertRaises(ValueError):
            measure(source, python, data | dict(pytest=PROOF.replace("upper=True", "").replace("MILK", "milk")), payload)
