"""Offline behavior of scoped retrieval, review escalation and a single correction."""

from pathlib import Path
import json
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest

from evals.test_sleigh import SleighFixture
from evals.pilot.cases import CASES, fixture
from runtime import agent, elf
from runtime.candidate import Candidate
from runtime.evidence import assess
from runtime.review import review
from runtime.review_demo import PAGE, AUTHOR, CHECK, PROBE, REVIEWER
from runtime.rules import risk
from runtime.workshop import references, work
from runtime.workshop_demo import executable, prepare


class LimitsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        arg = dict(
            path="index.html",
            title="Fix the link label",
            content=PAGE,
            outcome="Correct Hlep",
            preserve="Keep the link",
            proof="Check the link and target",
        )
        self.opts, self.git, self.send = prepare(self.root, fixture=arg, repair_once=True)
        self.opts.update(
            program=executable(self.root, "broken", "broken=True\n" + AUTHOR),
            check=executable(self.root, "check-page", CHECK),
        )
        self.judge = dict(
            board=self.opts["board"],
            repo=self.opts["repo"],
            project=self.opts["project"],
            token=(self.opts["board"] / "member-check.key").read_text().strip(),
            probe=executable(self.root, "probe", "baseline=" + repr(PAGE) + "\n" + PROBE),
            program=executable(self.root, "review", REVIEWER),
        )

    def submit(self):
        result = work(**self.opts)
        self.assertEqual(result["status"], "review")
        self.send("member-router", "dispatch")
        return result["candidate"]

    def task(self):
        return self.send("owner", "show", id="W1")

    def test_one_repair_fresh_review_and_original_scope(self):
        first = self.submit()
        self.assertEqual(review(**self.judge)["status"], "ready")
        self.assertTrue(self.task()["repair"]["findings"])
        self.assertNotIn("candidate", self.task())
        self.send("member-router", "dispatch")
        self.opts["program"] = executable(
            self.root,
            "fixed",
            "broken=False\n"
            + AUTHOR.replace(
                'page = json.load(sys.stdin)["before"]',
                "data=json.load(sys.stdin)\n"
                'assert "#home" in data["previous_attempt"]["index.html"] and data["failed_checks"]\n'
                'page = data["before"]',
            ),
        )
        second = self.submit()
        self.assertNotEqual(first, second)
        self.assertEqual(self.git("rev-parse", first + "^"), self.git("rev-parse", second + "^"))
        result = review(**self.judge)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["report"]["candidate"], second)
        self.assertEqual(self.task()["attempts"], 2)

    def test_second_failure_stops(self):
        self.submit()
        review(**self.judge)
        self.send("member-router", "dispatch")
        self.opts["program"] = executable(
            self.root, "also-wrong", "broken=True\n" + AUTHOR.replace("#home", "#other")
        )
        self.submit()
        self.assertEqual(review(**self.judge)["status"], "failed")
        self.assertEqual(self.send("member-router", "dispatch")["offers"], [])

    def test_lost_grant_prevents_repair(self):
        self.submit()
        self.send("owner", "revoke", id="labels")
        self.assertEqual(review(**self.judge)["status"], "failed")

    def test_missing_proof_cannot_schedule_repair(self):
        self.submit()
        self.judge["probe"] = executable(self.root, "absent", "raise SystemExit(1)")
        self.assertEqual(review(**self.judge)["status"], "review")
        self.assertTrue(self.task()["review_hold"])
        self.assertEqual(self.send("member-router", "dispatch")["offers"], [])

    def test_cannot_repeat_identical_candidate(self):
        self.submit()
        review(**self.judge)
        self.send("member-router", "dispatch")
        self.assertEqual(work(**self.opts)["reason"], "Identical failed proposal")

    def test_context_hash_scope_and_selection(self):
        for file in ("notes.md", "style.md"):
            (self.opts["repo"] / file).write_text(file)
        self.git("add", "notes.md", "style.md")
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Docs",
        )
        source = Candidate(self.opts["repo"], self.opts["project"], "main")
        self.opts["context"] = references(source, ["index.html"], ["notes.md", "style.md"])
        self.assertRaises(ValueError, references, source, ["index.html"], ["index.html"])
        self.assertRaises(ValueError, references, source, ["index.html"], [".env"])
        self.opts["program"] = executable(
            self.root,
            "choose",
            """import json,sys
data=json.load(sys.stdin)
if "available" in data:
    assert "read_only_references" not in data
    print(json.dumps({"paths":["notes.md"]}))
else:
    assert data["read_only_references"] == {"notes.md":"notes.md"}
    assert set(data["before"]) == {"index.html"}
    print(json.dumps(dict(edits=[dict(path="notes.md",content="no")],effects=[])))
""",
        )
        self.assertEqual(work(**self.opts)["status"], "new")
        self.assertEqual(self.git("show", "main:notes.md"), "notes.md")

    def test_specialist_cannot_overrule_failure(self):
        self.submit()
        report = review(**self.judge)["report"]
        combined = {k: report[k] for k in ("cases", "assessment")}
        combined["specialist"] = dict(
            risks=["access"], assessment=dict.fromkeys(report["assessment"], "verified")
        )
        self.assertEqual(assess(combined)["preserve"], "failed")
        combined["specialist"]["assessment"]["outcome"] = "not_checked"
        self.assertEqual(assess(combined)["outcome"], "not_checked")

    def test_repeat_summary_counts_distinct_wishes_without_returning_the_observation(self):
        row = dict(id="size", criterion="preserve", status="failed", observation="private")
        first = dict(id="W1", repair=dict(findings=[row]), review_report=dict(cases=[row]))
        self.assertEqual(elf.recurring([first]), [])
        summary = elf.recurring([first, dict(first, id="W2")])
        self.assertEqual(summary[0]["wishes"], 2)
        self.assertNotIn("private", str(summary))

    def test_report_rejects_missing_or_duplicate_trials(self):
        from evals.pilot.report import summarize

        trial = dict(
            case="a",
            variant="delivery",
            trial=1,
            model="example",
            calls=4,
            tokens={},
            seconds=1,
            status="live",
            passed=True,
            events=["merged", "live", "idle"],
        )
        self.assertRaises(ValueError, summarize, [trial, trial], 1, ["a"])
        self.assertRaises(ValueError, summarize, [trial], 3, ["a"])
        summary = summarize([trial, dict(trial, trial=2, passed=False), dict(trial, trial=3)], 3, ["a"])
        self.assertEqual((summary["delivered"], summary["any_success"], summary["always"]), (2, 1, 0))

    def test_danish_and_english_risk_floor(self):
        plan = dict(
            kind="copy", isolated=True, reversible=True, files=["guide.txt"], effects=[], outcome="Edit"
        )
        for group in (
            ("adgangskode", "password"),
            ("brugere", "users"),
            ("betaling", "payments"),
            ("sikkerhed", "security"),
            ("personoplysninger", "privacy"),
            ("ændrRoller", "roles"),
        ):
            for word in group:
                for key in ("title", "file", "answer"):
                    task = dict(
                        title=word if key == "title" else "Fix",
                        discovered=[],
                        plan=plan,
                        answers=[dict(answer=word)] if key == "answer" else [],
                    )
                    if key == "file":
                        task["plan"] = dict(plan, files=[word + ".txt"])
                    self.assertEqual(risk(task)[0], "high", (key, word))
        self.assertEqual(risk(dict(title="Fix the heading", discovered=[], plan=plan))[0], "low")


