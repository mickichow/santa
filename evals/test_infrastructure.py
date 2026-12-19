"""Isolated provider API exercises. No real accounts, clusters or user databases."""

from base64 import b64encode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from evals.test_apps import AppFixture, PYTHON
from evals.test_sleigh import WISH
from runtime import app_checks, elf, infrastructure, providers
from runtime.rudolph_demo import LOOPBACK
from runtime.sleigh import inspect


def private(path, content):
    path.write_text(content)
    path.chmod(0o600)
    return str(path)


def serve(case, handler, tls=False):
    server = HTTPServer((LOOPBACK, 0), handler)
    if tls:
        cert, key = case.root / "certificate", case.root / "tls-key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=fixture", "-addext", "subjectAltName=IP:" + LOOPBACK,
                        "-out", cert, "-keyout", key], capture_output=True, check=True)
        cert.chmod(0o600)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, args=(0.03,), daemon=True)
    thread.start()
    case.addCleanup(server.server_close)
    case.addCleanup(thread.join)
    case.addCleanup(server.shutdown)
    scheme = "https" if tls else "http"
    return f"{scheme}://{LOOPBACK}:{server.server_port}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, value, revision=None, status=200):
        self.send_response(status)
        if revision is not None:
            self.send_header("X-Revision", revision)
        self.end_headers()
        self.wfile.write(value if isinstance(value, bytes) else json.dumps(value).encode())


