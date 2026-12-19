# Sleigh Ride and Elf Check

Start with an existing local GitHub checkout. Santa reads committed files, leaves your working tree alone and keeps its own Git copy, private role keys and wish list outside the project. Use a trusted POSIX host with Python 3.9+, Git and an authenticated Codex CLI or three trusted agent adapters.

## One-time setup

If you have only a wish, [explore the committed project](discovery.md) before choosing paths. Discovery produces a separate, single-wish proposal for review.

Keep a reviewed copy of the **full** Santa repository outside your target. The [install guide](../README.md#install-or-update) explains how to select a revision. Keep that checkout for as long as the workspace uses its programs. For skill-assisted setup, tell Santa where it is or set `SANTA_RUNTIME` to its absolute path. In Claude Code use `/santa sleigh-ride` and `/santa elf-check`. In Codex use `$santa sleigh-ride` and `$santa elf-check`. These are arguments to the Santa skill.

From the Santa checkout, set `project` to your existing checkout's absolute path. This example proposes a day of local work on simple copy edits. Omit both optional flags for a stopped workspace with no work grants.

```sh
python3 -B -m runtime sleigh-ride "$project" --allow-work copy 24 --watch
```

The preview makes no workspace, runs no project commands and contacts no service. It reports the local branch, revision, candidate documents, stack markers, repository rules, tests, sensitive categories and delivery configuration filenames. Read applicable project instructions before choosing paths. File names alone cannot prove capability or safety. Review the actual text before authorizing any model access.

Check the private destination, requester, allowed paths, programs, hours and polling choice. The default destination is under `~/.santa`, grouped by owner and repository. Use `--home` for another fresh private directory. The default branch comes from the local origin HEAD reference or the current branch. Select another local branch with `--branch`. Confirm that your local branch is current. Use a complete local clone. Partial clones are rejected because a file read can otherwise fetch missing objects.

If the preview is appropriate, set `code` to its approval string, then repeat the command.

```sh
python3 -B -m runtime sleigh-ride "$project" --allow-work copy 24 --watch --apply "$code"
```

The code detects changes to the proposed configuration, revision and executable contents. It does not authenticate the approver. Only the trusted owner should run setup. Applying runs a disposable offline handoff with synthetic agents, makes a local Git copy without checking out files, enrolls the team and checks the private profile. This basic setup leaves project tests and model access unchecked. Autopilot also runs the rehearsal below. Repeating the same setup inspects the existing home, preserves wishes and grants, and never starts another monitor or renews permission.

## Write a wish

Open the returned `WISHLIST.md`. Add one bullet per line and save atomically.

```markdown
- Replace "Hlep" with "Help"
```

For form controls and other native HTML interactions, see [browser proof and bounded repairs](journeys.md). It also explains optional read-only references, risk-specific review and how to find repeated failures.

The built-in probe supports a single exact replacement in one committed Markdown, plain text or supported HTML document. The original phrase must occur once. Santa asks for the literal edit when a wish is unclear. Workshop checks the replacement before creating a branch. The independent probe rereads the commit and compares all other characters. For HTML it also checks text boundaries, link targets, duplicate IDs and fragment destinations. Use application probes for rendered behavior, scripts and forms. Danish wording such as `Ret "Hlep" til "Help"` also works.

Santa derives a stable ID from the trimmed bullet text. Keep imported bullets unchanged. Reordering is safe. For repeated identical requests or a priority, use the [explicit ID form](wish-list.md#daily-use). Read `STATUS.md` for results and the exact reply prefix for questions. Paste the reply as a new standalone line, without a bullet. Keep both files private. A trusted single requester controls this list.

## Monitor and stop

Set `home` to the exact workspace path from setup. Elf Check reads the profile, Git state, board integrity, keys, grants, pending wishes and runner lock. It distinguishes local readiness, active monitoring and individual task blockers. External services remain unchecked.

```sh
python3 -B -m runtime elf-check "$home"
python3 -B -m runtime elf-check "$home" --stop
python3 -B -m runtime elf-check "$home" --repair
python3 -B -m runtime elf-check "$home" --start
```

Run only the command you intend. Stop requests take effect between actions. Wait until `running` is false before repairs. Repair regenerates missing status reports from the board. It never restores keys, alters wishes, renews grants or retries a write. Restore lost state from a trusted backup. If the branch or a program has changed, review the change before proceeding.

The optional background process polls every five seconds and stops after 100 role actions, an error, a pause or an explicit stop. It runs on this host until stopped or interrupted. Login registration requires a separate option below. Restart explicitly after checking the cause. The step cap is separate from cost. An expired grant stops authorizing new work. With a basic watcher, planning can still send approved committed text, wishes and answers to a model and incur charges while polling. Keep agents isolated from the board, credentials and production.

## Adapt to an application

For a deterministic Python, Node or PHP app, [generate the five programs](application-hosting.md) with `--app-image`. The manual options below cover other applications.

- Use `--file` once per approved existing path, up to 32 files and 256 KiB combined. The default suggests README.md or a document from the preview. Use `--rules` to pass reviewed constraints to planning.
- Use `--check` and `--probe` together for multiple paths or application code. Provide absolute paths to a trusted [Workshop check](workshop.md#agent-and-check-contracts) and [independent probe](check-it-twice.md#test-adapter-contract). Run these against synthetic data in isolation. Never automatically execute programs from the project.
- Use `--codex` and optional `--model` or `--agents PLANNER AUTHOR REVIEWER` for external programs following the [agent contracts](wish-list.md#set-up-once). Set `--requester` to the authenticated requester's ID.
- Each optional `--allow-work KIND HOURS` permits local work only. Repeat for another kind. The included check supports isolated, reversible `copy`. With trusted project checks choose `layout`, `isolated_fix`, `feature`, `refactor` or `dependency` as appropriate. By default each file gets a separate grant. For an exact combination use the file set option below. Other multi-file or higher-risk work can require an individual approval under the [owner policy](task-board.md#owner-policy). A verified change awaits merge and holds its files. Review the candidate before proceeding.
- To configure delivery supply `--environment`, `--driver` and `--live-probe` with trusted [release adapters](rudolph.md#adapter-contract). The basic watcher leaves both publication and delivery off. Use the separate [foreground runner](wish-list.md#run-and-monitor) with `$home/runner.json` and explicit permissions for those actions.

## Code and its tests together

When one change needs both an implementation and a regression test, preview the exact combination. Choose existing committed paths and trusted check and probe programs outside the checkout. Run candidate code only in an isolated test environment. Keep real credentials, network access and deployment tools out of the test process.

```sh
python3 -B -m runtime sleigh-ride "$project" --home "$new_home" \
  --file src/format.py --file tests/test_format.py --work-set \
  --allow-work feature 2 --check "$check" --probe "$probe" --watch
```

Check the preview's `work_set`, kind and duration before approving. After approval, repeat the same command with `--apply CODE`. This authorizes local work for that exact set of 2–32 files together. Both the plan and the candidate must cover every listed path. A subset, extra path, different kind or high risk needs a separate decision. Separate per-file grants stay separate. File sets exclude Autopilot, draft PR publication and delivery. A verified change remains in the private checkout. See the [Django pilot](../evals/framework/README.md) for a measured example.

Use this flag only for a new workspace. On an existing board, the owner can [grant a file set](task-board.md#owner-policy) within the configured editable files.

## Autopilot

Choose **one** destination. Preview first. Review the project rules, paths, branch, programs, action grants, destination and cost. Repeat the same command with `--apply "$code"` only after approval. Preview reads local data only. Applying starts polling after a successful rehearsal. No separate `--watch` is needed.

| Destination | Preview options | What can change |
| --- | --- | --- |
| Private staging | `--autopilot 24` | Private Git branch and local stage file only |
| Dedicated static page | `--autopilot 24 --environment preview --site "$file" "$url"` | Private Git branch and exactly one existing hosted file |
| Generated application | `--autopilot 24 --app-image "$image"` | Private staging by default. Add an explicit environment and `--app-host` for an existing release directory |
| Managed provider | Add `--environment preview --infrastructure "$target"` to the generated application | [Staging and live traffic](infrastructure.md) on approved resources. A configured migration pauses startup until separately approved |
| Custom application | `--autopilot 24 --environment preview` with a matching owner kit | The targets enforced by the approved host programs |

For example, try a day of local staging on an existing checkout.

```sh
python3 -B -m runtime sleigh-ride "$project" --autopilot 24
python3 -B -m runtime sleigh-ride "$project" --autopilot 24 --apply "$code"
```

Append `- Replace "Hlep" with "Help"` to WISHLIST.md. For the built-in path choose a unique literal. Sleigh Ride prefers index.html for Autopilot. Use `--file` for a different document. The reviewer rechecks the committed text. Staging appears as **Staged and checked locally** in STATUS.md and `staged` in Elf Check. Internally the board uses `live` for the selected environment, including sandbox. The static driver never writes to the original checkout or GitHub. Its private branch contains the resulting commits. Keep that workspace backed up. Choose a kit if the project requires a remote merge, PR or CI.

### Dress Rehearsal

For documents and static pages, setup derives a trial edit from the committed document. It checks that edit, builds and advances a disposable Git branch, switches a temporary file, verifies the changed fingerprint and restores the original bytes. For a hosted page it also checks the real baseline by reading the URL. No trial edit reaches the website. The private rehearsal.json records the evidence. A failed trial stops setup. The first actual wish exercises the configured agents.

### Static hosting

Use an existing, dedicated, owner-controlled POSIX HTML file served unchanged as UTF-8. Provide its absolute canonical path and exact HTTPS URL. Loopback HTTP is allowed for exercises. The local file and the response must match the committed document byte for byte. Choose a simple page with no active content. The host must allow atomic replacement, preserve file access through ordinary mode and group, and have **no caching or transformations**. Use one writer. Every writer would have to honor the same directory lock. Do not select a shared publisher, symlink, hard link, file with special metadata, dynamically built page or deployment tied to Git pushes.

Rudolph compares the active release, checks the reviewed tree and writes the new file atomically with a trailing revision comment. The initial identity is bound by the approved content digest. Subsequent readbacks require both revision and exact body. A confirmed mismatch on that release triggers restoration and a fresh comparison with the saved baseline. The private Git merge remains. An unknown revision, timeout or lost receipt stops the runner for [reconciliation](rudolph.md#recovery-after-an-interruption). A host sending a stale page cannot establish success. Use `python3 -B -m runtime elf-check "$home" --live` for an explicit HTTP check. Plain Elf Check stays local.

### Application host kit

A kit is a directory of five reviewed executables outside the target. Sleigh Ride finds a matching kit under `~/.santa/kits/OWNER/REPO` with a private kit.json such as

```json
{"project":"demo/atlas","branch":"main","environment":"preview","files":["src/labels.py"]}
```

Choose the environment explicitly. Alternatively supply `--kit "$directory"` with approved `--file` paths. Add `--release-kind isolated_fix` for a low-risk fix instead of copy. Keep programs isolated with fixed destinations and host-managed access. Never execute discovered project scripts on the controller. Have the project operator review existing suites, test data, standing permissions and recovery capabilities. The kit supplies

- [check](workshop.md#agent-and-check-contracts) for Workshop and a separate [probe](check-it-twice.md#test-adapter-contract) for the reviewer. Run the relevant existing tests in isolation and add a direct proof and regression case where missing.
- [driver and live-probe](rudolph.md#adapter-contract) enforcing host policy, revision preconditions, cache behavior, rollback and independent proof. The driver must advance the private checkout branch to the confirmed reviewed revision. Use a trusted host that supports this flow. The managed runner does not publish a PR.
- **rehearse** receives JSON with op `rehearse`, project, branch, environment, revision, nonce, files, private repo path, program hashes and tests (up to ten discovered test paths as hints). In a disposable environment, run the applicable suite, trial deployment, readback and restoration. Return only project, branch, environment, revision, nonce, the same tests array, `isolated: true` and a results object containing `checks`, `deploy`, `observe`, `rollback` and `restored`, each `pass` on success. Acknowledge only what was exercised. Elf Check identifies this as a host report. A kit is trusted code. Santa cannot enforce its isolation through the reply.

### Authority and restarts

Autopilot grants work, merge, deploy and rollback for low-risk copy by default. Choose other supported low-risk kinds explicitly with a kit. Repeat `--release-kind` for each one. Keep separate work-only kinds under `--allow-work`. [Owner rules](task-board.md#owner-policy) still apply to every task, file, version and action. Medium and high risk require individual release decisions. No issue or comment permission is granted.

The budget is 100 role actions shared across starts. A typical complete wish uses five. Expiry, revocation of the last delivery grant, missing evidence for setup, target drift, an uncertain delivery or rollback can stop the run. Inspect Elf Check and STATUS.md before restarting. A stop request persists for Autopilot. An explicit `--start` resumes eligible work within the existing budget. Neither restart nor repeated setup renews a grant.

For automatic return at the next login include `--resume-on-login` in the approved preview. This creates a user LaunchAgent on macOS or a user systemd service and default target link on Linux. It requires the same trusted runtime, interpreter, paths, credentials and user environment at login. There is no system service or restart loop. The registered command runs `elf-check "$home" --resume` in the foreground. It respects a manual stop and the single-runner lock. To retire it, stop polling and remove only the user registration printed in the preview and the corresponding systemd link, if present. Keep the workspace for recovery.
