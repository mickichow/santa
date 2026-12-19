"""Owner-defined promotion targets, database contracts and trusted clients."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing

from .rules import Invalid, identifier, require
from .static_host import endpoint


def private(name):
    file = Path(name)
    require(file.is_absolute() and file.resolve(strict=True) == file and file.is_file()
            and file.stat().st_uid == os.getuid() and not file.stat().st_mode & 0o077,
            "Use a private owner-controlled file without links")
    return file


def binary(name, repo):
    from .sleigh import within
    location = shutil.which(name)
    require(location, "Install the local " + name + " client")
    file = Path(location).resolve(strict=True)
    require(not within(file, repo), "Use a trusted client outside the checkout")
    return dict(binary=str(Path(location).absolute()), fingerprint=sha256(file.read_bytes()).hexdigest())


def invoke(settings, argv, environment):
    executable = settings["binary"]
    require(sha256(Path(executable).read_bytes()).hexdigest() == settings["fingerprint"],
            "Review the changed integration client")
    try:
        result = subprocess.run([executable, *argv], env=dict(PATH="/usr/bin:/bin", HOME="/nonexistent",
                                **environment), stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=25, check=True)
        require(len(result.stdout) <= 1024 * 1024, "Oversized integration response")
        if argv[:2] == ["lambda", "update-function-code"] and "--dry-run" in argv and not result.stdout.strip():
            return {}
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Invalid("Integration command failed or returned incomplete evidence") from None


def origin(value):
    require(not endpoint(value).path, "Use an origin without a path")
    return value


def short(value):
    require(isinstance(value, str) and re.fullmatch("[a-z_][a-z0-9_]{0,62}", value),
            "Use a simple lowercase database identifier")
    return value


def settings(filename, app, original, home):
    from .sleigh import within

    def external(value):
        file = private(value)
        require(not within(file, original) and not within(file, home),
                "Keep infrastructure inputs outside the project and workspace")
        return file

    file = external(filename)
    require(file.stat().st_size <= 32768, "Use a small target description")
    data = json.loads(file.read_text())
    target = {"project", "branch", "environment"}
    require(isinstance(data, dict) and target <= data.keys() <= target | {"provider", "database"}
            and all(data[k] == app[k] for k in target) and app["environment"] != "sandbox"
            and ("provider" in data or "database" in data), "Check the exact infrastructure target")
    if "provider" in data:
        p = data["provider"]
        common = {"kind", "staging", "origins", "credentials"}
        if "pipeline" in p:
            from .staging import validate
            validate(p, external)
            common.add("pipeline")
        require(app["url"] is None and isinstance(p, dict) and isinstance(p["origins"], list)
                and 1 <= len(p["origins"]) <= 4, "Select a single provider and up to four live origins")
        sites = [origin(v).lower() for v in [p["staging"], *p["origins"]]]
        require(len(set(sites)) == len(sites), "Separate staging and live origins")
        external(p["credentials"])
        if p["kind"] == "lambda":
            require(set(p) == common | {"function", "alias"} and
                    re.fullmatch(r"arn:aws:lambda:[a-z0-9-]+:[0-9]{12}:function:[a-zA-Z0-9_-]{1,64}", p["function"])
                    and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", p["alias"]), "Pin a Lambda function and alias")
            p.update(binary("aws", original))
        else:
            require(p["kind"] == "kubernetes" and set(p) == common | {"api", "ca", "namespace", "service", "uid"}
                    and origin(p["api"]).startswith("https://")
                    and all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", p[k]) for k in ("namespace", "service"))
                    and identifier(p["uid"]), "Pin an HTTPS Kubernetes Service and UID")
            p["ca_digest"] = sha256(external(p["ca"]).read_bytes()).hexdigest()
    else:
        require(app["url"], "A live database requires an explicit application host")
    if "database" in data:
        db = data["database"]
        common = {"kind", "columns"}
        if "migration" in db:
            common.add("migration")
        columns = db["columns"]
        require(isinstance(columns, dict) and 1 <= len(columns) <= 32, "Declare required tables")
        for table, fields in columns.items():
            short(table)
            require(isinstance(fields, dict) and 1 <= len(fields) <= 64, "Declare required columns")
            for name, kind in fields.items():
                short(name)
                require(re.fullmatch("[a-z][a-z0-9_ ]{0,62}", kind), "Use a lowercase column type")
        if db["kind"] == "sqlite":
            require(set(db) == common | {"path"}, "Choose a single SQLite file")
            external(db["path"])
        else:
            require(db["kind"] == "postgres" and set(db) == common | {
                "host", "port", "database", "user", "schema", "credentials", "ca"},
                "Use a PostgreSQL catalog connection")
            for key in ("database", "user", "schema"):
                short(db[key])
            require(type(db["port"]) is int and 1 <= db["port"] <= 65535, "Invalid database port")
            external(db["credentials"])
            if db["host"].startswith("/"):
                require(db["ca"] is None and Path(db["host"]).is_dir() and "," not in db["host"],
                        "Choose a local PostgreSQL socket")
            else:
                require(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", db["host"]), "Invalid PostgreSQL host")
                db["ca_digest"] = sha256(external(db["ca"]).read_bytes()).hexdigest()
            db.update(binary("psql", original))
        if "migration" in db:
            from .migrations import validate
            validate(db, external)
    return data


def catalog(db):
    if db["kind"] == "sqlite":
        file = private(db["path"])
        try:
            with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=3)) as connection:
                connection.execute("PRAGMA query_only=ON")
                connection.execute("PRAGMA trusted_schema=OFF")
                result = {}
                for table in db["columns"]:
                    require(connection.execute("SELECT 1 FROM sqlite_schema WHERE name=? AND type='table'",
                                               (table,)).fetchone(), "Missing required table")
                    result[table] = {r[1]: r[2].lower() for r in connection.execute(
                        "SELECT * FROM pragma_table_info(?)", (table,))}
                return result
        except sqlite3.Error:
            raise Invalid("Cannot read the SQLite schema") from None
    args, env = postgres_client(db, db["user"], db["credentials"])
    tables = ",".join("'" + short(k) + "'" for k in db["columns"])
    schema = short(db["schema"])
    sql = ("BEGIN READ ONLY; SELECT coalesce(json_object_agg(table_name, cols), '{}'::json) FROM "
           "(SELECT table_name, json_object_agg(column_name, data_type) AS cols FROM information_schema.columns "
           f"WHERE table_schema='{schema}' AND table_name IN ({tables}) GROUP BY table_name) AS t; COMMIT")
    return invoke(db, [*args, "-c", sql], env)


def postgres_client(db, user, credentials):
    env = dict(PGPASSFILE=str(private(credentials)), PGCONNECT_TIMEOUT="5",
               PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=5000 -c search_path=pg_catalog")
    if db["ca"]:
        ca = private(db["ca"])
        require(sha256(ca.read_bytes()).hexdigest() == db["ca_digest"], "Database CA changed")
        env.update(PGSSLMODE="verify-full", PGSSLROOTCERT=str(ca))
    return ["-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1", "-h", db["host"], "-p", str(db["port"]),
            "-U", user, "-d", db["database"]], env


def database(app, migrated=False):
    db = app.get("infrastructure", {}).get("database")
    if db:
        fields = catalog(db)
        if migrated and "migration" in db:
            plan = db["migration"]
            table = plan["table"]
            require(fields.get(table, {}).get(plan["column"]) == db["columns"][table][plan["source"]],
                    "Missing or incompatible migrated column")
        require(all(fields.get(table, {}).get(name) == kind for table, cols in db["columns"].items()
                    for name, kind in cols.items()), "Required database columns or types changed")