class PromotionTest(AppFixture):
    def setUp(self):
        super().setUp()
        self.current = self.stage = self.base
        self.switched = []
        self.conflict = False
        self.fault = ""
        case = self

        self.events = []
        self.deployment = None

        class Cluster(Handler):
            def do_POST(self):
                case.assertEqual(self.headers["Authorization"], "Bearer trial")
                item = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                dry = self.path.endswith("?dryRun=All")
                case.events.append(("trial " if dry else "") + item["kind"])
                if item["kind"] == "ConfigMap":
                    case.assertTrue(item["immutable"])
                    if not dry:
                        case.assertEqual(set(item["data"].values()), {PYTHON, "Help"})
                else:
                    pod = item["spec"]["template"]["spec"]
                    case.assertFalse(pod["automountServiceAccountToken"])
                    case.assertTrue(pod["securityContext"]["runAsNonRoot"])
                    item["metadata"].update(uid="pool", generation=1)
                    if not dry:
                        case.deployment = item
                self.send(item, status=201)

            def do_GET(self):
                if "/deployments/" in self.path:
                    case.assertEqual(self.headers["Authorization"], "Bearer trial")
                    case.assertTrue(self.path.endswith(case.deployment["metadata"]["name"]))
                    self.send(case.deployment | dict(status=dict(observedGeneration=1,
                                                                availableReplicas=1, updatedReplicas=1)))
                    return
                stage = self.path.endswith("/preview")
                name = "preview" if stage else "web"
                case.assertEqual(self.path, "/api/v1/namespaces/example/services/" + name)
                case.assertEqual(self.headers["Authorization"], "Bearer trial" if stage else "Bearer synthetic")
                case.requests.append(self.command)
                self.send(dict(kind="Service", apiVersion="v1",
                               metadata=dict(uid="stage" if stage else "immutable", namespace="example", name=name,
                                             resourceVersion=str((case.events.count("stage") if stage else len(case.switched)) + 1)),
                               spec=dict(selector={"santa-revision": case.stage if stage else case.current,
                                                   "component": "web"})))

            def do_PATCH(self):
                changes = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stage = self.path.endswith("/preview")
                case.assertEqual(self.headers["Content-Type"], "application/json-patch+json")
                case.assertEqual(changes[:-1], [
                    dict(op="test", path="/metadata/uid", value="stage" if stage else "immutable"),
                    dict(op="test", path="/metadata/resourceVersion", value="1" if stage else str(len(case.switched) + 1)),
                    dict(op="test", path="/spec/selector/santa-revision", value=case.stage if stage else case.current)])
                case.assertEqual(changes[-1]["op"], "replace")
                case.assertEqual(changes[-1]["path"], "/spec/selector/santa-revision")
                if case.conflict:
                    self.send_error(409)
                    return
                if stage:
                    case.events.append("stage")
                    case.stage = changes[-1]["value"]
                else:
                    case.events.append("live")
                    case.current = changes[-1]["value"]
                    case.switched.append(case.current)
                self.do_GET()

        def origin(label):
            class App(Handler):
                def do_GET(self):
                    rev = case.stage if label == "stage" else case.current
                    case.requests.append((label, self.path, rev))
                    body = b"Hlep" if rev == case.base else b"Help"
                    if label == "stage" and case.fault == "stage" and rev != case.base:
                        body = b"different"
                    if self.path == "/health":
                        body = b"ready"
                        if label == "second" and case.fault == "regression" and rev != case.base:
                            body = b"broken"
                    if label == "second" and case.fault == "unknown" and rev != case.base:
                        rev = case.base
                    self.send(body, rev)
            return serve(case, App)

        database = self.root / "live.sqlite"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE library (label TEXT)")
        connection.close()
        database.chmod(0o600)
        self.target = dict(project="demo/atlas", branch="main", environment="preview",
                           database=dict(kind="sqlite", path=str(database), columns={"library": {"label": "text"}}),
                           provider=dict(kind="kubernetes", service="web", namespace="example", uid="immutable",
                                         api=serve(self, Cluster, True), ca=str(self.root / "certificate"),
                                         credentials=private(self.root / "credential", "synthetic"),
                                         staging=origin("stage"), origins=[origin("first"), origin("second")]))
        self.spec = self.root / "deployment.json"
        private(self.spec, json.dumps(self.target))
        self.options.extend(["--infrastructure", self.spec, "--environment", "preview"])

    def automated(self):
        self.target["provider"]["pipeline"] = dict(service="preview", uid="stage",
            credentials=private(self.root / "staging-token", "trial"), image="example/runtime@sha256:" + "4"*64)
        private(self.spec, json.dumps(self.target))
        self.addCleanup(self.stop)
        self.assertEqual(self.setup_home()["autopilot"]["pipeline"], "managed")
        self.assertEqual(self.events, ["trial ConfigMap", "trial Deployment"])
        self.assertIsNone(self.deployment)
        self.wishes.write_text(WISH)
        self.wait(lambda: "Live and checked" in self.report.read_text() or not elf.running(self.board))

    def test_managed_pipeline(self):
        self.automated()
        self.assertEqual(self.events[2:], ["ConfigMap", "Deployment", "stage", "live"], self.report.read_text())
        self.assertEqual(self.switched, [self.stage])
        self.assertNotEqual(self.stage, self.base)
        self.assertIn("Live and checked", self.report.read_text())

    def test_failed_stage_holds_without_promotion_or_retry(self):
        self.fault = "stage"
        self.automated()
        self.assertTrue(self.owner("deliveries")["pending"], self.report.read_text())
        self.cli("elf-check", self.home, "--start", error=True)
        self.assertEqual(self.events[2:], ["ConfigMap", "Deployment", "stage"])
        self.assertEqual(self.current, self.base)
        self.assertFalse(self.switched)

    def promote(self):
        self.addCleanup(self.stop)
        self.setup_home()
        self.assertFalse(self.switched)
        self.wishes.write_text(WISH)
        self.wait(lambda: "awaiting_staging" in self.report.read_text() or not elf.running(self.board))
        self.assertIn("awaiting_staging", self.report.read_text())
        self.assertFalse(self.switched)
        packages = list((self.home / "outbox").glob("*.zip"))
        self.assertEqual(len(packages), 1)
        with ZipFile(packages[0]) as bundle:
            self.assertEqual(set(bundle.namelist()), {"app.py", "label.txt"})
            self.assertEqual(bundle.read("label.txt"), b"Help")
        self.stage = packages[0].stem
        self.wait(lambda: "Live and checked" in self.report.read_text() or not elf.running(self.board))

    def test_production_promotes_only_staged_bundle(self):
        preview = self.cli(*self.options)
        self.assertFalse(self.requests or self.home.exists())
        self.assertNotIn("synthetic", json.dumps(preview))
        self.promote()
        self.assertEqual(self.switched, [self.stage])
        count = len(self.requests)
        status = self.cli("elf-check", self.home)
        self.assertEqual(len(self.requests), count)
        self.assertEqual(status["autopilot"]["serving"], "not_checked")
        status = self.cli("elf-check", self.home, "--live")
        self.assertEqual(status["autopilot"]["serving"], self.stage)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_second_origin_regression_rolls_back(self):
        self.fault = "regression"
        self.promote()
        self.assertEqual(self.switched, [self.stage, self.base])
        self.assertEqual(self.owner("list")["tasks"][0]["status"], "rolled_back")

    def test_unknown_origin_never_retries(self):
        self.fault = "unknown"
        self.promote()
        self.assertTrue(self.owner("deliveries")["pending"])
        self.cli("elf-check", self.home, "--start", error=True)
        self.assertEqual(self.switched, [self.stage])

    def test_conflict_cannot_overwrite_newer_service(self):
        self.conflict = True
        self.promote()
        self.assertTrue(self.owner("deliveries")["pending"])
        self.assertFalse(self.switched)

    def test_right_revision_wrong_staging_content_cannot_qualify(self):
        source = inspect(self.source, "main")
        proof = self.source.parent / "generated"
        proof.mkdir()
        private(proof / self.base, app_checks.digest(["Help", "ready"]))
        app = dict(infrastructure=self.target, routes=["/", "/health"])
        self.assertRaisesRegex(ValueError, "Staging differs", providers.staged, app, source, self.base)
        self.assertEqual(self.requests, [("stage", "/", self.base), ("stage", "/health", self.base)])
        self.assertFalse(self.switched)

    def test_only_exact_private_target_and_approved_columns(self):
        preview = self.cli(*self.options)
        self.target["provider"]["uid"] = "other"
        private(self.spec, json.dumps(self.target))
        self.cli(*self.options, "--apply", preview["approval"], error=True)
        self.target["provider"]["token"] = "embedded"
        private(self.spec, json.dumps(self.target))
        self.cli(*self.options, error=True)
        self.assertFalse(self.home.exists() or self.requests)
        self.target["database"]["columns"]["library"]["missing"] = "integer"
        self.assertRaises(ValueError, infrastructure.database, dict(infrastructure=self.target))

    def test_owner_target_discovery_never_promotes_a_repository_file(self):
        self.files["deployment.yaml"] = "kind: Deployment"
        self.commit()
        directory = self.root / ".santa" / "targets" / "demo" / "atlas"
        directory.mkdir(parents=True)
        file = directory / "preview.json"
        private(file, self.spec.read_text())
        with patch.dict(os.environ, HOME=str(self.root)):
            args = [*self.options[:-4], "--environment", "preview"]
            info = self.cli(*args)
            self.assertIn("deployment.yaml", info["findings"]["infrastructure"])
            self.assertEqual(info["findings"]["owner_target"], str(file))
            self.assertEqual(info["autopilot"]["destination"], "kubernetes")
            self.assertFalse(self.requests or self.home.exists())
            copied = self.source / "deployment.json"
            private(copied, self.spec.read_text())
            self.cli(*args, "--infrastructure", copied, error=True)

    def test_isolated_app_reads_migrated_synthetic_database(self):
        if not os.environ.get("SANTA_TEST_IMAGE"):
            self.skipTest("Disposable app database runs in CI")
        self.files.update({"seed.sql": "CREATE TABLE books(id INTEGER PRIMARY KEY); INSERT INTO books VALUES(1);",
                           "up.sql": "ALTER TABLE books ADD COLUMN label TEXT DEFAULT 'Library';"})
        self.commit()
        app = dict(entry="app.py", tests=[], image=self.image, docker=shutil.which("docker"), routes=["/", "/health"],
                   sqlite=["seed.sql", "up.sql"], initial=self.base, repo=str(self.source),
                   branch="main", project="demo/atlas")
        code = PYTHON.replace('Path("label.txt").read_text()', 'label')
        files = {"app.py": "import os, sqlite3\nlabel = sqlite3.connect(os.environ['SANTA_DATABASE']).execute("
                           "'SELECT label FROM books').fetchone()[0]\n" + code}
        self.assertEqual(app_checks.measure(app, files, self.base), ["Library", "ready"])


