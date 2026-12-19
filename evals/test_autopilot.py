"""Public entry points against disposable projects and an uncached loopback server."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import json
from pathlib import Path
import plistlib
import subprocess
import sys
from threading import Thread
import time
from unittest.mock import patch

from evals.test_sleigh import SleighFixture, WISH
from runtime import autopilot, copy_proof, elf, static_host
from runtime.review_demo import PAGE
from runtime.rudolph_demo import LOOPBACK
from runtime.workshop_demo import executable


class AutopilotTest(SleighFixture):
    def setUp(self):
        super().setUp()
        (self.source / "index.html").write_text(PAGE)
        self.commit()
        self.base = self.git("rev-parse", "HEAD")
        for program in (self.author, self.planner):
            path = Path(program)
            path.write_text(path.read_text().replace("README.md", "index.html"))
        self.options.extend(["--autopilot", "1"])
        self.host = self.root / "web"
        self.host.mkdir()
        self.page = self.host / "index.html"
        self.page.write_text(PAGE)
        self.requests = []

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Demo", "-c", "user.email=demo", "-c", "commit.gpgSign=false",
                 "commit", "-qm", "Existing site")

    def site(self, fault=""):
        page, requests = self.page, self.requests

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                content = page.read_bytes()
                if static_host.MARKER in content:
                    if fault == "broken":
                        content = content.replace(b"#help", b"#home")
                    if fault == "uncertain":
                        content = b"Unknown version"
                if fault == "baseline":
                    content = b"Wrong site"
                requests.append(content)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(content)

        server = HTTPServer((LOOPBACK, 0), Site)
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url = f"http://{LOOPBACK}:{server.server_port}/"
        self.options.extend(["--site", str(page), url, "--environment", "preview"])

    def wait(self, test):
        deadline = time.monotonic() + 55
        while not test() and time.monotonic() < deadline:
            time.sleep(0.15)
        self.assertTrue(test(), self.report.read_text())

    def stop(self):
        if self.board.exists() and elf.running(self.board):
            self.cli("elf-check", self.home, "--stop")
            self.wait(lambda: not elf.running(self.board))

    def launch(self, *args):
        self.addCleanup(self.stop)
        result = self.setup_home(*args)
        self.assertTrue(result["running"])
        self.assertEqual(result["autopilot"]["rehearsal"], dict.fromkeys(autopilot.REPORT, "pass"))
        self.wishes.write_text(WISH + "\n")

    def test_existing_site_proves_two_releases_without_touching_source(self):
        self.site()
        program = Path(self.author)
        program.write_text(program.read_text().replace('doc.replace("Hlep", "Help")',
                           'doc.replace("Hlep", "Help") if "Hlep" in doc else doc.replace("Guide", "Manual")'))
        preview = self.cli(*self.options)
        self.assertEqual(preview["findings"]["page"]["links"], 1)
        self.assertFalse(self.requests or self.home.exists())
        self.launch()
        self.wait(lambda: "Live and checked" in self.report.read_text())
        self.assertIn(">Help<", self.page.read_text())
        with self.wishes.open("a") as out:
            out.write('- Replace "Guide" with "Manual"\n')
        self.wait(lambda: self.report.read_text().count("Live and checked") == 2)
        report = self.cli("elf-check", self.home, "--live")
        self.assertEqual(report["autopilot"]["remaining"], 90)
        self.assertEqual(report["autopilot"]["http"], "passed")
        self.assertEqual(report["autopilot"]["serving"], report["revision"])
        self.assertIn(">Manual<", self.requests[-1].decode())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.stop()
        self.page.write_text("external edit")
        self.cli("elf-check", self.home, "--start", error=True)
        self.assertEqual(self.page.read_text(), "external edit")

    def test_confirmed_failure_restores_and_stops(self):
        self.site("broken")
        self.launch()
        self.wait(lambda: not elf.running(self.board))
        self.assertEqual(self.page.read_text(), PAGE)
        self.assertTrue(any(b"#home" in body for body in self.requests))
        self.assertEqual(self.requests[-1], PAGE.encode())
        self.assertIn("Restored the previous release", self.report.read_text())
        result = self.cli("elf-check", self.home, "--live", error=True)
        self.assertEqual(result["autopilot"]["serving"], self.base)
        self.assertNotEqual(result["revision"], self.base)
        self.assertTrue(result["autopilot"]["suspended"])

    def test_uncertain_readback_never_retries(self):
        self.site("uncertain")
        self.launch()
        self.wait(lambda: not elf.running(self.board))
        requests = len(self.requests)
        result = self.cli("elf-check", self.home, "--start", error=True)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(requests, len(self.requests))
        self.assertIn("Help", self.page.read_text())
        self.assertTrue(self.owner("deliveries")["pending"])

    def test_staging_budget_suspension_resume_and_revocation(self):
        with patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "config")):
            self.launch("--resume-on-login")
            self.wait(lambda: "Staged and checked locally" in self.report.read_text())
            self.stop()
            self.assertEqual(self.page.read_text(), PAGE)
            self.assertIn("No public release", self.report.read_text())
            files = autopilot.login_files(self.home)
            for path, body in files.items():
                self.assertTrue(path.is_relative_to(self.root))
                if isinstance(body, Path):
                    self.assertEqual(path.resolve(), body)
                else:
                    self.assertEqual(path.read_bytes(), body)
            result = self.cli("elf-check", self.home, "--resume")
            self.assertFalse(result["running"])
            self.assertTrue(result["autopilot"]["suspended"])
            self.assertEqual(result["autopilot"]["remaining"], 95)
            self.assertEqual(list(result["tasks"].values()), ["staged"])
            # Simulate a clean logout. Exercise the exact registered foreground command.
            (self.home / "suspended").unlink()
            (self.home / "stop").unlink(missing_ok=True)
            with subprocess.Popen([sys.executable, "-B", "-m", "runtime", "elf-check", self.home,
                                   "--resume"], stdout=subprocess.PIPE) as process:
                try:
                    self.wait(lambda: elf.running(self.board) or process.poll() is not None)
                    self.assertTrue(elf.running(self.board))
                    self.stop()
                    self.assertEqual(process.wait(timeout=10), 0)
                finally:
                    if process.poll() is None:
                        process.terminate()
            self.cli("elf-check", self.home, "--start")
            self.stop()
            self.assertEqual(self.cli("elf-check", self.home)["autopilot"]["remaining"], 95)
            receipt = self.home / "rehearsal.json"
            proof = json.loads(receipt.read_text())
            receipt.write_text(json.dumps(dict(proof, restored="unknown")))
            self.cli("elf-check", self.home, "--start", error=True)
            receipt.write_text(json.dumps(proof))
            self.owner("revoke", id="copy-0")
            self.cli("elf-check", self.home, "--start", error=True)

    def test_wrong_baseline_blocks_setup_and_never_switches(self):
        self.site("baseline")
        code = self.cli(*self.options)["approval"]
        self.cli(*self.options, "--apply", code, error=True)
        self.assertFalse(self.home.exists())
        self.assertEqual(self.requests, [b"Wrong site"])
        self.assertEqual(self.page.read_text(), PAGE)

    def test_reject_unsafe_targets_and_mismatched_approval(self):
        self.site()
        preview = self.cli(*self.options)
        self.cli(*self.options, "--apply", preview["approval"], "--autopilot", "2", error=True)
        for file in (self.source / "index.html", self.root / "linked.html"):
            if not file.exists():
                file.symlink_to(self.page)
            self.cli(*self.options, "--site", str(file), self.options[-3], error=True)
        self.assertFalse(self.home.exists() or self.requests)
        self.page.write_text("Changed")
        self.cli(*self.options, error=True)
        self.assertEqual(self.page.read_text(), "Changed")

    def test_work_grants_never_become_release_grants(self):
        self.cli(*self.options, "--allow-work", "copy", "1", error=True)
        self.cli(*self.options, "--release-kind", "layout", error=True)
        self.assertFalse(self.home.exists())

    def test_missing_kit_rehearsal_proof_never_authorizes_work(self):
        kit = self.root / "trusted"
        kit.mkdir()
        called = self.root / "called"
        for key, path in autopilot.kit_paths(kit).items():
            script = 'raise SystemExit(1)'
            if key == "rehearse":
                script = f'open({str(called)!r}, "w").close()\nprint("{{}}")'
            executable(kit, Path(path).name, script)
        self.options.extend(["--kit", kit, "--file", "index.html", "--environment", "preview"])
        code = self.cli(*self.options)["approval"]
        self.assertFalse(called.exists())
        self.cli(*self.options, "--apply", code, error=True)
        self.assertTrue(called.exists())
        self.assertFalse(self.home.exists())

    def test_page_checks_reject_markup_links_and_duplicate_ids(self):
        for old, new in (("#help", "#home"), ("Hlep", "<button>"), ("Hlep", "&copy;")):
            self.assertFalse(copy_proof.page_change(PAGE, PAGE.replace(old, new), PAGE.index(old), old, new))
        for page in (PAGE.replace("#help", "#home"), PAGE * 2, "<script>title</script>"):
            self.assertRaises(ValueError, copy_proof.Page, page)

    def test_login_templates_and_existing_registration(self):
        with patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "config")):
            with patch.object(sys, "platform", "darwin"):
                plist = next(iter(autopilot.login_files(self.home).values()))
                entry = plistlib.loads(plist)
                self.assertEqual(entry["ProgramArguments"][-2:], [str(self.home), "--resume"])
                self.assertNotIn("KeepAlive", entry)
                path = autopilot.login_path(self.home)
                path.parent.mkdir(parents=True)
                path.write_bytes(b"existing")
                self.assertRaises(FileExistsError, autopilot.install_login, self.home)
                self.assertEqual(path.read_bytes(), b"existing")
            with patch.object(sys, "platform", "linux"):
                data = next(iter(autopilot.login_files(self.home).values()))
                self.assertIn(b'"--resume"', data)

    def test_owner_kit_selection_rehearsal_and_release(self):
        from runtime import rudolph_demo
        from runtime.review_demo import CHECK, PROBE

        kit = self.root / ".santa" / "kits" / "demo" / "atlas"
        kit.mkdir(parents=True)
        (kit / "kit.json").write_text('{"project":"demo/atlas","branch":"main",'
                                      '"environment":"preview","files":["index.html"]}')
        (self.source / "test_page.py").write_text("raise SystemExit('Do not run project code')")
        self.commit()
        executable(kit, "check", CHECK)
        executable(kit, "probe", "baseline = " + repr(PAGE) + "\n" + PROBE)
        executable(kit, "rehearse", """
