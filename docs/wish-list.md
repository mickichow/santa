# One command for the wish list

Write one line per wish. Santa plans from approved files, Elves assigns the work, Workshop builds a branch and Check It Twice checks it independently. With explicit delivery permission, Rudolph can merge, deploy, check the result and restore a failed release.

## Try it locally

Run from the checkout with Python 3.9+ and Git on a POSIX host.

```sh
python3 -m runtime.flow_demo
python3 -m runtime.flow_demo --fault
```

Both runs begin with an empty board and a text file. They use deterministic stand-ins, real Git, a temporary HTTP site on the same machine and a disposable cache. The first run reaches `live`. The second breaks a link during deployment, then checks that the original site was restored. Neither contacts GitHub.

For real planning, coding and review, add `--codex "$(command -v codex)"` and optionally `--model`. These sessions send fictional data to the model and can incur charges. Add `--browser "$wrapper"` to use the [Chromium exercise](check-it-twice.md#optional-chromium-exercise). The delivery site remains local.

## Daily use

Give each wish a stable ID. A priority from 1 to 5 is optional. Lower numbers come first. The default is 3.

```text
W1 | Change Hlep to Help on the link. Keep the #help destination.
W2 | 1 | Improve the page
```

If Santa needs a decision, the board’s private `status.txt` shows the question and its reply prefix. Append a line using the displayed ID and question number. Reprioritizing an open question keeps its number. A new question gets a different number.

```text
W2/2 | Change the heading to Getting started and keep the current links.
```

The runner rereads the file between steps. Replaying a line has no effect. Keep imported lines unchanged. Deleting a line does not cancel work. Use a new ID for a different wish. A changed entry, duplicate ID or stale answer stops intake. Save the list atomically so a watcher cannot read a half-written line.

Blank lines and lines beginning with `#` are ignored. Use up to 500 characters per request or answer and 1 MiB per file. Use the priority form if the request contains a literal pipe. Keep private evidence and credentials out of wishes.

## Set up once

For an existing checkout, [Sleigh Ride](sleigh-ride.md) automates these steps. It adds Markdown bullets and an optional bounded background process. The manual profile below keeps the original text format.

Use one dedicated board, checkout and trusted requester. The operator owns the controller and its profile. Only the authenticated requester should be able to edit the list. The file cannot prove identity. Do not connect a public or shared inbox directly to standing approvals.

1. Choose a new private directory for `board` and create an empty text file for wishes outside both the checkout and the board. Initialize the team.

```sh
python3 -m runtime init "$board" demo/atlas --branch main --environment sandbox --team
```

This enrolls `router`, `intake`, `north` and `check`. The runner serves these four slots serially. It reads role keys and never uses the owner key to run wishes. No work or delivery grants exist by default.

2. Create a private JSON profile outside the target checkout. Replace the placeholders with absolute paths and set the target and requester explicitly.

```json
{
  "project": "demo/atlas",
  "branch": "main",
  "environment": "sandbox",
  "requester": "editor",
  "board": "<private board directory>",
  "repo": "<dedicated Git checkout>",
  "wishlist": "<private wish list file>",
  "files": ["index.html"],
  "areas": {"index.html": "help"},
  "rules": "Keep existing link destinations. Compare markup and test navigation.",
  "codex": "<Codex executable>",
  "check": "<Workshop check>",
  "probe": "<independent review probe>"
}
```

The profile authorizes sending committed text for all listed files to the planner. Limit the list to the smallest useful set of up to 32 files within [Workshop’s size and path limits](workshop.md#what-runs). Only those paths may be planned for editing. Optional `areas` maps paths to shared reservation names. Supply project constraints in `rules`. Executables must be trusted, outside the target checkout and isolated from untrusted input.

Use the [Workshop check](workshop.md#agent-and-check-contracts) and [independent review probe](check-it-twice.md#test-adapter-contract) appropriate for your project. The demo adapters understand only their own fixture. Provide an authenticated Codex installation or replace `codex` with three executable paths named `planner`, `author` and `reviewer`. The latter two follow the linked contracts. The planner receives the wish, answers, allowed snapshots, known IDs, effects and project rules. It returns a single `decision` matching the [planning schema](../runtime/planner.py). A custom planner may ask one question with `{"decision":{"op":"ask","question":"Which page?"}}`.

3. Review the [owner policy](task-board.md#owner-policy). Grant only the actions, paths, requester, risk class and time window intended for this project. A wish or answer cannot provide authorization. Use a separate trusted controller account or sandbox for agents and project code. File permissions alone do not isolate a program running as the same user.

## Run and monitor

Set `profile` to the private JSON file. The default preview lists pending IDs and board statuses without importing, launching agents or contacting external services.

```sh
python3 -m runtime run "$profile"
python3 -m runtime run "$profile" --execute
python3 -m runtime run "$profile" --execute --interval 15 --steps 40
```

Execution imports the list and processes available work through review. It can use model services and writes local branches. A question, missing permission or missing proof can park one item while others continue. The controller prioritizes pending deliveries, reviews and implementation before starting another plan.

| Option | Additional authority or limit |
| --- | --- |
| `--draft-pr demo/atlas` | Allow [Workshop](workshop.md#optional-draft-prs) to publish draft PRs for this exact repository. |
| `--deliver sandbox` | Enable [Rudolph](rudolph.md) for the exact environment. Add `driver` and `live_probe` executable paths to the profile first. |
| `--interval 15` | Poll in the foreground every 15 seconds when idle. Stop with Ctrl+C. |
| `--steps 40` | Cap role actions across the whole invocation, including polling. Default 20. Idle polls and imports cost no steps. One review can use several calls. This is not a monetary limit. |

Publishing and delivery each require `--execute`. Both are off by default. A draft can wait for repository protections and human decisions. Neither flag approves a PR, posts an issue or grants owner permissions.

For repeated deliveries, the host must keep its dedicated checkout synchronized with the confirmed target. The runner stops with `sync_required` before planning or building on an outdated base. After a rollback the checkout must still include the merged Git revision, even though the serving environment has reverted. The runner never resets a developer checkout. A separate delivery adapter must enforce repository policy and authorization at the actual write.

Read the last JSON event and `status.txt`. Idle means no runnable work. Check individual tasks for outstanding questions, approval blockers and failures. Exit 2 means the step limit was reached. Exit 1 signals a stop or error. Resolve the cause before restarting, especially after an interrupted write. Follow [Rudolph’s recovery procedure](rudolph.md#recovery-after-an-interruption) for a held release. Only one executing runner may use the board at a time. Do not run individual role workers alongside it. No daemon is installed.
