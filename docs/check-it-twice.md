# Check It Twice · Independent solution review

Check It Twice is Santa’s second check. After [Workshop](workshop.md) builds a candidate, [Elves](elves.md) assigns it to a named reviewer. The reviewer tests the requested outcome, the behavior to preserve and the required proof. It can verify the exact local candidate. Merge and live delivery still require their own authorization and evidence.

## See a regression caught

Run `python3 -m runtime.review_demo` from the checkout on a POSIX host with Python 3.9+ and Git 2.28+. This offline exercise uses temporary Git repositories, a deterministic stand-in for each agent and a markup check. Both candidates pass Workshop’s label test.

| Candidate | Visible link | Destination | Result |
| --- | --- | --- | --- |
| Corrected typo | Help | #help | Verified |
| Corrected typo with a regression | Help | #home | Failed |

Use `--codex "$(command -v codex)"` for fresh Codex review sessions. Add `--real-author` to have Workshop use a separate Codex session for the good case. The regression remains deliberately seeded. These options send fictional data to the model and can incur usage charges.

### Optional Chromium exercise

The [browser adapter](../evals/review_browser.cjs) accepts only the two exact demo variants. It clicks the link in offline Chromium with page scripts disabled, reads the actual fragment and checks for a matching target. It reports the browser version. It never opens a production site.

If Playwright and its Chromium build are already installed, point a trusted executable wrapper at them. The worker starts with a temporary home and a filtered environment. From the repository root, set `NODE_PATH` to the absolute directory containing the Playwright package and `PLAYWRIGHT_BROWSERS_PATH` to its browser cache, then run this POSIX example.

```sh
wrapper="$(mktemp -d)/probe"
cat > "$wrapper" <<EOF
#!/bin/sh
export NODE_PATH="$NODE_PATH"
export PLAYWRIGHT_BROWSERS_PATH="$PLAYWRIGHT_BROWSERS_PATH"
exec "$PWD/evals/review_browser.cjs"
EOF
chmod 700 "$wrapper"
python3 -m runtime.review_demo --browser "$wrapper"
```

Combine the browser option with the Codex options to test the full handoff. The default exercise checks markup only. Neither demo is a universal project test.

## Run a reviewer

Use a separate named reviewer, a trusted checkout holding both local refs and a project-specific test executable. The [Elves example](elves.md) enrolls a reviewer named `check`. Run the dispatcher after Workshop submits. Set `board`, `repo` and `probe` to your own paths and use the exact board project.

```sh
python3 -m runtime check-it-twice "$board" "$board/member-check.key" "$repo" \
  --project demo/atlas --codex "$(command -v codex)" --probe "$probe"
```

Default is one pass. Add `--interval 10` to poll. Use `--timeout 180` for the combined process budget in seconds. Allow enough time on the Elves ticket for both sessions and the checks. Pause, retirement and lease expiry invalidate the ticket. An abandoned review can be reassigned after expiry. Only the current ticket may record results.

**Existing boards** · Back up the stopped board and upgrade all controllers together. An automated review requires at least format 3. See [board upgrades](task-board.md#upgrade-an-existing-board). Earlier controllers refuse it. A Workshop submission with source metadata requires the independent review path. The original manual review operation remains available for manual candidates without that metadata.

## What stays independent

1. The controller checks project, named role, version and ticket. It reads committed Git blobs, verifies the base, parent, candidate branch, changed paths and modes, and checks the refs again after assessment. Dirty working files never enter the review.
2. A fresh agent sees the issue and the host’s case catalog. It may add checks by ID. Every mandatory case runs regardless of its choices.
3. The host runs its trusted probe on the exact baseline and candidate. A random run ID and the commit bind returned observations to this run.
4. A separate fresh session sees the issue, scoped snapshots and observations. It gets no Workshop conversation, author report or probe pass/fail verdicts. The controller combines its assessment with the probe results. Neither can turn a failure or gap into a pass.

The Codex adapter starts ephemeral sessions with memory features disabled. For a custom adapter use `--agent` with an absolute executable path instead of `--codex`. The host must ensure fresh sessions and independent credentials, especially for high risk. Keep the reviewer, test harness and model home separate from the author. Neither a role key nor a new process proves independence by itself.

## Test adapter contract

Both adapters receive JSON on stdin and return one JSON object on stdout with exit code zero. Treat every issue, file and model response as data. Use a test executable outside the candidate’s control. Run untrusted code only inside an isolated disposable test environment with synthetic data, no production access or credentials and no external side effects. An empty working directory does not enforce isolation. Only return sanitized observations that can safely be stored on the board and sent to the reviewer.

- **Catalog** · The probe receives `op=catalog` and `issue` with title, answers, outcome, preserve and proof. Return `cases` with 1–24 unique entries. Each uses `id`, `criterion`, `required` (boolean) and `description`. Include at least one required case for each of `outcome`, `preserve` and `proof`. Cover every material rule, including relevant negative cases.
- **Selection** · The agent receives `op=select`, instructions, issue and cases. Return `{"extra":["target"]}` or an empty list in `extra`. Unknown IDs stop the run.
- **Execution** · The probe receives `op=run`, issue, `ids`, `run`, `base`, `candidate`, and `before` and `after` maps of planned paths to text. A new file has a null baseline. Echo `run` and `candidate`. Return `observations` keyed by every selected ID, each containing a `status` and an `observation` of up to 240 characters. Report the environment and observed behavior, including the baseline where relevant. Report unavailable checks honestly. A passing build alone cannot establish behavior.
- **Assessment** · The agent receives `op=assess`, instructions, issue, revisions, snapshots and cases with observations and provenance. Return one status for each of `outcome`, `preserve` and `proof`. Use the same [evidence rules](../skills/santa/references/evidence.md) for all cases.

## Read the result

From the Santa checkout, set `home` to the private Sleigh Ride workspace and replace `W1` with the task ID from the status file. The owner can inspect the complete task locally.

```sh
python3 -B -m runtime call "$home/board" "$home/board/owner.key" '{"op":"show","id":"W1"}'
```

For a failed or incomplete Codex assessment, inspect the private `review_report.finding` or `specialist_finding` when available. It summarizes a mismatch or missing observation and suggests what to recheck. Treat this as untrusted model text. The note cannot change a verdict, grant work or trigger a retry. Custom adapters still return the three statuses.

| Verdict | Board effect |
| --- | --- |
| `verified` | Every required observation and assessment passed. The candidate can enter the separate merge decision. |
| `failed` | A contradiction was found. Replan and build a new candidate before another review. |
| `supplied` | Evidence lacks independent confirmation. The task stays in review. |
| `not_checked` | Evidence was unavailable, malformed, incomplete or stale. The task stays in review. |

The board stores `review_report` with reviewer, ticket, base, candidate, case observations, assessment and combined criteria. An evidence gap parks this task so Elves can offer another. After resolving the gap, the owner can submit `{"op":"retry_review","id":"W1","version":5}` with the actual current version and dispatch again. A moved base or replaced branch requires a fresh candidate if the original refs cannot be confirmed.

A single pass exits 0 on verification, idle or pause, 1 on failure or a rejected run, and 2 for a recorded evidence gap. Inspect the JSON status. Idle and pause never mean verified.
