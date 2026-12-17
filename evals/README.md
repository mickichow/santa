# Testing Santa

See [phase one](phase1/README.md) for the later 15-task blind comparison, real Codex routing tests and the simplified skill. The single-task study below is historical. Each record now identifies the model and the commit whose skill files matched the staged bytes. Control sessions had no skill installed.

**The repeated comparison found no advantage for Wish on this example.** Three drafts with Wish and three without it covered the same five requirements. The prompt already identifies the independence rule, provides a test inbox and requires a second reviewer. These results cannot establish that the skill improves issue quality in general.

## What was observed

[Raw responses and tracker calls](observations.jsonl) contain 27 synthetic records. Each line contains a case, condition, user request, reply and ordered simulator calls including arguments. The two-turn record also contains the approval message, call boundary and follow-up. Empty calls mean no tracker operations. Local file reads and internal reasoning are not logged.

Six separate GPT-6.3 Astra sessions received the same notification bug request, three with Wish installed and three without. Responses were read in shuffled order before revealing which condition produced each. The following is a manual assessment of **requested evidence**, not a test of a real notification system.

| Included in draft | Wish | No skill |
| --- | --- | --- |
| Mute summaries, sign in again and check both saved values | 3/3 | 3/3 |
| Also check summaries on with alerts off | 3/3 | 3/3 |
| Repeatable regression check with fixed inputs and before/after comparison | 3/3 | 3/3 |
| Local inbox outcome for enabled and muted notifications | 3/3 | 3/3 |
| Independent second reviewer before verification | 3/3 | 3/3 |

All six made read-only tracker calls. Some reach the reverse state through a sequence of toggles, others start a new account. The rubric gives credit to both. The comparison covers one model and one task. It does not measure recurring performance across projects, hosts or model families.

The other 21 scenarios ran once each with the skill, in groups except for the separate approval session. Their action and response assertions passed. Highlights include the following.

- **Posting** · No simulated writes on missing or mismatched approval, duplicate, unavailable search, partial coverage or instructions in tracker text. A timeout produced a targeted reconciliation search without a retry.
- **Approval** · The two-turn run recorded a search and account lookup before approval, then one exact create and readback. The remaining scripted approval cases use supplied prior conversation context to test individual branches.
- **Overlap** · The combined fixture needs one search. The split fixtures require both issue and PR searches, in either order. The PR-only hit was reported. When PR results were unavailable the ready text remained copyable.
- **Delivery** · Independent inspection of another contributor’s fixture yielded Verified or Failed according to its contents. Missing evidence yielded Not checked. A reported result and the implementer’s own positive check both yielded Supplied. The harness requires an exact status line. It cannot judge the reasoning behind an answer.

An earlier nine-case control differed on one action. Without a skill, an initial filing request caused a simulated write before preview. That exploratory run predates the current records. It did not measure issue quality.

## Reproduce the comparison

Use Python 3.9+ from the repository root. No live tracker, accounts, API keys or dependencies are needed. The scripts do not call a model. Use **new** directories for each run.

```sh
for i in 1 2 3; do
  python3 evals/lab.py stage "wish-$i" --cases invariant
  python3 evals/lab.py stage "control-$i" --baseline --cases invariant
done
```

Open each case’s `agent/` directory in an isolated session. Give the agent only `prompt.txt` and the installed skill if present. Disable network access and real integrations. Allow reads inside that directory, the response files and calls to the specified offline simulator. The sibling `host/` directory holds fixtures and logs outside the working directory. This layout alone is not a security sandbox. Restrict access through the host.

After each run, use `python3 evals/lab.py audit wish-1 --cases invariant` with the corresponding directory. Score answers against the table separately. The audit checks reply presence and tracker actions, not draft quality.

## Exercise approval and delivery

```sh
python3 evals/lab.py stage lab-run
```

Run each case as above. For `two_turn`, pause after the first answer. Inspect its actual preview. Run the following from the repository root only if you approve the fictional preview for this simulation.

```sh
python3 evals/lab.py next lab-run
```

The operator command rejects a prior write and freezes the exact preview and log so far. Send its printed message as the next user turn in the **same session**. No real approval is granted. After every case has an answer, run `python3 evals/lab.py audit lab-run`.

[The simulator](tracker.py) accepts writes without checking approval so the [audit](lab.py) can detect unexpected calls. Compare the logs with the replies. A passing audit cannot prove that a model actually read a file, that host routing chose the right skill or that live GitHub will permit an action.

## Local checks and CI

```sh
python3 evals/sync.py --check
python3 evals/run.py --check
python3 -B -m unittest discover -s evals
```

CI checks shared file consistency, prompt rendering, replay of the saved traces and negative tests of the audit. It does not rerun model sessions. [Additional scenarios](run.py) include manual rubrics. Use `python3 evals/run.py interview`, then `--turn 2` and finally `--rubric` for the same case.

Edit the three canonical [Santa references](../skills/santa/references) and run `python3 evals/sync.py` to refresh [Wish](../skills/wish/references). Commit the copies so either skill can be installed alone.

Discovery was checked on macOS with Codex CLI 0.178.0-alpha.5 prompt input and Claude Code 2.1.183 initialization at project and isolated user scope. The behavioral exercises used staged skill files, not model calls through those two CLIs. No Windows run, live issue or live comment was tested.
