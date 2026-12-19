# Sleigh Ride and Elf Check

Start with an existing local GitHub checkout. Santa reads committed files, leaves your working tree alone and keeps its own Git copy, private role keys and wish list outside the project. Use a trusted POSIX host with Python 3.9+, Git and an authenticated Codex CLI or three trusted agent adapters.

## One-time setup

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

The code detects changes to the proposed configuration, revision and executable contents. It does not authenticate the approver. Only the trusted owner should run setup. Applying runs a disposable offline handoff with synthetic agents, makes a local Git copy without checking out files, enrolls the team and checks the private profile. It does not run project tests or confirm model access. Repeating the same setup inspects the existing home, preserves wishes and grants, and never starts another monitor or renews permission.

## Write a wish

Open the returned `WISHLIST.md`. Add one bullet per line and save atomically.

```markdown
- Replace "Hlep" with "Help"
```

The built-in probe supports a single exact replacement in one committed Markdown or plain text document. The original phrase must occur once. Santa asks for the literal edit when a wish is unclear. Workshop checks the replacement before creating a branch. The independent probe rereads the commit and compares all other characters. It checks document text only. Use project-specific probes for rendered behavior. Danish wording such as `Ret "Hlep" til "Help"` also works.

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

The optional background process polls every five seconds and stops after 100 role actions, an error, a pause or an explicit stop. It runs on this host until stopped or interrupted. No login service is installed. Restart explicitly after checking the cause. The step cap is separate from cost. An expired grant stops authorizing new work. Planning can still send approved committed text, wishes and answers to a model and incur charges while polling. Keep agents isolated from the board, credentials and production.

## Adapt to an application

- Use `--file` once per approved existing path, up to 32 files and 256 KiB combined. The default suggests README.md or a document from the preview. Use `--rules` to pass reviewed constraints to planning.
- Use `--check` and `--probe` together for multiple paths or application code. Provide absolute paths to a trusted [Workshop check](workshop.md#agent-and-check-contracts) and [independent probe](check-it-twice.md#test-adapter-contract). Run these against synthetic data in isolation. Never automatically execute programs from the project.
- Use `--codex` and optional `--model` or `--agents PLANNER AUTHOR REVIEWER` for external programs following the [agent contracts](wish-list.md#set-up-once). Set `--requester` to the authenticated requester's ID.
- Each optional `--allow-work KIND HOURS` permits local work only. Repeat for another kind. The included check supports isolated, reversible `copy`. With trusted project checks choose `layout`, `isolated_fix`, `feature`, `refactor` or `dependency` as appropriate. Each file gets a separate grant. Multi-file or higher-risk work can require an individual approval under the [owner policy](task-board.md#owner-policy). A verified change awaits merge and holds its files. Review the candidate before proceeding.
- To configure delivery supply `--environment`, `--driver` and `--live-probe` with trusted [release adapters](rudolph.md#adapter-contract). The managed background process has no publication or delivery flags. Use the separate [foreground runner](wish-list.md#run-and-monitor) with `$home/runner.json` and explicit permissions for those actions.
