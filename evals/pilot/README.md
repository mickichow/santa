# Can Santa finish a wish?

A small Playwright experiment on macOS with real Codex sessions. Every release here went to a disposable local HTTP server. The examples share a synthetic visitor guide and a narrow HTML vocabulary. They test one change per page, with owner-written checks. They do not measure arbitrary software development, unattended production operations or live provider reliability.

## Repeated delivery

Each trial starts with a new Git repository, private board and scoped expiring grants. One text wish goes through planning, implementation, independent review, private merge and a local traffic switch. A separate probe checks the served revision and bytes, then repeats the browser journey on the returned document. A final check looks for the unchanged heading and notice. No model sees an answer key. With the journey enabled, the model does see the required behavior and exact inputs. The checker and local release probe share the same journey, so both can miss an omitted requirement.

| Condition | Local releases | At least one of three | All three | Median seconds |
| --- | ---: | ---: | ---: | ---: |
| [Original controller](results/baseline.jsonl), one trial each | 2/10 | — | — | 32.19 |
| [Browser action traces and revised review](results/delivery.jsonl) | 8/30 | 3/10 | 2/10 | 32.22 |
| [Also give planning the approved journey](results/contract.jsonl) | 30/30 | 10/10 | 10/10 | 35.69 |
| [Three later cases](results/extra.jsonl), one trial each | 3/3 | — | — | 35.47 |

The original controller was a1de94b with the new external pilot and the first value-only browser probe. An initial setup run could not resolve the browser from the isolated home. All ten stopped at review. That environment failure is excluded from the table. The corrected baseline used the installed browser cache. The second and third conditions used the same requests, application data, model, trigger and four calls per run. Incomplete evidence parked every undelivered wish. In the third condition, 120 model calls used 1,180,824 input tokens including 207,616 cached and 7,608 output tokens. These are CLI usage counts. No invoice or monetary cost was available.

The early planner could invent different examples from the ones the operator's proof exercised. Exposing the actual inputs helped on the development set. Results are descriptive. Conditions ran sequentially during development, with concurrent trials, changing prompts and harness revisions. The final controller also tightened context isolation and prompt length. This is no causal benchmark or production success estimate. The three later cases tested fractional increments, a disabled control and a date boundary after the original comparison.

## Blind review

Each fresh reviewer received one candidate without the mutation label, expected verdict, another judge's conclusion or the probe's internal status. Each saw the issue, both revisions and direct observations. The candidate builder was deterministic. A correct candidate, a broken heading detected by the probe and a changed admission notice outside the probe ran in shuffled order. The latter ten candidates passed all browser assertions. The model still identified each violation. Count a hold separately from an explicit failure.

| Condition | Bad accepted | Bad rejected | Good approved | Good rejected | Good held |
| --- | ---: | ---: | ---: | ---: | ---: |
| [First probe, three tasks](results/before-blind.jsonl) | 0/6 | 6/6 | 0/3 | 0/3 | 3/3 |
| [Action traces, ten tasks](results/blind.jsonl) | 0/20 | 20/20 | 8/10 | 0/10 | 2/10 |
| [Second model, three tasks](results/second.jsonl) | 0/6 | 6/6 | 2/3 | 0/3 | 1/3 |
| [Second model with ECC guidance](results/ecc.jsonl) | 0/6 | 6/6 | 2/3 | 0/3 | 1/3 |

The first two rows used GPT-6.3 Astra. The last two used GPT-6.2 Astra on the same nine candidates. Adding ECC verification-loop as project guidance increased reported input tokens from 209,429 to 287,298 including cached tokens. Decisions were identical. Only that guidance was compared inside Santa. No ECC plugin, hooks or separate tool access were enabled. These results cannot rank the two products. Each blind case ran once per condition. Closely related models, similar mutations and the small sample limit generalization.

## Additional checks

- [Repair](results/repair.json) seeded an incorrect maximum of nine. A real reviewer detected it. Workshop produced a different revision with eight, which passed fresh review and an exact comparison. Missing observations, revoked grants and repeated failures are covered in [offline tests](../test_measured.py).
- [Existing project](results/project.json) ran one maintenance request on a temporary Git copy of Santa at a1de94b. The task appended a Danish verb to a parser. A task-specific local grant allowed work on that copy only. The controller offered one read-only reference, and a second model session examined automation risk. Two development trials were held for incomplete evidence. Another produced a plan exceeding the board's length limit. After aligning the examples and bounding the prompt, both reviews passed the exact change, prior syntax and seven invalid inputs. The project fixture checks a pinned source hash and an exact allowed diff before running the parser. The parser edit stays in the disposable copy.
- [Batch](results/batch.jsonl) uses one Sleigh Ride workspace, ten pages, a single private wish list and one uninterrupted controller invocation with local work grants only. All ten reached verified with 40 model calls and no intervention between wishes. The original checkout remained unchanged. This exercises the queue separately from the fresh delivery trials.

## Reproduce

Use the full checkout and a POSIX host. Recompute the published counts without a model.

```sh
python3 -B -m evals.pilot.report
```

For opt-in live evaluations use an authenticated, compatible Codex executable, Node and the local [Playwright setup](../../docs/journeys.md). Models receive synthetic work or the selected public project files. Calls can consume significant quota. Start with one task. The measured host used Codex CLI 0.179.0-alpha.5.1, low effort, Playwright 1.62.1 and Chromium 151.0.7922.34. Raw sessions and local paths are excluded. Results are sanitized event summaries and assessments, without raw prompts or generated files.

```sh
python3 -B -m evals.pilot.run --codex "$codex" --model "$model" --playwright "$playwright" --only range --contract --repair
python3 -B -m evals.pilot.run --codex "$codex" --model "$model" --playwright "$playwright" --trials 3 --contract --repair > trials.jsonl
python3 -B -m evals.pilot.report trials.jsonl --trials 3
python3 -B -m evals.pilot.run --codex "$codex" --model "$model" --playwright "$playwright" --blind
python3 -B -m evals.pilot.run --codex "$codex" --model "$model" --playwright "$playwright" --contract --repair --extra
python3 -B -m evals.pilot.repair --codex "$codex" --model "$model" --playwright "$playwright"
python3 -B -m evals.pilot.batch --codex "$codex" --model "$model" --playwright "$playwright"
python3 -B -m evals.pilot.project --codex "$codex" --model "$model"
```

Omit `--contract` to withhold the approved steps from planning. The project case needs local Git history containing the pinned commit. For the paired reference comparison use `--blind --only range focus language` twice on the second model, adding `--ecc "$reference"` once with the external [ECC verification skill](https://github.com/affaan-m/ECC/blob/main/skills/verification-loop/SKILL.md) at Git blob `c76c51b8c7f103b5b6a5531c038c1b2248662970`. It is passed as text only. Historical development runs are preserved as measurements. Running the current scripts exercises the current code.
