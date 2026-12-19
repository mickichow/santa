# Santa task board

The board answers a local question. Given the current task, project rules and owner grants, which action may a trusted host take next? It stores the answer’s inputs, task history and reported evidence across restarts. It never runs project code, invokes a model, posts to GitHub or deploys.

Run `python3 -m runtime.demo` from the checkout for a temporary simulation using only the Python 3.9+ standard library. The [demo source](../runtime/demo.py) shows a full handoff using the library. All its evidence is fictional.

For automatic priority ordering, reservations and worker inboxes, see [Elves](elves.md). The commands below use the original manual roles on a new board.

To operate all roles from one private text file, use the [wish list runner](wish-list.md). Initialize a fresh dedicated team with `init --team` as shown in that guide.

## Upgrade an existing board

Back up the stopped board and upgrade all controllers together. Formats 1–4 remain readable. A new or reprioritized question, a Workshop publication checkpoint, a parked delivery candidate or a new delivery reservation can advance storage to format 5. Older controllers refuse that format. Reads recover missing original priorities, answer versions and outstanding rollbacks from ordered board history. Writing a board with a rollback history also advances it to format 5. A later write persists the recovered fields. If the history is incomplete, inspect the backup before proceeding.

## Start a board

Use one private local directory per repository and target. Keep the directory outside source control. The example uses a POSIX shell and a new temporary directory. For persistence, choose a protected location that survives restarts.

```sh
board="$(mktemp -d)/board"
python3 -m runtime init "$board" demo/atlas --branch main --environment production
python3 -m runtime call "$board" "$board/wish.key" \
  '{"op":"add","id":"W1","title":"Correct the Help heading","requester":"editor"}'
python3 -m runtime call "$board" "$board/santa.key" \
  '{"op":"plan","id":"W1","version":1,"kind":"copy","files":["docs/help.md"],"effects":[],"isolated":true,"reversible":true,"outcome":"Change Hlep to Help","preserve":"Keep the existing link","proof":"Read the corrected heading and follow the link","depends_on":[]}'
```

The plan is ready but the decision contains `approval:work`. There are **no initial grants**. For this demonstration, authorize work on local documentation copy for one hour. This leaves merge and deployment outside the grant.

```sh
until_utc=$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc)+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))')
python3 -m runtime call "$board" "$board/owner.key" <<JSON
{"op":"grant","id":"docs-hour","project":"demo/atlas","requester":"editor","kind":"copy","scope":"docs","actions":["work"],"until":"$until_utc"}
JSON
python3 -m runtime call "$board" "$board/workshop.key" \
  '{"op":"claim","id":"W1","version":2}'
python3 -m runtime call "$board" "$board/owner.key" '{"op":"list"}'
```

The last command shows W1 at version 3 in `working`. Each command opens a new connection. An error exits with status 1 and a JSON error on stderr. Use stdin for payloads that should stay out of shell history. Keep secrets, private evidence and personal data off the board.

## What state means

```text
new → ready → working → review → verified → merged → live
  ↘ needs_answer → new     ↘       ↘ failed → ready after a new plan
                            new after a scope change
```

- **Ready** means a plan exists. A task may still have blockers. Only an unblocked decision for the next gated action has `allowed: true`. A null action means that no work, merge or deploy gate is currently open.
- **Working** reserves the declared files. Conflicts are case-insensitive exact path matches or shared identifiers in the optional plan field `areas`, across working, review and verified tasks. A reservation lasts until merge, failure or reset. The board cannot infer aliases, symlinks or undeclared logical conflicts.
- **Review** identifies one candidate commit. The reviewer must check the issue’s acceptance criteria and protected behavior independently. Missing or supplied-only evidence leaves it in review. A failed review requires a new plan. A new candidate must go through review again.
- **Verified**, **merged** and **live** are separate observations. Verification alone does not unlock a dependent task. Every prerequisite must be merged or live. Missing IDs, repeated dependencies and cycles are rejected. Add prerequisites before referring to them.
- Use `show` or `list` after a restart. Writes that change an existing task require its current integer version. A stale write fails. A single SQLite transaction rechecks gates, updates the task and records the event. Never act on an old read alone.

## Owner policy

| Risk | Examples | Standing authority available |
| --- | --- | --- |
| Low | Isolated, reversible `copy`, `layout` or `isolated_fix` | Explicitly listed `work`, `merge`, `deploy`, `rollback` |
| Medium | `feature`, `refactor`, `dependency` | `work` only. Merge, deployment and rollback require separate owner decisions. |
| Medium | A shared change otherwise classified as a low-risk kind | Single-task approval only |
| High | Sensitive effects, unknown risk or irreversible change | Single-task approval for each action |

Effects are `access`, `personal_data`, `payments`, `schema`, `outbound`, `security`, `automation`, `irreversible` or `unknown`. Use `unknown` when unsure. The planner must supply explicit effects, reversibility and isolation. The [rules](../runtime/rules.py) also flag selected words in paths, titles and outcomes. Those hints can only raise risk. They cannot establish that a change is safe.