import json, sys
d = json.load(sys.stdin)
assert d["tests"] == ["test_page.py"] and d["op"] == "rehearse"
reply = {k: d[k] for k in ("project", "branch", "environment", "revision", "nonce", "tests")}
reply.update(isolated=True, results=dict.fromkeys(["checks","deploy","observe","rollback","restored"],"pass"))
print(json.dumps(reply))
""")
        for role, name in (("driver", "driver"), ("probe", "live-probe")):
            executable(kit, name, "import runpy\nrunpy.run_path(" + repr(str(Path(rudolph_demo.__file__).resolve()))
                       + ")['adapter'](" + repr(str(self.home)) + ", " + repr(role) + ", True)\n")
        folder = self.home

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                active = (folder / "active").read_text()
                self.send_response(200)
                self.send_header("X-Revision", active)
                self.end_headers()
                self.wfile.write((folder / active).read_bytes())

        with patch.dict(os.environ, HOME=str(self.root)), HTTPServer((LOOPBACK, 0), Site) as server:
            thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:
                self.cli(*self.options, "--environment", "wrong", error=True)
                result = self.setup_home("--environment", "preview")
                self.assertEqual(result["autopilot"]["evidence"], "host_report")
                self.assertEqual(result["autopilot"]["host_tests"], ["test_page.py"])
                base = self.git("rev-parse", "HEAD")
                (folder / "port").write_text(str(server.server_port))
                (folder / "active").write_text(base)
                (folder / base).write_text(PAGE)
                self.wishes.write_text(WISH)
                self.wait(lambda: "Live and checked" in self.report.read_text() or not elf.running(self.board))
                self.assertIn("Live and checked", self.report.read_text())
                self.assertNotEqual(base, (folder / "active").read_text())
                self.assertEqual(base, self.git("rev-parse", "HEAD"))
            finally:
                self.stop()
                server.shutdown()
                thread.join()
