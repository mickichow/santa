# Provider and database integrations

Sleigh Ride generates an [application kit](application-hosting.md) for a specific GitHub project, branch and environment. It can promote an already staged release through a Lambda alias or a Kubernetes Service, check one to four live origins, and verify database compatibility. It advances the private Git copy only. Your existing pipeline still builds or publishes the inactive version.

## Preview a target

Use a reviewed Santa checkout, a local Docker image ID, a private target file and a synthetic test application. For example, preview a change to label.txt.

```sh
python3 -B -m runtime sleigh-ride "$project" --autopilot 24 --app-image "$image" \
  --file label.txt --app-routes /label /health --environment preview --infrastructure "$target"
```

The preview makes no network calls. Check its files, test commands, programs, traffic target, staging and live origins, database fields, time budget and grants. On approval repeat the exact command with `--apply "$code"`. Applying rehearses locally, reads the actual baseline and arms the watcher after success. No trial traffic switch reaches the provider. A later eligible wish can switch traffic without another prompt. [Project policy and grants](task-board.md#owner-policy) still govern every action.

The target is JSON. Keep it and credential files outside both checkouts in owner-controlled directories, with mode 0600. Use absolute canonical paths. To reuse a target, save it under `~/.santa/targets/OWNER/REPO/ENVIRONMENT.json`. Sleigh Ride looks there for the explicitly selected non-sandbox environment when using an application image without an explicit target or local host. The generated kit binds the approved settings. Changing the original JSON does not redirect an installed kit.

## Kubernetes example

Replace every placeholder with a confirmed target. The optional database section checks only the designated columns. The API origin must use HTTPS. The CA file contains the trusted cluster certificate chain. The credentials file contains a scoped bearer token. Limit access to reading and patching the named Service. Keep real credentials out of the JSON, project, issue and model context.

```json
{
  "project": "demo/atlas",
  "branch": "main",
  "environment": "preview",
  "provider": {
    "kind": "kubernetes",
    "api": "https://cluster.example.invalid",
    "ca": "/operator/cluster-ca",
    "credentials": "/operator/service-token",
    "namespace": "example",
    "service": "web",
    "uid": "service-uid",
    "staging": "https://stage.example.invalid",
    "origins": ["https://east.example.invalid", "https://west.example.invalid"]
  },
  "database": {
    "kind": "postgres",
    "host": "db.example.invalid",
    "port": 5432,
    "database": "library",
    "schema": "public",
    "user": "inspector",
    "credentials": "/operator/pgpass",
    "ca": "/operator/database-ca",
    "columns": {"books": {"id": "integer", "title": "text"}}
  }
}
```

Use a dedicated Service that already selects the serving pods with `santa-revision` set to the full 40-character Git commit. The staging pipeline prepares a healthy, isolated pool carrying the candidate label. Trust the orchestrator to bind the label to the exact approved build. Keep the old pool running through verification. The driver uses a [conditional Kubernetes patch](https://kubernetes.io/docs/reference/using-api/api-concepts/#updates-to-existing-resources) that tests the UID, resource version and current selector and replaces only the revision label. It checks the response and reads the Service again.

## AWS Lambda

Replace the provider object with the following shape. Use AWS CLI v2 on the operator host. Supply a private shared credentials file with a dedicated default profile. Scope access to reading the function versions and reading and changing the named alias. Use a single unweighted alias with published numeric versions.

```json
{
  "kind": "lambda",
  "function": "arn:aws:lambda:us-east-1:123456789012:function:library",
  "alias": "preview",
  "credentials": "/operator/lambda-credentials",
  "staging": "https://stage.example.invalid",
  "origins": ["https://preview.example.invalid"]
}
```

The serving and candidate versions need a description of `santa:` followed by the full Git SHA. Publish the exact unmodified Santa ZIP. The function must already support the tested HTTP application, for example through a compatible runtime layer. The driver checks the qualified function ARN and [published code digest](https://docs.aws.amazon.com/cli/latest/reference/lambda/list-versions-by-function.html) against the deterministic ZIP. To reproduce an initial bundle, use runtime.providers.archive on the committed deployment file set. The ZIP stores files uncompressed in sorted order with default ZipInfo timestamps and regular file mode 0644. The integration uses [UpdateAlias](https://docs.aws.amazon.com/cli/latest/reference/lambda/update-alias.html) with the observed revision ID. It leaves function code, infrastructure and weighted routing untouched.

## Staging and recovery

1. After independent verification and merge permission, Santa writes only the selected deployment files to the private workspace's `outbox/COMMIT.zip`. Give the trusted staging pipeline read-only access to that handoff alone. It must keep the previous release available, publish the candidate and serve its actual revision at the approved staging origin. Never publish an outbox file directly to production.
2. Santa waits for the staging GET to identify the candidate. A trusted layer must return X-Revision on both approved routes at every origin. Use uncached HTTPS with no redirects, transforms or compression. The staging responses must match the independent review. Missing evidence or a conflicting provider state prevents promotion.
3. After the private merge, deploy and rollback permission must both be valid. Santa checks the database contract and serving baseline, rechecks staging, then switches traffic conditionally. Every live origin must identify the exact revision and return the expected primary and protected responses. Only readbacks may repeat briefly while revisions converge.
4. A confirmed regression on the expected revision triggers a switch back and fresh verification. A timeout, conflict, lost acknowledgement or missing identity holds delivery for [reconciliation](rudolph.md#recovery-after-an-interruption). Never blindly retry. Plain Elf Check stays local. Use `elf-check "$home" --live` for explicitly authorized provider, database and HTTP reads plus an isolated reference run.

## Database boundaries

PostgreSQL requires psql and a least-privilege inspection role. Use a private password file and a verified TLS connection or an absolute local socket directory with ca set to null. The generated [read-only transaction](https://www.postgresql.org/docs/current/sql-set-transaction.html) compares information_schema column types. For a local SQLite database replace the database object with `{"kind":"sqlite","path":"/operator/library.sqlite","columns":{"books":{"title":"text"}}}`. Use lowercase identifiers and types. Both checks read metadata only. Extra columns are allowed. A database-only target needs an existing `--app-host`. Omit database when unnecessary.

For a separate **synthetic SQLite trial**, add `--app-sqlite fixtures/seed.sql migrations/change.sql` to an application preview. Review both committed SQL files first. The disposable container creates a fresh database for tests and another for serving. It applies the seed, checks integrity and foreign keys, takes a backup, exercises the migration, checks for a committed change and verifies restoration in a separate database. The application reads the migrated fixture via SANTA_DATABASE. SQL files stay out of deployment bundles. Never use production data as a fixture.

Traffic rollback cannot undo persistent effects. Live DDL, data writes, incompatible schema changes, new infrastructure, cache purges and irreversible operations require a separate release plan. Keep automated delivery disabled for such changes.