class DatabaseTest(unittest.TestCase):
    def test_sqlite_migration_and_restoration(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "trial.sqlite"
            seed = "CREATE TABLE books(id INTEGER PRIMARY KEY); INSERT INTO books VALUES(1);"
            app_checks.sqlite_trial(file, [seed, "ALTER TABLE books ADD COLUMN title TEXT;"])
            db = sqlite3.connect(file)
            self.assertEqual(db.execute("SELECT id, title FROM books").fetchall(), [(1, None)])
            db.close()
            self.assertRaises(ValueError, app_checks.sqlite_trial, ":memory:", [seed, "SELECT 1;"])

    def test_postgres_read_only_schema(self):
        directory = os.environ.get("SANTA_TEST_PG")
        if not directory:
            self.skipTest("Disposable PostgreSQL cluster runs in CI")
        with TemporaryDirectory() as tmp:
            db = dict(kind="postgres", host=directory, port=5432, database="postgres", user="inspector",
                      schema="public", ca=None, credentials=private(Path(tmp).resolve() / "pass", ""),
                      columns={"library": {"label": "text"}}, **infrastructure.binary("psql", Path(tmp)))
            app = dict(infrastructure=dict(database=db))
            infrastructure.database(app)
            db["columns"]["library"]["label"] = "integer"
            self.assertRaises(ValueError, infrastructure.database, app)


class LambdaTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        from runtime.workshop_demo import prepare
        setup, _, _ = prepare(self.root, fixture=dict(path="label.txt", content="Hlep"), empty=True)
        self.source = inspect(setup["repo"], "main")
        self.base = self.source.base
        self.sha = self.source.build({"label.txt": "Help"}, "workshop/release", lambda: None)
        self.arn = "arn:aws:lambda:us-east-1:123456789012:function:library"
        self.p = dict(kind="lambda", alias="active", function=self.arn,
                      credentials=private(self.root / "dummy", "[default]\naws_access_key_id=test\naws_secret_access_key=test\n"))
        self.app = dict(deploy=["label.txt"], infrastructure=dict(provider=self.p))
        self.versions = [
            dict(Version=str(n), FunctionArn=self.arn + ":" + str(n), Description="santa:" + sha,
                 CodeSha256=b64encode(sha256(providers.archive(self.app, self.source, sha)).digest()).decode())
            for n, sha in enumerate((self.base, self.sha), 1)]
        self.current = "1"
        self.writes = []

    def alias(self):
        return dict(FunctionVersion=self.current, RevisionId="r" + str(len(self.writes)),
                    AliasArn=self.arn + ":active")

    def test_bad_digest_and_weighted_alias(self):
        with patch("runtime.providers.aws", return_value=[dict(id="2", description="santa:" + self.sha,
                                                              arn=self.arn + ":2", hash="wrong")]):
            self.assertRaises(ValueError, providers.versions, self.app, self.source, revision=self.sha)
        reply = self.alias() | dict(RoutingConfig=dict(AdditionalVersionWeights={"3": 0.2}))
        self.assertRaises(ValueError, providers.alias, self.p, reply)

    def test_real_aws_cli_against_loopback(self):
        if not shutil.which("aws"):
            self.skipTest("AWS CLI wire test runs in CI")
        case = self

        class Lambda(Handler):
            def do_GET(self):
                case.assertIn("functions/", self.path)
                if "/aliases/" in self.path:
                    self.send(case.alias())
                elif "/configuration" in self.path:
                    self.send(case.versions[int(case.current) - 1])
                elif "/versions" in self.path:
                    self.send(dict(Versions=case.versions))
                else:
                    self.send_error(404)

            def do_PUT(self):
                case.assertTrue(self.path.endswith("/aliases/active"))
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                case.assertEqual(payload["RevisionId"], case.alias()["RevisionId"])
                case.current = payload["FunctionVersion"]
                case.writes.append(case.current)
                self.send(case.alias())

        url = serve(self, Lambda)
        self.p.update(infrastructure.binary("aws", self.root))

        def local(settings, argv, env):
            return infrastructure.invoke(settings, [*argv, "--endpoint-url", url], env)

        with patch("runtime.providers.invoke", local):
            self.assertEqual(providers.state(self.app, self.source)[0], self.base)
            for original, desired in ((self.base, self.sha), (self.sha, self.base)):
                result = providers.switch(self.app, self.source, original, desired, self.base)
                self.assertEqual(result["revision"], desired)
            self.assertEqual(self.writes, ["2", "1"])

    def test_managed_lambda_real_cli(self):
        if not shutil.which("aws"):
            self.skipTest("AWS CLI wire test runs in CI")
        from runtime.staging import lambda_stage
        from base64 import b64decode
        case = self
        self.latest = dict(RevisionId="initial", FunctionArn=self.arn, CodeSha256=self.versions[0]["CodeSha256"],
                           LastUpdateStatus="Successful", State="Active")
        self.preview = dict(AliasArn=self.arn + ":preview", FunctionVersion="1", RevisionId="original")

        class Stage(Handler):
            def do_GET(self):
                if self.path.endswith("/aliases/preview"):
                    self.send(case.preview)
                elif "/configuration?Qualifier=" in self.path:
                    self.send(case.versions[int(self.path[-1]) - 1])
                elif self.path.endswith("/configuration"):
                    self.send(case.latest)
                else:
                    self.send_error(404)

            def payload(self):
                return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            def do_PUT(self):
                payload = self.payload()
                if self.path.endswith("/code"):
                    case.assertEqual(payload["RevisionId"], "initial")
                    case.assertEqual(b64decode(payload["ZipFile"]), providers.archive(case.app, case.source, case.sha))
                    if payload.get("DryRun"):
                        case.writes.append("dry")
                        self.send({})
                    else:
                        case.writes.append("upload")
                        case.latest.update(RevisionId="next", CodeSha256=case.versions[1]["CodeSha256"])
                        self.send(case.latest)
                else:
                    case.assertTrue(self.path.endswith("/aliases/preview"))
                    case.assertEqual(payload, dict(RevisionId="original", FunctionVersion="2"))
                    case.writes.append("stage")
                    case.preview.update(FunctionVersion="2", RevisionId="new")
                    self.send(case.preview)

            def do_POST(self):
                case.assertTrue(self.path.endswith("/versions"))
                case.assertEqual(self.payload(), dict(RevisionId="next", CodeSha256=case.latest["CodeSha256"],
                                                       Description="santa:" + case.sha))
                case.writes.append("publish")
                self.send(case.versions[1])

        url = serve(self, Stage)
        self.p.update(infrastructure.binary("aws", self.root))
        p = dict(self.p, alias="preview", credentials=private(self.root / "stage", Path(self.p["credentials"]).read_text()))

        def local(settings, argv, env):
            return infrastructure.invoke(settings, [*argv, "--endpoint-url", url], env)

        with patch("runtime.providers.invoke", local):
            for dry in (True, False):
                lambda_stage(self.app, self.source, p, self.base, self.sha, dry, lambda: None)
                if dry:
                    self.assertEqual(self.writes, ["dry"])
            self.assertEqual(self.writes, ["dry", "upload", "publish", "stage"])
            self.assertEqual(self.current, "1")
