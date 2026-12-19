"""Model-free coverage of exact replacements and joint work on approved files."""

from pathlib import Path
import unittest

from evals.test_sleigh import SleighFixture, WISH
from runtime import agent
from runtime.rules import Invalid
from runtime.workshop_demo import executable


class ReplacementTest(unittest.TestCase):
    def edit(self, *changes, source="alpha beta gamma"):
        rows = [dict(path="words", old=a, new=b) for a, b in changes]
        return agent.replacements(dict(edits=rows, effects=[]), {"words": source})

    def test_offsets_belong_to_the_original(self):
        items = [("alpha", "beta"), ("beta", "start longer"), ("gamma", "")]
        result = {"words": "beta start longer "}
        self.assertEqual(self.edit(*items), result)
        self.assertEqual(self.edit(*reversed(items)), result)
        self.assertEqual(self.edit(("a", "b"), ("b", "a"), source="ab"), {"words": "ba"})
        self.assertEqual(self.edit(("é", "ø"), source="a\r\né\r\n"), {"words": "a\r\nø\r\n"})

    def test_mismatch_and_overlap_never_guess(self):
        for changes in [
            [("alpha", "b"), ("stale", "a")],
            [("a", "b")],
            [(" ", "x")],
            [("alpha b", "x"), ("beta", "y")],
            [("alpha", "alpha")],
            [("beta", "\0")],
            [("alpha", "later"), ("later", "x")],
        ]:
            with self.subTest(changes=changes):
                self.assertRaises(Invalid, self.edit, *changes)
        self.assertRaises(Invalid, self.edit, ("aa", "x"), source="aaa")
        self.assertRaises(Invalid, self.edit, *[("x", "y")] * 65, source="x")

    def test_scoped_schema_and_strict_paths(self):
        for bad in [
            {"path": "outside", "old": "a", "new": "b"},
            {"path": "missing", "old": "a", "new": "b"},
            {"path": "inside", "content": "b"},
            {"path": "inside", "old": "a", "new": "b", "command": "other"},
        ]:
            self.assertRaises(
                Invalid, agent.replacements, dict(edits=[bad], effects=[]), {"inside": "a", "missing": None}
            )
        self.assertEqual(
            agent.changes(dict(edits=[dict(path="new", content="b")], effects=[]), {"new": None}),
            {"new": "b"},
        )


class WorkSetTest(SleighFixture):
    def setUp(self):
        super().setUp()
        (self.source / "notes.txt").write_text("Comment\n" + "Read this.\n" * 500)
        self.git("add", "notes.txt")
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Add note",
        )
        self.planner = Path(self.planner)
        self.planner.write_text(
            self.planner.read_text().replace('files=["README.md"]', 'files=["README.md","notes.txt"]')
        )
        check = executable(
            self.root,
            "pair-check",
            """
import sys,json
v=json.load(sys.stdin)
assert v["after"]["README.md"] == "Help with books\\n"
assert v["after"]["notes.txt"] == v["before"]["notes.txt"].replace("Comment","Example")
print('{"effects":[]}')
""",
        )
        probe = executable(self.root, "pair-probe", "raise AssertionError")
        self.options.extend(
            [
                "--file",
                "README.md",
                "--file",
                "notes.txt",
                "--check",
                check,
                "--probe",
                probe,
                "--allow-work",
                "copy",
                "1",
            ]
        )

    def test_separate_grants_do_not_combine(self):
        self.setup_home()
        self.wishes.write_text(WISH)
        self.cli("run", self.profile, "--execute")
        self.assertEqual(self.owner("list")["tasks"][0]["decision"]["blockers"], ["approval:work"])

    def test_only_the_complete_pair_and_no_publication(self):
        preview = self.cli(*self.options)
        self.cli(*self.options, "--work-set", "--apply", preview["approval"], error=True)
        self.setup_home("--work-set")
        self.wishes.write_text(WISH)
        self.cli("run", self.profile, "--execute", "--steps", "1", code=2)
        task = self.owner("list")["tasks"][0]
        self.assertTrue(task["decision"]["allowed"])
        self.assertEqual(self.owner("grants")[0]["scope"], ["README.md", "notes.txt"])
        self.cli("run", self.profile, "--execute", "--draft-pr", "demo/atlas", error=True)
        self.assertEqual(self.owner("list")["tasks"][0]["attempts"], 0)
        self.cli("run", self.profile, "--execute")
        task = self.owner("list")["tasks"][0]
        self.assertEqual(task["status"], "failed")
        self.assertNotIn("candidate", task)
        self.assertIn("change together", task["reason"])

    def test_existing_custom_agent_protocol(self):
        author = Path(self.author)
        author.write_text(
            author.read_text()
            .replace("doc = json.load(sys.stdin)", "data=json.load(sys.stdin)\ndoc=data")
            .replace(
                "edits=[dict(",
                'edits=[dict(path="notes.txt",content=data["before"]["notes.txt"].replace("Comment","Example")),dict(',
            )
        )
        self.setup_home("--work-set")
        self.wishes.write_text(WISH)
        self.cli("run", self.profile, "--execute", "--steps", "2", code=2)
        task = self.owner("list")["tasks"][0]
        self.assertEqual(task["status"], "review")
        self.assertEqual(task["changed"], ["README.md", "notes.txt"])


class CodexSetTest(SleighFixture):
    def test_codex_localized_edits_create_one_reviewable_tree(self):
        big = "Heading\n" + "unchanged\n" * 550 + "last\n"
        (self.source / "README.md").write_text(big)
        (self.source / "checks.txt").write_text("Example\n")
        self.git("add", "README.md", "checks.txt")
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Base",
        )
        binary = executable(
            self.root,
            "test-codex",
            """
import json,sys
from pathlib import Path
request=json.load(sys.stdin)
argv=sys.argv
schema=json.loads(Path(argv[argv.index("--output-schema")+1]).read_text())
if "title" in request and "before" not in request:
    reply={"decision":dict(op="plan",kind="feature",files=["README.md","checks.txt"],effects=[],
                        isolated=True,reversible=True,outcome="Title",preserve="Body",proof="Inspect both")}
else:
    fields=schema["properties"]["edits"]["items"]["required"]
    assert fields==["path","old","new"]
    reply={"edits":[dict(path="README.md",old="last",new="end"),
                    dict(path="checks.txt",old="Example",new="Test"),
                    dict(path="README.md",old="Heading",new="Title")],"effects":[]}
Path(argv[argv.index("--output-last-message")+1]).write_text(json.dumps(reply))
""",
        )
        check = executable(
            self.root,
            "test-check",
            """
import json,sys
data=json.load(sys.stdin)
assert data["after"]["checks.txt"]=="Test\\n"
assert data["after"]["README.md"]=="Title\\n"+"unchanged\\n"*550+"end\\n"
print('{"effects":[]}')
""",
        )
        probe = executable(self.root, "test-probe", "raise AssertionError")
        self.options = self.options[:4] + [
            "--codex",
            binary,
            "--check",
            check,
            "--probe",
            probe,
            "--file",
            "README.md",
            "--file",
            "checks.txt",
            "--work-set",
            "--allow-work",
            "feature",
            "1",
        ]
        self.setup_home()
        self.wishes.write_text("- Change the title and add a test")
        self.cli("run", self.profile, "--execute", "--steps", "2", code=2)
        task = self.owner("list")["tasks"][0]
        self.assertEqual(task["status"], "review")
        self.assertEqual(task["changed"], ["README.md", "checks.txt"])
        self.assertEqual((self.source / "README.md").read_text(), big)