A grant must match the board’s project, verified requester, kind, action, expiry and **every** planned file. A string scope is a literal relative path or directory prefix with a segment boundary. A list such as `["src/format.py","tests/test_format.py"]` is an exact, order-independent [file set](sleigh-ride.md#code-and-its-tests-together) with `actions` restricted to `["work"]`. Listing a directory in a set never grants its children. No wildcards or traversal. Grant IDs cannot be reused. A one-time approval binds a single action to one task version. A successful transition advances the version, making that approval unusable on the next step. A grant is never permission to publish an issue or comment.

On an existing board the owner can grant a set within the runner's editable files. This does not revoke earlier grants. Review those separately with `{"op":"grants"}`. Use the board's project and requester, a unique grant ID and a future UTC expiry.

```json
{"op":"grant","id":"format-pair","project":"demo/atlas","requester":"editor","kind":"feature","scope":["src/format.py","tests/test_format.py"],"actions":["work"],"until":"$until_utc"}
```

Example owner commands, each submitted separately with `runtime call`. Substitute the actual project, ID, version and a future UTC expiry.

```json
{"op":"approve","approval":"one-merge","project":"demo/atlas","id":"W1","version":5,"action":"merge","until":"2030-01-01T10:00:00Z"}
```

```json
{"op":"revoke","id":"docs-hour"}
```

Use `{"op":"pause"}` to stop task progress and `{"op":"resume"}` to release the hold. Administrative controls and reads remain available. Revocation or expiry blocks new claims and submission under the lost authority. An owner can `reset` an interrupted task for replanning after stopping the worker. Pausing the board cannot kill an external process or undo a completed action.

## Host contract

Use `python3 -m runtime call BOARD KEY_FILE` with a JSON request on stdin. Alternatively call [the board library](../runtime/board.py) directly. Each request includes `op`. State changes below require `id` and `version` except creation, standing grants and board administration.

| Role key | Command | Additional fields |
| --- | --- | --- |
| Original role keys | `list`, `show` | None for list. Only `id` for show. |
| Wish or owner | `add` | Stable `id`, `title`, verified `requester`, optional `priority` from 1 to 5, default 3. Lower numbers are more urgent. |
| Santa or owner | `ask`, `plan` | `question` to park an item, or the complete plan shown above. Other tasks may continue. |
| Wish or owner | `answer` | `answer` from the authorized requester. Returns to new for a fresh plan. |
| Workshop | `checkpoint` | Store the assigned candidate, base and branch before a draft PR write. Read the resulting task version before submission. |
| Workshop | `claim`, `submit` | Claim requires no extra fields. Submit requires full `candidate` commit ID, observed `files` and `effects`. Optional `source` records branch, base commit and optional PR number. |
| Workshop | `stop` | Give a `reason` to mark assigned work failed. Before claiming, only the named recipient with its current ticket can stop an offer. |
| Named reviewer | `begin_review`, `finish_review` | [Check It Twice](check-it-twice.md) binds both calls to the ticket and candidate. The final report includes cases and an independent assessment. |
| Owner | `retry_review` | Release a parked evidence gap for a fresh review after resolving the cause. |
| Reviewer | `review` | Manual candidates without source metadata only. Exact `candidate`, `result` of verified or failed, and sanitized `evidence`. |
| Owner or Rudolph | `deliveries` | Read the pending reservation and eligible review records. |
| Rudolph | `reserve_delivery`, `observe_release`, `begin_rollback`, `finish_delivery` | [Rudolph](rudolph.md) reserves the exact task version and records confirmed delivery or recovery. |
| Owner | `reconcile_chain` | [Resolve legacy overlapping merges](rudolph.md#repair-a-stranded-board-from-an-older-controller) against an independently confirmed target and baseline. |
| Owner | `reconcile` | Resolve uncertain writes only after checking external state. |
| Rudolph | `record_merge` | Manual candidates only. Verified `candidate`, target `branch`, full `merged_commit` and `evidence`. |
| Rudolph | `record_live` | Manual candidates only. Exact `merged_commit`, target `environment` and `evidence` from a live observation. |
| Owner, Santa, Workshop, reviewer or Rudolph | `escalate` | Nonempty `effects` and `reason`. Immediately stop and report new hazards. |
| Owner | `reset` | `reason`. Clears the previous plan and dependencies before replanning. Discovered risks remain in force. |
| Owner | `grant`, `approve`, `revoke` | See examples above. For [manual corrections](rudolph.md#deliver-a-correction-after-rollback) include the confirmed Git parent as `base` on each delivery approval. |
| Owner | `pause`, `resume`, `grants`, `history` | No extra fields. History contains successful commands, actor roles and decisions used. |

A new file or impact at submission sends the task back to `new` and raises its risk. This hold is a successful state change. Inspect the returned status. High-risk findings persist through replanning. Escalation after a merge preserves the merge and holds deployment.

## Trust boundary

This is a local foundation for a **trusted controller**. Keep the database and all generated role keys inaccessible to untrusted agents and repository code. A host should authenticate callers, select the appropriate key itself and expose only scoped operations. Anyone who controls the board directory or controller can bypass this local boundary. A role key alone cannot prove that two different people or sessions performed the work.

The host must verify requester identity, derive actual paths and effects from trusted observations, inspect review evidence and independently verify external state. Never derive authority from wish text. The board records attestations and checks their shape and bindings. It cannot authenticate a Git commit or contact a deployment target. Grant decisions do not issue external capabilities. The [Rudolph runner](rudolph.md) requires independent review and separate rollback authority before automatic deployment. A restored task records `rolled_back` and blocks new dependent work.

Elves can schedule local work. The optional [Workshop runner](workshop.md) consumes named assignments and starts coding agents. The board itself remains local. Use a single local filesystem and one board per target. To run the offline tests use `python3 -m unittest discover -s evals -p test_foundation.py`.
