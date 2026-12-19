"""Rehearse and recover bounded migrations on disposable databases only."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evals.test_apps import AppFixture
from evals.test_infrastructure import private
from runtime import elf, infrastructure, migrations


def target():
    return dict(columns={"books": {"label": "text"}},
                migration=dict(table="books", source="label", column="caption", max_rows=3))


def fixture(root):
    path = root / "store"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("CREATE TABLE books(id INTEGER PRIMARY KEY, label TEXT);"
                         "INSERT INTO books VALUES(1,'fiction'),(2,NULL),(3,'fiction');")
    path.chmod(0o600)
    return dict(kind="sqlite", path=str(path), **target())


class MigrationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_sqlite_guards_and_atomic_failure(self):
        db = fixture(self.root)
        plan = dict(before=migrations.sqlite(db, "preview"), backup=str(self.root / "backup"))
        db["migration"]["max_rows"] = 2
        self.assertRaises(ValueError, migrations.sqlite, db, "preview")
        db["migration"]["max_rows"] = 3
        with closing(sqlite3.connect(db["path"])) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self.assertRaises(sqlite3.OperationalError, migrations.sqlite, db, "apply", plan)
            conn.rollback()
            self.assertFalse(Path(plan["backup"]).exists())
            conn.execute("CREATE TRIGGER changing AFTER UPDATE ON books BEGIN SELECT 1; END")
            self.assertRaises(ValueError, migrations.sqlite, db, "preview")
            conn.execute("DROP TRIGGER changing")
            # Deny the UPDATE after ALTER so that both changes must roll back.
            original = sqlite3.connect

            def deny_update(filename, **kwargs):
                handle = original(filename, **kwargs)
                if str(filename).endswith("?mode=rw"):
                    handle.set_authorizer(lambda op, *_: sqlite3.SQLITE_DENY
                                          if op == sqlite3.SQLITE_UPDATE else sqlite3.SQLITE_OK)
                return handle

            with patch("runtime.migrations.sqlite3.connect", deny_update):
                self.assertRaises(sqlite3.DatabaseError, migrations.sqlite, db, "apply", plan)
            self.assertTrue(Path(plan["backup"]).exists())
            self.assertEqual(conn.execute("SELECT * FROM books").fetchall(),
                             [(1, "fiction"), (2, None), (3, "fiction")])

    def test_postgres_rehearse_reject_stale_backfill_and_verify(self):
        directory = os.environ.get("SANTA_TEST_PG")
        if not directory:
            self.skipTest("Disposable PostgreSQL cluster required")
        db = dict(kind="postgres", host=directory, port=5432, database="postgres", user="inspector",
                  schema="public", ca=None, credentials=private(self.root / "reader", ""),
                  **infrastructure.binary("psql", self.root), **target())
        db["migration"].update(writer="migrator", credentials=private(self.root / "writer", ""))
        migrations.validate(db, infrastructure.private)
        before = migrations.postgres(db, "preview")
        self.assertEqual(before["rows"], 3)
        self.assertNotIn("fiction", str(before))
        plan = dict(before=before, backup="santa_recovery_demo")
        args, env = infrastructure.postgres_client(db, db["user"], db["credentials"])
        with subprocess.Popen([db["binary"], *args], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True) as reader:
            reader.stdin.write("BEGIN; SELECT count(*) FROM public.books;\n")
            reader.stdin.flush()
            self.assertEqual(reader.stdout.readline().strip(), "3")
            self.assertRaises(ValueError, migrations.postgres, db, "apply", plan)
            reader.communicate("ROLLBACK;\n", timeout=5)
        stale = dict(plan, before=dict(before, data="0"*64))
        self.assertRaises(ValueError, migrations.postgres, db, "apply", stale)
        self.assertNotIn("caption", infrastructure.catalog(db)["books"])
        self.assertEqual(migrations.postgres(db, "apply", plan), before)
        self.assertEqual(migrations.postgres(db, "verify", plan), before)
        self.assertEqual(infrastructure.catalog(db)["books"]["caption"], "text")
        self.assertRaises(ValueError, migrations.postgres, db, "preview")


class MigrationIntegrationTest(AppFixture):
    def setUp(self):
        super().setUp()
        self.serve()
        self.addCleanup(self.stop)
        self.db = fixture(self.root)
        spec = dict(project="demo/atlas", branch="main", environment="preview", database=self.db)
        self.options.extend(["--infrastructure", private(self.root / "spec", json.dumps(spec))])

    def test_separate_exact_approval_and_recovery(self):
        self.assertEqual(self.setup_home()["status"], "awaiting_migration")
        self.assertFalse(elf.running(self.board))
        self.cli("elf-check", self.home, "--start", error=True)
        self.cli("run", self.profile, "--execute", error=True)
        preview = self.cli("migrate", self.home)
        self.assertNotIn("fiction", str(preview))
        self.cli("migrate", self.home, "--apply", "wrong", error=True)
        with patch("runtime.migrations.time.time", return_value=preview["expires"] + 1):
            self.assertRaisesRegex(ValueError, "fresh preview", migrations.run, self.home, preview["approval"])
        with closing(sqlite3.connect(self.db["path"])) as conn:
            conn.executescript("UPDATE books SET label='new' WHERE id=1;")
            self.cli("migrate", self.home, "--apply", preview["approval"], error=True)
            self.assertEqual(len(conn.execute("SELECT * FROM books").description), 2)
            fresh = self.cli("migrate", self.home)
            result = self.cli("migrate", self.home, "--apply", fresh["approval"])
            self.assertEqual(result["status"], "verified")
            self.assertTrue(result["running"])
            self.stop()
            self.assertEqual(conn.execute("SELECT * FROM books").fetchall(),
                             [(1, "new", "new"), (2, None, None), (3, "fiction", "fiction")])
            with closing(sqlite3.connect(result["backup"])) as copy:
                self.assertEqual(copy.execute("SELECT * FROM books").fetchall(),
                                 [(1, "new"), (2, None), (3, "fiction")])
            self.assertEqual(self.cli("elf-check", self.home)["migration"], "verified")
            conn.execute("ALTER TABLE books RENAME COLUMN caption TO missing")
            self.assertEqual(self.cli("elf-check", self.home, "--live", error=True)["status"], "blocked")

    def test_lost_reply_never_repeats_write(self):
        self.setup_home()
        code = self.cli("migrate", self.home)["approval"]
        operation = migrations.sqlite

        def lost(db, mode, evidence=None):
            value = operation(db, mode, evidence)
            if mode == "apply":
                raise OSError("lost response")
            return value

        with patch("runtime.migrations.sqlite", lost):
            self.assertRaises(OSError, migrations.run, self.home, code)
        self.cli("migrate", self.home, "--apply", code, error=True)
        self.assertEqual(self.cli("elf-check", self.home, error=True)["migration"], "pending")
        backup = next(self.home.glob("santa_recovery_*.sqlite3"))
        moved = backup.rename(self.root / "unavailable")
        self.cli("migrate", self.home, "--reconcile", error=True)
        self.assertEqual(self.cli("elf-check", self.home, error=True)["migration"], "pending")
        moved.rename(backup)
        self.assertEqual(self.cli("migrate", self.home, "--reconcile")["status"], "verified")
        self.assertEqual(len(list(self.home.glob("santa_recovery_*"))), 1)
        self.assertFalse(elf.running(self.board))

    def test_interruption_before_commit_requires_fresh_approval(self):
        self.setup_home()
        code = self.cli("migrate", self.home)["approval"]
        operation = migrations.sqlite

        def abort(db, mode, evidence=None):
            if mode == "apply":
                raise OSError("interrupted")
            return operation(db, mode, evidence)

        with patch("runtime.migrations.sqlite", abort):
            self.assertRaises(OSError, migrations.run, self.home, code)
        self.assertEqual(self.cli("migrate", self.home, "--reconcile")["status"], "unchanged")
        self.cli("migrate", self.home, "--apply", code, error=True)
        fresh = self.cli("migrate", self.home)["approval"]
        self.assertNotEqual(fresh, code)
        self.assertFalse(elf.running(self.board))
        self.assertEqual(migrations.run(self.home, fresh)["status"], "verified")


class TargetTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.stage = private(self.root / "stage", "trial")
        self.production = private(self.root / "live", "serving")

    def test_isolate_production_credentials_and_alias(self):
        from runtime import staging
        settings = dict(kind="lambda", alias="active", credentials=self.production)
        plan = dict(alias="staging", credentials=self.stage, dedicated_latest=True)
        for override in (dict(alias="active"), dict(dedicated_latest=False),
                         dict(credentials=self.production), dict(command="unknown")):
            with self.subTest(override=override):
                self.assertRaises(ValueError, staging.validate, dict(settings, pipeline=plan | override),
                                  infrastructure.private)
        staging.validate(dict(settings, pipeline=plan), infrastructure.private)

    def test_admission_cannot_substitute_unreviewed_workload(self):
        from copy import deepcopy
        from runtime import staging
        from unittest.mock import Mock
        source = Mock()
        source.read.return_value = {"app.py": "example"}
        app = dict(entry="app.py", deploy=["app.py"], routes=["/", "/health"])
        spec = dict(namespace="demo", image="runtime")
        _, desired = staging.manifests(app, source, spec, "a"*40, {"component": "web"})
        for change in (dict(image="different"), dict(args=["different"]), dict(envFrom=[{}])):
            item = deepcopy(desired)
            item["spec"]["template"]["spec"]["containers"][0].update(change)
            self.assertRaises(ValueError, staging.check_deployment, item, desired)

    def test_no_project_sql_or_unbounded_writes(self):
        db = fixture(self.root)
        for extra in (dict(sql="SELECT 1"), dict(max_rows=10001), dict(max_rows=True),
                      dict(column="label"), dict(source="undeclared"), dict(column="invalid name")):
            with self.subTest(override=extra):
                self.assertRaises(ValueError, migrations.validate, dict(db, migration=db["migration"] | extra),
                                  infrastructure.private)
