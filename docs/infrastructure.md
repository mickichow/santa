# Provider and database integrations

Sleigh Ride generates an [application kit](application-hosting.md) for a specific GitHub project, branch and environment. It can prepare and promote a release through a Lambda alias or a Kubernetes Service, check one to four live origins, and verify database compatibility. It advances the private Git copy only. Keep an existing staging pipeline or opt in to managed staging on existing resources.

## Preview a target

Use a reviewed Santa checkout, a local Docker image ID, a private target file and a synthetic test application. For example, preview a change to label.txt.

```sh
python3 -B -m runtime sleigh-ride "$project" --autopilot 24 --app-image "$image" \
  --file label.txt --app-routes /label /health --environment preview --infrastructure "$target"
```

The preview makes no network calls. Check its files, test commands, programs, traffic target, staging and live origins, database fields, time budget and grants. On approval repeat the exact command with `--apply "$code"`. Applying rehearses locally and reads the actual baseline. Managed staging also sends trial source to the provider for a dry run. Successful setup arms the watcher unless a migration is waiting. No trial traffic switch reaches the provider. A later eligible wish can switch traffic without another prompt. [Project policy and grants](task-board.md#owner-policy) still govern every action.

The target is JSON. Keep it and credential files outside both checkouts in owner-controlled directories, with mode 0600. Use absolute canonical paths. To reuse a target, save it under `~/.santa/targets/OWNER/REPO/ENVIRONMENT.json`. Sleigh Ride looks there for the explicitly selected non-sandbox environment when using an application image without an explicit target or local host. The generated kit binds the approved settings. Changing the original JSON does not redirect an installed kit.

## Kubernetes example

Replace every placeholder with a confirmed target. The example checks only the designated columns. The API origin must use HTTPS. The CA file contains the trusted cluster certificate chain. The credentials file contains a scoped bearer token. Limit access to reading and patching the named Service. Keep real credentials out of the JSON, project, issue and model context.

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

The serving and candidate versions need a description of `santa:` followed by the full Git SHA. Publish the exact unmodified Santa ZIP. The function must already support the tested HTTP application, for example through a compatible runtime layer. The driver checks the qualified function ARN and [published code digest](https://docs.aws.amazon.com/cli/latest/reference/lambda/list-versions-by-function.html) against the deterministic ZIP. To reproduce an initial bundle, use runtime.providers.archive on the committed deployment file set. The ZIP stores files uncompressed in sorted order with default ZipInfo timestamps and regular file mode 0644. The integration uses [UpdateAlias](https://docs.aws.amazon.com/cli/latest/reference/lambda/update-alias.html) with the observed revision ID. In external staging mode Santa never uploads code.

## Managed staging

The default is external staging. To have Sleigh Ride build the staging pipeline, add one of these objects as `provider.pipeline` before preview. Use a separate, least-privilege staging identity. Only the live identity may switch production traffic. Both staging and live must initially serve the exact approved baseline. Use dedicated resources, restricted networking and harmless GET routes. Staging runs the actual candidate, so prevent real-world effects from startup, background work and requests. Do not supply live data or secrets to the application. If a candidate needs privileged access, use a custom pipeline.

**Kubernetes**

```json
{
  "service": "staging",
  "uid": "staging-uid",
  "credentials": "/operator/staging-token",
  "image": "example/runtime@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
}
```

Pin a trusted runtime image compatible with the local trial. Use a dedicated namespace. Both Services must have identical selectors including an application label and `santa-revision`, different UIDs and target port 8080. The application must listen on all pod interfaces and serve the chosen routes. The generated non-root pod receives HOST, PORT and SANTA_REVISION. Keep the revision header under trusted ingress control. Grant the staging identity creation of immutable [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/) and Deployments, readback of Deployments and conditional patch and read access to the staging Service alone. Enforce pod security, network isolation, resource limits and allowed manifests at admission.

Setup requests server-side dry runs of both manifests. On delivery Santa packages the approved text files, creates one revision-named ConfigMap and Deployment, waits for the expected generation and ready replica, then conditionally switches staging. No existing pool is overwritten. Retain the old pool for rollback. Review and retire unused resources separately.

**AWS Lambda**

```json
{
  "alias": "staging",
  "credentials": "/operator/staging-credentials",
  "dedicated_latest": true
}
```

Use a dedicated ZIP function with two distinct unweighted aliases. Setting `dedicated_latest` confirms exclusive control of the unpublished version. It must start with the live ZIP digest. Remove all unqualified traffic and event sources. Both versions share function configuration and may share privileges. Only use this mode if that configuration is safe for the candidate. Keep configuration frozen during release. Grant the staging identity configuration and alias reads, [code upload](https://docs.aws.amazon.com/cli/latest/reference/lambda/update-function-code.html), [version publication](https://docs.aws.amazon.com/cli/latest/reference/lambda/publish-version.html) and updates to the staging alias alone.

Setup sends the ZIP with the provider dry-run option. A dry run cannot demonstrate runtime behavior or all later permissions. During delivery Santa conditions the upload on the observed revision, checks convergence and the exact code digest, publishes a version and switches the staging alias conditionally. Keep previous versions available. If delivery stops or rolls back, inspect the staging target and unpublished code before resuming.

## Staging and recovery

1. After independent verification and merge permission, Santa writes only the selected deployment files to the private workspace's `outbox/COMMIT.zip`. For managed staging, Santa uses the same approved tree inside the delivery reservation. For external staging, give the trusted pipeline read-only access to that handoff alone. It must keep the previous release available, publish the candidate and serve its actual revision at the approved staging origin. Never publish an outbox file directly to production.
2. Santa waits for the staging GET to identify the candidate. A trusted layer must return X-Revision on both approved routes at every origin. Use uncached HTTPS with no redirects, transforms or compression. The staging responses must match the independent review. Missing evidence or a conflicting provider state prevents promotion.
3. After the private merge, deploy and rollback permission must both be valid. Santa checks the database contract and serving baseline, rechecks staging, then switches traffic conditionally. Every live origin must identify the exact revision and return the expected primary and protected responses. Only readbacks may repeat briefly while revisions converge.
4. A confirmed regression on the expected revision triggers a switch back and fresh verification. A timeout, conflict, lost acknowledgement or missing identity holds delivery for [reconciliation](rudolph.md#recovery-after-an-interruption). Never blindly retry. Plain Elf Check stays local. Use `elf-check "$home" --live` for explicitly authorized provider, database and HTTP reads plus an isolated reference run.

## Database boundaries

PostgreSQL requires psql and a least-privilege inspection role. Use a private password file and a verified TLS connection or an absolute local socket directory with ca set to null. The generated [read-only transaction](https://www.postgresql.org/docs/current/sql-set-transaction.html) compares information_schema column types. For a local SQLite database replace the database object with `{"kind":"sqlite","path":"/operator/library.sqlite","columns":{"books":{"title":"text"}}}`. Use lowercase identifiers and types. Both checks read metadata only. Extra columns are allowed. A database-only target needs an existing `--app-host`. Omit database when unnecessary.

For a separate **synthetic SQLite trial**, add `--app-sqlite fixtures/seed.sql migrations/change.sql` to an application preview. Review both committed SQL files first. The disposable container creates a fresh database for tests and another for serving. It applies the seed, checks integrity and foreign keys, takes a backup, exercises the migration, checks for a committed change and verifies restoration in a separate database. The application reads the migrated fixture via SANTA_DATABASE. SQL files stay out of deployment bundles. Never use production data as a fixture.

## Production migration

The optional `database.migration` plan covers **one additive, nullable column** on a small regular table. It copies an existing declared text or integer column, including nulls and duplicates, once. Subsequent writes are not synchronized. Confirm compatibility of old and new application versions, including queries using positional columns. Use a maintenance window, pause other writers and check your independent tested restore point. Avoid tables with sensitive data unless the owner has authorized every recovery copy and its retention. Run on a trusted host with restricted access.

For the PostgreSQL example above add the following object as `database.migration`. For SQLite omit both writer and credentials.

```json
{
  "table": "books",
  "source": "title",
  "column": "caption",
  "max_rows": 500,
  "writer": "migrator",
  "credentials": "/operator/migration-pgpass"
}
```

Use a dedicated non-superuser table owner, distinct from the inspector, with a separate password file and permission to create temporary tables and a private recovery schema. Check default privileges and keep the schema owner-only. Limit local SQLite files to private, durable storage. The initial SQLite database or PostgreSQL table must fit within 64 MiB and the selected table must fit the declared limit of at most 10,000 rows. Allow additional space for the backup, transaction and expanded data. Use ordinary text and integer columns. Unsupported shapes, triggers and existing destinations stop the operation.

1. Approve Sleigh Ride setup first. It stops at `awaiting_migration`. The usual delivery grant cannot run a migration. Keep the workspace idle and the original checkout unchanged.
2. Run `python3 -B -m runtime migrate "$home"`. This rehearses in a private in-memory SQLite copy or a rolled-back PostgreSQL temporary table. Inspect the target, column names, row count and recovery plan. The most recent code expires after 15 minutes. It binds the setup, table identity, column metadata and row fingerprints. Keep it private.
3. Only on separate approval of that exact preview, run `python3 -B -m runtime migrate "$home" --apply "$code"`. Santa checks the app, takes a bounded [PostgreSQL lock](https://www.postgresql.org/docs/current/sql-lock.html) or a SQLite write transaction and rejects drift. It verifies a private [SQLite backup](https://sqlite.org/backup.html) or PostgreSQL recovery table before copying. The transaction verifies the copy and original values before commit. Fresh reads check the committed data, recovery copy and application before polling can start. Inspect `elf-check "$home"` for actual status.
4. An uncertain result leaves a private pending journal. Stop other writers and inspect it. Check the right Elf Check field. The top-level `pending` counts wishes, `autopilot.pending` identifies an interrupted delivery and `migration` reports the database state. Use `python3 -B -m runtime migrate "$home" --reconcile` for authorized readback. This checks the database, can contact the app and updates the private journal. It never repeats the production update. A verified result still needs an explicit watcher start after reconciliation. Unchanged data needs a fresh preview and approval. If evidence conflicts, keep polling off and involve the database owner.

Traffic rollback leaves the added column in place. For recovery, inspect the private backup path or recovery schema in migration.json. PostgreSQL stores original rows in the recovery schema's `original` table, without constraints or indexes. Restore in isolation, compare subsequent writes and agree a recovery action before changing production. Manage retention separately. Never restore over newer data automatically. Destructive changes, arbitrary SQL, online backfills, provisioning, cache purges and irreversible operations need a separate release plan.
