# Workshop

Workshop takes a named assignment from [Elves](elves.md), starts one coding agent, checks its proposed edits and builds a branch for independent review. It can also open a draft pull request if the host explicitly enables that destination. It never approves its own work, merges or deploys.

## Try a complete handoff

From the repository root on a POSIX host with Python 3.9+ and Git 2.28+, try the offline demo.

```sh
python3 -m runtime.workshop_demo
```

A temporary checkout contains a pluralization bug. The demo enrolls the roles, grants narrowly scoped work, dispatches the wish and launches a deterministic stand-in as a separate process. A check rejects any change beyond the typo. Inspect the printed diff and the reviewer assignment. The checkout and board disappear on exit.

To use one actual coding session instead, run the following with a compatible, authenticated Codex CLI. This sends fictional input to the configured model and can incur usage charges.

```sh
python3 -m runtime.workshop_demo --codex "$(command -v codex)"
```

## Run a worker

1. Start with a trusted, complete checkout. Update the board’s local base branch yourself. Workshop uses its committed tree and ignores staged, dirty and untracked files. The checkout’s origin must match the board project on GitHub over HTTPS or standard SSH.
2. Follow [Elves setup](elves.md) to enroll a Workshop slot and run the dispatcher. Apply a matching [work grant](task-board.md#owner-policy). Without an eligible offer the agent stays idle.
3. Set `board` and `repo` to the private board and trusted checkout. Set `check` to the absolute path of a host-controlled executable implementing the check below. Replace the fictional project and worker with the enrolled values.

```sh
python3 -m runtime workshop "$board" "$board/member-north.key" "$repo" \
  --project demo/atlas --codex "$(command -v codex)" --check "$check"
```

The default is one pass. Add `--interval 10` to keep polling. Run one foreground process per named slot. Elves can offer independent work to different slots. No background service is installed. Use Ctrl+C to stop. After an interruption inspect the task and any branch before resetting.

Use `--model` to select a Codex model, or replace `--codex` with `--agent` and an absolute executable path for a trusted JSON adapter. Codex uses an ephemeral [non-interactive session](https://developers.openai.com/codex/noninteractive/) with read-only permissions, a response schema and shell, apps, hooks, plugins and web search disabled. Check support on your CLI build. A failed launch stops the task.

## What runs

- Workshop authenticates the worker and checks the project, ticket, prerequisites and file types. A merged dependency must actually be present in the base history. The claim rechecks current authority under the board lock.
- The agent receives only the task brief, answers, plan and committed text for the planned files. It proposes edits over standard output. Task data never supplies executable names or shell commands.
- The host check sees the exact proposed text, including unchanged planned files. Unexpected paths or new effects cause replanning at higher risk. A failed check blocks branch creation. A positive check is supplied evidence only.
- Workshop builds a commit through a temporary Git index and checks the actual diff paths and whitespace. It creates a fresh `workshop/job-…` branch only if the base is unchanged. The checkout, real index and target branch stay in place.
- On success the board records the base, branch, candidate commit, changed paths and optional PR number. Elves can offer the exact candidate to a reviewer. Review is still pending. Run [Check It Twice](check-it-twice.md) to test the candidate.

For Codex, an existing-file snapshot of at least 4 KiB uses up to 64 literal replacements. Each edit names a planned path, an exact old substring and the new text. The controller resolves every match against the original snapshot before applying any edits. Missing, ambiguous or overlapping matches stop the attempt. Checks and reviewers still see complete snapshots. Smaller requests, new files and custom adapters retain the full replacement format. The [Django experiment](../evals/framework/README.md) measured both protocols.

This version handles up to 32 regular UTF-8 files. The input snapshot and complete proposed snapshot each have a 256 KiB limit, including unchanged planned files. Oversized candidates stop before checks, branch creation or publication. Creation is allowed at planned paths. Deletion, binary edits, links, submodules, mode changes and selected sensitive paths including Git metadata, GitHub configuration and environment files are unsupported.

## Agent and check contracts

Each executable receives one JSON object on stdin in a temporary directory. Exit zero and print exactly one JSON object on stdout. A nonzero exit stops the task. The [demo adapters](../runtime/workshop_demo.py) are runnable examples.

The agent receives `instructions`, `title`, `answers`, `plan` and `before`. The latter maps paths to full text or null for a new file. Custom adapters return full replacements for changed files and any observed [effects](task-board.md#owner-policy).

```json
{"edits":[{"path":"docs/help.md","content":"# Help\n"}],"effects":[]}
```

The required check receives `base`, `plan`, `before` and `after`. Use a trusted project-specific check for the outcome and protected behavior. Reject unexpected changes, secrets and unsafe content. Run any executable tests in a disposable, isolated environment. Report observed effects independently. Report `unknown` when impact cannot be assessed. A passing response with no effects looks like this.

```json
{"effects":[]}
```

The host controls all executables, Git configuration, PATH and credentials. Use a dedicated Codex home with model access only. The worker filters the environment, but a temporary directory and role key do not isolate an executable running as the same OS user. Use a sandboxed adapter or separate worker account for untrusted workloads. Keep board files, production access, publishing credentials and private material outside the agent’s reach. Check that the selected files can be sent to the model.

## Optional draft PRs

By default Workshop writes only to the local repository and board. Adding `--draft-pr demo/atlas` gives the host explicit permission to push the new branch and create a draft for **each** eligible assignment in this invocation. The destination must equal `--project`, the board project and the configured origin. Only enable it for a trusted checkout and approved scope. A push or draft can trigger repository automation. Keep branch protections and isolate CI from production secrets.

This path requires authenticated GitHub CLI access on the controller. Workshop checks the repository and remote base, requires a new branch, reads back its head and checks the response from [GitHub’s pull request API](https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request). It uses generic PR text without the wish or agent report. No issue, comment, label or merge is authorized.

Before publishing a draft, Workshop records `publication` on the task. This private checkpoint contains the project, phase, branch, base and candidate. A lost reply leaves the assignment locked. Match those identifiers to the local branch, remote ref and PR before taking action. The runner also shows the checkpoint in `status.txt`. A successful handoff replaces the checkpoint with the confirmed source. A manual submission must match the checkpoint exactly.

## Stop and recovery

- `--timeout 300` bounds agent and check time together. `--attempts 3` caps total claims per wish for this worker configuration. Use the same limits across slots. Neither sets a monetary budget.
- `failed` releases the slot after a failed preflight, agent or check, empty change or exhausted attempt limit. Replan before retrying. `new` after escalation requires reassessing the impact.
- During execution Workshop polls for pause, revocation and stale state. It stops the child process group on lost authority or timeout. Already issued external requests cannot be recalled.
- `held` or `occupied` stops polling. The board keeps started work locked. Inspect the candidate, local and remote refs and any PR before acting. Reconcile a completed handoff using the current worker and version, or stop the worker and use the owner’s reset command. Never blindly repeat a push or PR request after a timeout.
