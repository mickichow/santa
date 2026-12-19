"""Generated application integrations. CI also runs these against a real local Docker engine."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
from threading import Thread
import time
from unittest.mock import patch

from evals.test_sleigh import SleighFixture, WISH
from runtime import app_checks, elf
from runtime.sleigh import inspect
from runtime.rudolph_demo import LOOPBACK
from runtime.workshop_demo import executable


PYTHON = '''
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        message = Path("label.txt").read_text() if self.path == "/" else "ready"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(message.encode())
HTTPServer(("127.0.0.1", 8080), Site).serve_forever()
'''
NODE = '''
require("node:http").createServer((req, res) => {
    res.end(req.url === "/" ? "Hlep" : "ready")
}).listen(8080, "127.0.0.1")
'''
PHP = '''<?php
echo $_SERVER["REQUEST_URI"] === "/" ? "Hlep" : "ready";
'''
TEST = '''
from pathlib import Path
import unittest
class Label(unittest.TestCase):
    def test_label(self):
        self.assertIn(Path("label.txt").read_text().strip(), ("Hlep", "Help"))
'''

# The unit double checks the CLI boundary. It never evaluates scripts or project files.
DOUBLE = '''
import json, sys
assert {"--network=none", "--read-only", "--pull=never", "--cap-drop=ALL", "--user=65534:65534"} <= set(sys.argv)
assert not {"-v", "--mount", "--privileged", "-p"} & set(sys.argv)
data = json.load(sys.stdin)
assert all(not k.startswith(".") for k in data["files"])
assert "fail_test" not in data["files"].get("test_label.py", "")
label = data["files"].get("label.txt", "Hlep")
if data["entry"] == "server.js":
    label = "4" if "2 + 2" in data["files"]["server.js"] else "3"
rows = [label, "ready"] * 2
print(json.dumps(dict(rows=rows, revision=data["revision"], tests=data["tests"])))
'''


class AppFixture(SleighFixture):
    def setUp(self):
        super().setUp()
        self.image = os.environ.get("SANTA_TEST_IMAGE")
        if not self.image:
            self.image = "sha256:" + "5" * 64
            executable(self.root, "docker", DOUBLE)
            env = patch.dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])
            env.start()
            self.addCleanup(env.stop)
        self.options.extend(["--autopilot", "1", "--app-image", self.image, "--file", "label.txt"])
        for program in (self.planner, self.author):
            p = Path(program)
            p.write_text(p.read_text().replace("README.md", "label.txt"))
        self.files = {"app.py": PYTHON, "label.txt": "Hlep", "test_label.py": TEST, ".env": "excluded"}
        self.commit()
        self.host = self.root / "host"
        self.host.mkdir()
        (self.host / self.base).mkdir()
        for name in ("app.py", "label.txt"):
            (self.host / self.base / name).write_text(self.files[name])
        self.pointer = self.host / "current"
        self.pointer.symlink_to(self.base)
        self.requests = []

    def commit(self):
        for name, content in self.files.items():
            (self.source / name).write_text(content)
        self.git("add", ".")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Application")
        self.base = self.git("rev-parse", "HEAD")

    def serve(self, fault=None):
        link, baseline, requests = self.pointer, self.base, self.requests

        class Host(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                current = link.resolve(strict=True)
                revision = current.name
                requests.append((revision, self.path))
                body = (current / "label.txt").read_text() if self.path == "/" else "ready"
                if revision != baseline and self.path == "/health" and fault == "broken":
                    body = "regression"
                self.send_response(200)
                self.send_header("X-Revision", baseline if fault == "stale" else revision)
                self.end_headers()
                self.wfile.write(body.encode())

        server = HTTPServer((LOOPBACK, 0), Host)
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.options.extend(["--environment", "preview", "--app-host", self.host,
                             f"http://{LOOPBACK}:{server.server_port}"])

    def wait(self, condition):
        deadline = time.monotonic() + 120
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertTrue(condition(), self.report.read_text())

    def stop(self):
        if self.board.exists() and elf.running(self.board):
            self.cli("elf-check", self.home, "--stop")
            self.wait(lambda: not elf.running(self.board))

    def launch(self):
        self.addCleanup(self.stop)
        result = self.setup_home()
        self.assertTrue(result["running"])
        self.assertEqual(os.readlink(self.pointer), self.base)
        self.assertEqual(set(p.name for p in (self.home / "generated").iterdir()),
                         {"check", "probe", "driver", "live-probe", "rehearse"})
        report = json.loads((self.home / "rehearsal.json").read_text())
        self.assertEqual(report["baseline"], report["restored"])
        self.assertNotEqual(report["baseline"], report["trial"])
        self.assertEqual(report["tests"], ["test_label.py"])
        self.wishes.write_text(WISH)
        self.wait(lambda: "Live and checked" in self.report.read_text() or not elf.running(self.board))


class AppTest(AppFixture):
    def test_generate_and_release(self):
        self.serve()
        preview = self.cli(*self.options)
        self.assertFalse(self.requests or self.home.exists())
        self.assertEqual(preview["autopilot"]["app"]["bundle"], ["app.py", "label.txt", "test_label.py"])
        self.assertFalse("excluded" in json.dumps(preview))
        self.launch()
        report = self.cli("elf-check", self.home, "--live")
        self.assertEqual(report["external_services"], "application_checked")
        self.assertNotEqual(os.readlink(self.pointer), self.base)
        self.assertEqual((self.pointer / "label.txt").read_text(), "Help")
        self.assertEqual((self.pointer / "app.py").read_text(), PYTHON)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.stop()
        (self.home / "generated" / "driver").write_text("changed")
        self.cli("elf-check", self.home, "--start", error=True)

    def test_protected_route_failure_restores_whole_release(self):
        self.serve("broken")
        self.launch()
        self.assertEqual(self.owner("list")["tasks"][0]["status"], "rolled_back")
        self.assertEqual(os.readlink(self.pointer), self.base)
        self.assertTrue(any(r != self.base for r, _ in self.requests))
        self.assertEqual(self.requests[-1], (self.base, "/health"))

    def test_node_logic_fix_in_private_staging(self):
        original_target = os.readlink(self.pointer)
        self.files["server.js"] = NODE.replace('"Hlep"', 'String(2 + 1)')
        self.commit()
        self.options[-1] = "server.js"
        self.options.extend(["--app-entry", "server.js", "--release-kind", "isolated_fix"])
        planner = Path(self.planner)
        planner.write_text(planner.read_text().replace("label.txt", "server.js")
                           .replace('kind="copy"', 'kind="isolated_fix"')
                           .replace("Correct Hlep to Help", "Sum two pairs to four"))
        author = Path(self.author)
        author.write_text(author.read_text().replace("label.txt", "server.js")
                          .replace("Hlep", "2 + 1").replace("Help", "2 + 2"))
        self.addCleanup(self.stop)
        self.setup_home()
        self.wishes.write_text("- Return four when combining two pairs. Keep health unchanged.\n")
        self.wait(lambda: "Staged and checked" in self.report.read_text() or not elf.running(self.board))
        self.assertIn("Staged and checked", self.report.read_text())
        self.assertIn("2 + 2", (self.home / "releases/current/server.js").read_text())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(os.readlink(self.pointer), original_target)
        self.assertFalse(self.requests)

    def test_stale_identity_leaves_reservation(self):
        self.serve("stale")
        self.launch()
        self.assertTrue(self.owner("deliveries")["pending"])
        self.assertNotEqual(os.readlink(self.pointer), self.base)
        count = len(self.requests)
        self.cli("elf-check", self.home, "--start", error=True)
        self.assertEqual(len(self.requests), count)

    def test_reject_unsafe_or_ambiguous_targets(self):
        self.cli(*self.options, "--app-routes", "/", "/", error=True)
        self.cli(*self.options, "--app-image", "latest", error=True)
        self.cli(*self.options, "--app-include", ".env", error=True)
        self.cli(*self.options, "--app-include", "../other", error=True)
        self.cli(*self.options, "--file", "test_label.py", error=True)
        self.files["index.php"] = PHP
        self.commit()
        self.cli(*self.options, error=True)
        self.assertFalse(self.home.exists())

    def test_failed_tests_never_arm_runner(self):
        self.files["test_label.py"] = "raise ValueError('fail_test')"
        self.commit()
        code = self.cli(*self.options)["approval"]
        self.cli(*self.options, "--apply", code, error=True)
        self.assertFalse(self.home.exists())

    def test_private_stage_preview_and_drift(self):
        code = self.cli(*self.options)["approval"]
        self.cli(*self.options, "--app-routes", "/other", "/health", "--apply", code, error=True)
        self.assertFalse(self.home.exists())
        self.serve()
        (self.pointer / "label.txt").write_text("Host drift")
        self.cli(*self.options, error=True)
        self.assertFalse(self.home.exists() or self.requests)

    def test_discovery_offers_generated_kit_without_a_readme(self):
        (self.source / "README.md").unlink()
        (self.source / "label.txt").unlink()
        self.files.pop("label.txt")
        self.commit()
        info = self.cli(*self.options[:self.options.index("--autopilot")], error=True)
        self.assertIn("--app-image", info["blockers"][0])
        self.assertEqual(info["findings"]["app_entries"], ["app.py"])
        self.assertFalse(self.home.exists())

    def test_language_runners(self):
        if not os.environ.get("SANTA_TEST_IMAGE"):
            self.skipTest("Real container matrix runs in CI")
        docker = shutil.which("docker")
        for entry, content, test, suite in [
                ("server.js", NODE, "label.test.js", 'require("node:assert").ok(true)'),
                ("index.php", PHP, "tests/label.php", "<?php exit(0);")]:
            with self.subTest(entry=entry):
                app = dict(entry=entry, tests=[test], image=self.image, docker=docker, routes=["/", "/health"])
                self.assertEqual(app_checks.measure(app, {entry: content, test: suite}, self.base), ["Hlep", "ready"])

    def test_application_copy_cannot_change_code_or_control(self):
        source = inspect(self.source, "main")
        app = dict(files=["label.txt", "app.py"], bundle=["label.txt", "app.py"])
        before = source.read(app["bundle"], {})
        data = dict(base=self.base, before=before, after=before | {"label.txt": "Help"},
                    plan=dict(kind="copy"), issue=dict(title=WISH[2:]))
        data["after"]["app.py"] += "# extra edit"
        with patch("runtime.app_checks.measure") as measure:
            self.assertRaises(ValueError, app_checks.check, app, data, source, "check")
            measure.assert_not_called()
            data["after"]["app.py"] = before["app.py"]
            for changed in (["Help", "broken"], ["Wrong label", "ready"], ["Hlep", "ready"]):
                measure.side_effect = [["Hlep", "ready"], changed]
                self.assertRaises(ValueError, app_checks.check, app, data, source, "check")
