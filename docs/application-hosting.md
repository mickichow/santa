# Let Sleigh Ride build the hosting integration

Choose this path for a small, deterministic HTTP application that can start offline. Santa generates **check**, **probe**, **driver**, **live-probe** and **rehearse** inside a private workspace. The generated kit supports local staging and an existing POSIX host that switches complete releases through a link. The Git merge stays in the private copy.

## Start with a preview

Ask Santa to preview the existing project with a trusted, locally installed Docker runtime image. Use the full image ID, including the sha256 prefix. An image is a separate operator prerequisite. Santa never pulls an image, builds a project Dockerfile, installs packages or reads commands from project metadata.

For example, consider an application with app.py, label.txt and test_label.py. Its home route returns the label and its health route returns a fixed response. The application and test are discovered. Only the label is editable.

```sh
python3 -B -m runtime sleigh-ride "$project" --autopilot 24 \
  --app-image "$image" --file label.txt
```

Check the proposed entry, file lists, tests, routes, programs, environment, grant scope and duration before approving. The preview runs no project code and contacts no service. Repeat the same arguments with `--apply "$code"` after approval. Setup rehearses in disposable directories and starts polling only on success. Append `- Replace "Hlep" with "Help"` to WISHLIST.md.

For an isolated logic fix, use `--release-kind isolated_fix` and select the source with `--file`. This authorizes eligible fixes under the [owner policy](task-board.md#owner-policy). Choose a primary GET that can actually demonstrate the requested outcome. For example, use `--app-routes /cart/two-pairs /cart/empty` to check a total and preserve the empty cart. Broader changes can still need individual approvals.

## What Santa selects

| Runtime | Recognized entry | Automatic test selection |
| --- | --- | --- |
| Python | app.py or server.py | unittest with test_*.py |
| Node | server.js, server.mjs or index.js | node --test with *.test.js, *.test.cjs or *.test.mjs |
| PHP | index.php or public/index.php | Individual tests/*.php scripts with exit status |

Python and Node tests can sit at the root or directly under tests. Use `--app-entry` to disambiguate several entries. The entry is editable by default. Repeat `--file` for editable paths and `--app-include` for additional read-only source or data dependencies. Only the entry, editable and included files ship. Tests stay in the test environment. The full set must fit 32 regular UTF-8 files and 256 KiB. Check the preview for missing dependencies and unrecognized suites. With no recognized tests the generated HTTP checks still run.

Provide a trusted Linux Docker engine on its default local socket and a reviewed, self-contained image with Python 3.9+ for the measurement program, the selected language runtime and all dependencies on PATH. Use a dedicated test host with synthetic data, no credentials, no image volumes and no access to production. The Docker client receives a filtered environment. Containers use a non-root user, a read-only root, a small temporary filesystem, no host mounts and no external network. The app must start on port 8080 within six seconds. Python and Node receive PORT, HOST and SANTA_REVISION. PHP uses the selected script as its router for the test.

The two paths default to / and /health. Both must return stable, nonempty UTF-8 bodies with HTTP 200 on repeated requests. Use short responses. The primary before/after pair must fit a 190-character JSON observation for independent review. This observation is shared with the reviewer and recorded on the private board. Never select routes that expose secrets, personal data or trigger side effects.

## What the rehearsal proves

Setup runs the selected tests and both routes, builds a trial revision with a final newline change in the first editable file, switches a temporary release link and verifies restoration of the previous revision and responses. The private rehearsal.json records the two revisions and fingerprints. The trial stays local. A hosted target also needs a matching read-only HTTP baseline.

On each wish, Workshop and Check It Twice exercise fresh instances. The primary response must change and the control must stay unchanged. A copy correction must exactly match the requested replacement in the file and response. The independent reviewer assesses the actual observations against the issue. Santa pins their digest to the candidate. A different result on the next run blocks release.

## Connect an existing application host

Add `--environment preview --app-host "$root" "$origin"` to the preview and approved setup for an existing dedicated host. Use the actual environment name. The origin must be HTTPS without a path, query, credentials or trailing slash. Loopback HTTP is allowed for exercises.

- The absolute release root lives outside both checkouts. Its current link points to a sibling directory named by the full Git commit. The link text is just that commit ID. The initial directory must match the selected deployment files byte for byte. Use an owner-controlled directory with one writer and no nested links or shared writable files.
- The existing server must serve the current release immediately after a link switch. A trusted host layer must attach X-Revision with the exact serving commit to both routes. Use uncached responses without compression or transforms. Keep the application process isolated from the controller, Git repository, release writer and secrets. Grant delivery only to a target where the approved code can safely execute.
- Santa writes a new directory, verifies its files and atomically replaces the current link. It retains prior directories. On a confirmed response regression with matching identity, it switches back and checks the restored revision and behavior. An unknown revision, timeout or lost receipt holds the board for [reconciliation](rudolph.md#recovery-after-an-interruption). The private merge remains.

Use `python3 -B -m runtime elf-check "$home"` for local checks. Add `--live` to run a fresh isolated reference check and compare the configured host over HTTP. Staging alone never accesses a hosted application.

For managed Lambda and Kubernetes staging, database checks, isolated trials or one bounded production column copy, see [Provider and database integrations](infrastructure.md). Other provider APIs, remote merges, builds, process restarts, cache purges and other live migrations need a [reviewed host kit](sleigh-ride.md#application-host-kit) or a separate operator process. Keep delivery disabled until the host can enforce the required permissions and recovery.