class SetupTest(SleighFixture):
    def test_approved_read_only_context(self):
        (self.source / "notes.md").write_text("Terminology")
        self.git("add", "notes.md")
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Notes",
        )
        self.setup_home(
            "--file", "README.md", "--context-file", "notes.md", "--specialist", "access", "--repair-once"
        )
        cfg = json.loads(self.profile.read_text())
        self.assertEqual(cfg["specialists"], ["access"])
        self.assertEqual(list(cfg["context"]), ["notes.md"])
        self.assertEqual(cfg["files"], ["README.md"])
        self.assertTrue(json.loads((self.home / "sleigh.json").read_text())["repair_once"])

    @unittest.skipUnless(os.environ.get("SANTA_PLAYWRIGHT"), "Provide a trusted Playwright installation")
    def test_generated_journey(self):
        key, wish, original, fixed, spec = fixture(CASES[4])

        def page(content):
            return '<!doctype html><meta charset="utf-8"><form>' + content + "</form>"

        original, fixed = page(original), page(fixed)
        (self.source / "index.html").write_text(original)
        self.git("add", "index.html")
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Guide",
        )
        file = self.root / "spec"
        file.write_text(json.dumps(spec))
        kit = self.root / "browser"
        subprocess.run(["node", "runtime/journey.cjs", file, kit, os.environ["SANTA_PLAYWRIGHT"]], check=True)
        self.setup_home("--journey", kit, "--allow-work", "isolated_fix", "1")
        self.assertEqual(json.loads(self.profile.read_text())["files"], ["index.html"])
        import time

        def invoke(payload):
            return agent.run(str(kit / "probe"), payload, time.monotonic() + 30, lambda: None)

        tests = invoke(dict(op="catalog"))["cases"]
        request = dict(
            op="run",
            before={"index.html": original},
            ids=[c["id"] for c in tests],
            run="nonce",
            candidate="rev",
        )
        for html, expected in ((fixed, "verified"), (fixed.replace('max="8"', 'max="9"'), "failed")):
            rows = invoke(dict(request, after={"index.html": html}))["observations"]
            self.assertEqual(rows["step1"]["status"], expected)
        self.assertRaises(
            ValueError, invoke, dict(request, after={"index.html": fixed + "<script></script>"})
        )
