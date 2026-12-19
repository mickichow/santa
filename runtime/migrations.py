"""One owner-confirmed, bounded expansion. No project SQL or agent input."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from . import infrastructure as infra
from .app_checks import digest
from .rules import require


def validate(db, external):
    spec = db["migration"]
    keys = {"table", "source", "column", "max_rows"}
    if db["kind"] == "postgres":
        keys.update(("writer", "credentials"))
        infra.short(spec["writer"])
        require(spec["writer"] != db["user"] and not external(spec["credentials"]).samefile(db["credentials"]),
                "Separate migration and catalog credentials")
    require(set(spec) == keys and type(spec["max_rows"]) is int and 1 <= spec["max_rows"] <= 10000,
            "Use a bounded copy of at most 10000 rows")
    table, old, new = (infra.short(spec[k]) for k in ("table", "source", "column"))
    require(old != new and new not in db["columns"].get(table, {})
            and db["columns"].get(table, {}).get(old) in ("integer", "text"),
            "Copy a declared text or integer column into a new column")


def database(record):
    return record.get("autopilot", {}).get("app", {}).get("infrastructure", {}).get("database", {})


def status(home, record):
    if "migration" not in database(record):
        return None
    path = home / "migration.json"
    require(not path.is_symlink(), "Invalid migration journal")
    if not path.exists():
        return "awaiting_approval"
    saved = json.loads(infra.private(path).read_text())
    require(saved["binding"] == digest(record) and saved["state"] in ("pending", "verified", "unchanged"),
            "Inspect the migration journal")
    return saved["state"]


def persist(path, value):
    from tempfile import NamedTemporaryFile
    require(not path.is_symlink(), "Invalid journal path")
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        json.dump(value, out)
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def sqlite(db, mode, evidence=None):
    require(mode in ("preview", "verify", "apply"), "Unknown migration operation")
    spec = db["migration"]
    name, src, dest = (infra.short(spec[k]) for k in ("table", "source", "column"))
    kind = db["columns"][name][src]
    file = infra.private(db["path"])
    identity = [file.stat().st_dev, file.stat().st_ino]
    uri = file.as_uri() + "?mode="
    table = '"' + name + '"'

    def execute(conn, sql):
        return conn.execute(sql).fetchall()

    def scan(conn, expanded=False):
        require(not execute(conn, "SELECT 1 FROM sqlite_schema WHERE type='trigger' OR "
                                  "upper(sql) LIKE 'CREATE VIRTUAL TABLE%'"), "Unsupported triggers or virtual tables")
        fields = execute(conn, f"PRAGMA table_xinfo({table})")
        require(fields and not any(r[-1] for r in fields), "Use a regular table without generated columns")
        if expanded:
            require(fields[-1][1] == dest and fields[-1][2].lower() == kind and fields[-1][3:6] == (0, None, 0),
                    "Unexpected new column")
            fields = fields[:-1]
            require(not execute(conn, f'SELECT 1 FROM {table} WHERE "{dest}" IS NOT "{src}" LIMIT 1'),
                    "Backfill verification failed")
        types = {row[1]: row[2].lower() for row in fields}
        require(types.get(src) == kind and dest not in types and
                all(infra.short(key) and val in ("text", "integer") for key, val in types.items()),
                "Unexpected table shape or existing destination")
        names = ",".join('"' + col + '"' for col in types)
        rows = execute(conn, f'SELECT {names} FROM {table} LIMIT {spec["max_rows"] + 1}')
        require(len(rows) <= spec["max_rows"], "Migration row limit exceeded")
        require(execute(conn, "PRAGMA integrity_check") == [("ok",)] and not execute(conn, "PRAGMA foreign_key_check"),
                "SQLite integrity check failed")
        return dict(identity=identity, rows=len(rows), schema=digest(fields), data=digest(sorted(map(digest, rows))))

    def expand(conn):
        conn.execute(f'ALTER TABLE {table} ADD COLUMN "{dest}" {kind}')
        conn.execute(f'UPDATE {table} SET "{dest}" = "{src}"')

    def check(conn):
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")

    def snapshot(conn, target):
        require(execute(conn, "PRAGMA page_size")[0][0] * execute(conn, "PRAGMA page_count")[0][0]
                <= 64 * 1024 * 1024, "Use a dedicated migration for large databases")
        deadline = time.monotonic() + 15

        def bounded(*_):
            require(time.monotonic() < deadline, "SQLite backup timed out")
        conn.backup(target, pages=128, progress=bounded)

    with closing(sqlite3.connect(uri + "ro", uri=True, timeout=2)) as source:
        check(source)
        if mode == "verify":
            with closing(sqlite3.connect(infra.private(evidence["backup"]).as_uri() + "?mode=ro", uri=True)) as saved:
                check(saved)
                require(scan(saved) == evidence["before"], "Inspect the recovery copy")
                return scan(source, True)
        if mode == "preview":
            with closing(sqlite3.connect(":memory:")) as trial:
                snapshot(source, trial)
                check(trial)
                before = scan(trial)
                expand(trial)
                require(scan(trial, True) == before, "Trial changed existing data")
                return before
        with closing(sqlite3.connect(uri + "rw", uri=True, timeout=2)) as writer:
            check(writer)
            require(execute(writer, "PRAGMA journal_mode")[0][0].lower() not in ("off", "memory"),
                    "Durable SQLite journaling required")
            writer.execute("PRAGMA synchronous=FULL")
            with writer:
                writer.execute("BEGIN IMMEDIATE")
                require(scan(writer) == evidence["before"], "Database changed after preview")
                with os.fdopen(os.open(evidence["backup"], os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"):
                    pass
                with closing(sqlite3.connect(evidence["backup"])) as saved:
                    snapshot(source, saved)
                    check(saved)
                    require(scan(saved) == evidence["before"], "Recovery data differs")
                expand(writer)
                require(scan(writer, True) == evidence["before"], "Migration postcondition failed")
    return evidence["before"]


def postgres(db, mode, evidence=None):
    require(mode in ("preview", "verify", "apply"), "Unknown migration operation")
    spec = db["migration"]
    validate(db, infra.private)
    name, src, dest = (infra.short(spec[k]) for k in ("table", "source", "column"))
    table = f'"{infra.short(db["schema"])}"."{name}"'
    kind = db["columns"][name][src]
    require(kind in ("integer", "text"), "Unsupported column type")
    args, env = infra.postgres_client(db, spec["writer"], spec["credentials"])
    env["PGOPTIONS"] = "-c statement_timeout=15000 -c lock_timeout=1500 -c search_path=pg_catalog"
    # Digest a sorted multiset. No production row leaves the server.
    def signature(relation, expanded=False):
        value = "to_jsonb(t)" + (f" - '{dest}'" if expanded else "")
        return ("(SELECT encode(sha256(convert_to(coalesce(string_agg(h,'' ORDER BY h),''),'UTF8')),'hex') "
                f"FROM (SELECT encode(sha256(convert_to(({value})::text,'UTF8')),'hex') h FROM {relation} t) q)")

    verify = mode == "verify"
    sql = "BEGIN ISOLATION LEVEL REPEATABLE READ" + (" READ ONLY; " if verify else "; ")
    if mode == "apply":
        sql += f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE NOWAIT; "
    guard = f"""
    DO $check$ BEGIN
      IF NOT EXISTS (SELECT FROM pg_class WHERE oid='{table}'::regclass AND relkind='r'
           AND NOT relrowsecurity AND NOT relispartition AND relpersistence='p'
           AND relowner=(SELECT oid FROM pg_roles WHERE rolname=current_user AND NOT rolsuper))
        OR EXISTS (SELECT FROM pg_event_trigger WHERE evtenabled <> 'D')
        OR EXISTS (SELECT FROM pg_inherits WHERE inhparent='{table}'::regclass OR inhrelid='{table}'::regclass)
        OR EXISTS (SELECT FROM pg_trigger WHERE tgrelid='{table}'::regclass AND NOT tgisinternal)
        OR EXISTS (SELECT FROM pg_rewrite WHERE ev_class='{table}'::regclass)
        OR EXISTS (SELECT FROM pg_attribute WHERE attrelid='{table}'::regclass AND attnum>0 AND NOT attisdropped
             AND (attgenerated<>'' OR atttypid NOT IN ('integer'::regtype, 'text'::regtype, 'bigint'::regtype)))
        OR NOT EXISTS (SELECT FROM pg_attribute WHERE attrelid='{table}'::regclass AND attname='{src}'
             AND atttypid='{kind}'::regtype AND NOT attisdropped)
        OR (SELECT count(*) FROM (SELECT FROM {table} LIMIT {spec['max_rows'] + 1}) limited) > {spec['max_rows']}
        OR pg_table_size('{table}'::regclass) > {67108864 if not verify else 268435456}
      THEN RAISE EXCEPTION 'Unsupported migration target'; END IF;
    END $check$; """
    sql += guard
    if mode == "preview":
        sql += f"CREATE TEMP TABLE trial ON COMMIT DROP AS TABLE {table}; "
    if evidence:
        backup = '"' + infra.short(evidence["backup"]) + '".original'
        old = evidence["before"]
        require(type(old["identity"]) is int and all(re.fullmatch("[a-f0-9]{64}", old[k]) for k in ("data", "schema")),
                "Malformed preview fingerprint")
    shape = ("(SELECT encode(sha256(convert_to(jsonb_agg(to_jsonb(a) ORDER BY a.attnum)::text,'UTF8')),'hex') "
             f"FROM pg_attribute a WHERE attrelid='{table}'::regclass AND attnum>0 AND NOT attisdropped "
             f"AND attname<>'{dest}')")
    if mode == "apply":
        sql += f"""DO $guard$ BEGIN
        IF '{table}'::regclass::oid <> {old['identity']} OR {signature(table)} <> '{old['data']}'
           OR {shape} <> '{old['schema']}' THEN RAISE EXCEPTION 'Stale preview'; END IF;
        END $guard$;
        CREATE SCHEMA "{evidence['backup']}";
        REVOKE ALL ON SCHEMA "{evidence['backup']}" FROM PUBLIC;
        CREATE TABLE {backup} AS TABLE {table};
        REVOKE ALL ON {backup} FROM PUBLIC;
        DO $backup$ BEGIN
          IF {signature(backup)} <> '{old['data']}'
             OR EXISTS (SELECT FROM pg_namespace n, aclexplode(n.nspacl) a
                WHERE n.nspname='{evidence['backup']}' AND a.grantee<>n.nspowner)
             OR EXISTS (SELECT FROM pg_class c, aclexplode(c.relacl) a
                WHERE c.oid='{backup}'::regclass AND a.grantee<>c.relowner)
          THEN RAISE EXCEPTION 'Invalid or shared recovery copy'; END IF;
        END $backup$; """
    target = "pg_temp.trial" if mode == "preview" else table
    if verify:
        sql += f"""DO $shape$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_attribute WHERE attrelid='{table}'::regclass
            AND attname='{dest}' AND atttypid='{kind}'::regtype AND NOT attisdropped
            AND NOT attnotnull AND NOT atthasdef) THEN RAISE EXCEPTION 'Unexpected column'; END IF;
        END $shape$; """
    else:
        sql += f'ALTER TABLE {target} ADD COLUMN "{dest}" {kind}; UPDATE {target} SET "{dest}"="{src}"; '
    original = table if mode == "preview" else backup
    sql += f"""DO $verify$ BEGIN
      IF EXISTS (SELECT FROM {target} WHERE "{dest}" IS DISTINCT FROM "{src}")
         OR {signature(target, True)} <> {signature(original)}
      THEN RAISE EXCEPTION 'Migration check failed'; END IF;
    END $verify$;
    SELECT json_build_object('identity','{table}'::regclass::oid::integer,
      'rows',(SELECT count(*) FROM {table}),'schema',{shape},'data',{signature(table, mode != 'preview')});
    """
    sql += "COMMIT;" if mode == "apply" else "ROLLBACK;"
    return infra.invoke(db, [*args, "-c", sql], env)


def run(home, code=None, reconcile=False):
    import fcntl
    from . import elf, autopilot

    elf.private(home)
    home = home.resolve()
    cfg, copy = elf.managed(home)
    root = cfg["board"]
    record = json.loads((home / "sleigh.json").read_text())
    db = database(record)
    require("migration" in db and copy.base == record["revision"], "Expected the original migration workspace")
    spec = db["migration"]
    require(db["kind"] in ("sqlite", "postgres"), "Unsupported database")
    operation = sqlite if db["kind"] == "sqlite" else postgres
    state_file = home / "migration.json"
    lock = root / "runner.lock"
    require(not lock.is_symlink(), "Invalid controller lock")
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        board = elf.snapshot(root)
        require(not board.get("delivery") and not board["tasks"] and (reconcile or not board["paused"])
                and all(board[k] == cfg[k] for k in ("project", "branch", "environment")),
                "Use a stopped, clean setup board")
        current = status(home, record)
        if current == "verified":
            return dict(status="verified", reused=True)
        binding = digest(record)
        if current == "pending":
            require(reconcile and not code, "Inspect the pending migration and use --reconcile")
            saved = json.loads(state_file.read_text())
            try:
                require(operation(db, "verify", saved) == saved["before"], "Review the committed database")
            except (ValueError, sqlite3.Error, OSError):
                # If the column exists, an inconclusive verification must remain pending.
                require(spec["column"] not in infra.catalog(db)[spec["table"]], "Inspect the committed data and backup")
                require(operation(db, "preview") == saved["before"], "Restore or inspect changed data")
                (home / "migration-preview.json").unlink(missing_ok=True)
                persist(state_file, dict(saved, state="unchanged"))
                return dict(status="unchanged", action="Review a fresh migration preview")
        else:
            require(not reconcile, "No pending migration")
            require(elf.diagnose(home, installing=True)["status"] == "ready", "Check workspace and grant validity")
            infra.database(record["autopilot"]["app"])
            before = operation(db, "preview")
            proposal = dict(binding=binding, before=before)
            if not code:
                expires = int(time.time()) + 900
                nonce = secrets.token_hex(12)
                plan = dict(proposal, expires=expires, nonce=nonce)
                persist(home / "migration-preview.json", plan)
                return dict(status="preview", approval=digest(plan), expires=expires, rows=before["rows"],
                            project=cfg["project"], environment=cfg["environment"], revision=copy.base,
                            engine=db["kind"], target=db.get("path") or [db["host"], db["port"], db["database"], db["schema"]],
                            table=spec["table"], source=spec["source"], column=spec["column"],
                            max_rows=spec["max_rows"], rehearsal="passed", starts_watcher_on_success=True,
                            backup="private full file" if db["kind"] == "sqlite" else "private table of original rows")
            preview = json.loads(infra.private(home / "migration-preview.json").read_text())
            require(code == digest(preview) and int(time.time()) < preview["expires"]
                    and all(preview[k] == v for k, v in proposal.items()), "Review a fresh preview for the exact data")
            require(autopilot.current(board, record["autopilot"]) and not (home / "suspended").exists(),
                    "Check expiry or suspension before migrating")
            autopilot.readback(record["autopilot"], copy, [], network=True)
            latest = elf.snapshot(root)
            require(int(time.time()) < preview["expires"] and not (home / "suspended").exists()
                    and not latest["paused"] and not latest["tasks"] and not latest.get("delivery")
                    and autopilot.current(latest, record["autopilot"]),
                    "Migration authorization expired or stopped")
            name = "santa_recovery_" + secrets.token_hex(10)
            backup = name if db["kind"] == "postgres" else str(home / (name + ".sqlite3"))
            saved = dict(proposal, state="pending", backup=backup, approval=code)
            persist(state_file, saved)
            (home / "migration-preview.json").unlink()
            operation(db, "apply", saved)
            require(operation(db, "verify", saved) == before, "Inspect committed data before restarting")
        autopilot.readback(record["autopilot"], copy, [], network=True)
        persist(state_file, dict(saved, state="verified"))
        return dict(status="verified", backup=saved["backup"], rows=saved["before"]["rows"], running=False)
