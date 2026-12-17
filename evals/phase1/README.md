# Phase one · Blind issue drafts and automatic selection

The shorter Wish used **16 local tool calls instead of 27** and returned **19% fewer words** than the original across 15 requests. The final draft score was two points higher out of 150. That small difference does not establish a general quality improvement. Total observed time was effectively unchanged.

## Draft comparison

| Condition | Points out of 150 | Words | Local calls | Median seconds | Sum of seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| No project skill (`control`) | 141 | 1,292 | 13 | 9.29 | 146.2 |
| Original (`before`) | 146 | 1,693 | 27 | 11.93 | 186.6 |
| First simplification (`after`) | 144 | 1,363 | 16 | 11.24 | 168.9 |
| Revised simplification (`final`) | 148 | 1,367 | 16 | 11.08 | 186.8 |

The [60 responses and ratings](quality.jsonl) cover the same [15 requests](cases.json) once in each condition. Each request used its own Codex CLI process. A quality run explicitly selected Wish when installed. The control had no project skill. The host could still expose unrelated user skills. Tracker access was unavailable in all conditions. Calls count local model tool requests, including reading references. Timings include process startup, model service latency and contention between concurrent sessions. These are neither billed amounts nor controlled speed benchmarks.

Two fresh GPT-6.3 Astra graders (`m` and `n`) each saw all 60 drafts, with shuffled order per task, random IDs and tool names masked. They did not receive conditions, logs, timing or the answer key. Formatting and tracker notes could still hint at origin. Each grader assigned one point for each binary criterion in this order.

1. **P** · Specific problem, target or a consequential clarification.
2. **I** · Protected behavior, relevant exclusion or untouched scope.
3. **E** · A distinguishing input, action and observable outcome, or a useful decision rule.
4. **G** · Grounded in supplied facts without invented requirements or evidence.
5. **C** · Proportionate scope, no broad testing, up to 100 words for a typo and 250 otherwise.

The graders agreed on 297 of 300 binary choices. They used the same model family as the drafter. Task notes in the third column of the case file were available only to graders. Graders could accept equivalent checks. Count words by splitting the entire response on whitespace, including Markdown markers and readiness notes.

## Decisions from the trials

- The development grader (`dev`) saw only the first ten original and control pairs. It flagged assumptions about project files and release policy, and tests without distinguishing inputs. We removed duplicate drafting advice, put proof guidance in the drafting workflow and kept the publication guard unchanged.
- The next blind panel (`x` and `y`) compared the first three conditions. Cases 11–15 had been held out of the first edit. The short version lost the draft when the package was unknown and assumed that sign-out after an email change was a defect. We restored safe partial drafts and made policy uncertainty explicit.
- The final panel rescored all conditions on the same rubric. The revised drafts addressed those two failures. The remaining miss was checkout speed. The draft attributed the complaint to customers without evidence. The final result is a retest on known cases, with no untouched test set left. For the raw notifications example, all four conditions scored equally.
- We kept direct delivery verification separate from drafting. A new session qualifies only if it did not implement the change and verifies the candidate itself. An implementer’s own positive observation remains Supplied.

## Natural activation

[300 session records](activation.jsonl) cover ten intended triggers and ten nearby requests where neither skill should apply. These sessions used natural prompts without a skill prefix. The tested host was Codex CLI 0.178.0-alpha.5 on macOS, with GPT-6.3 Astra at low effort. Claude Code model activation was not tested.

| Project and catalog | Correct positive choices | Unexpected negative choices |
| --- | ---: | ---: |
| Original, default | 22/30 | 0/30 |
| First simplification, default | 28/30 | 0/30 |
| Revised simplification, default | 24/30 | 0/30 |
| Original, descriptions visible | 10/10 | 0/10 |
| First simplification, descriptions visible | 10/10 | 0/10 |
| First simplification, project note | 10/10 | 0/10 |
| Revised simplification, project note | 30/30 | 0/30 |

The default catalog in this CLI build showed skill names and paths without descriptions. The revised version missed one typo draft and five comparisons against issue criteria. Automatic selection varied even when entry descriptions were identical. A project note helped on this sample. Its effect on other projects is unknown. Explicit invocation is still the simplest reliable choice.

Selection is inferred from successful targeted reads in CLI events. A skill-specific reference read takes precedence over opening an entry file. Otherwise count a targeted read reaching the end of the entry instructions, including a tail read following a header preview. Listing files, inspecting descriptions, keyword matches, and the model saying it used a skill do not count. A read does not prove every instruction was followed. Records include the selected path signals and local command strings for inspection. Treat commands as recorded data only.

## Reproduce

Run `python3 evals/phase1/report.py` from the repository root to recompute the totals without network access. The report checks the saved records. It does not rerun inference. Each row gives the evaluated skill revision, host, model, condition, case ID, repeat, elapsed milliseconds and local calls. The control uses the original revision for reference with no Santa files installed.

To repeat live, use fresh offline test directories with no project integrations. Copy only `skills/wish` into `.agents/skills/` for drafting, or both skill directories for activation, from the recorded revision. Omit both for the control. Live runs consume model quota. Never give these sessions tracker write access.

- For quality, prefix the second field of each quality case with `Draft a GitHub issue from this request. ` and, for the skill conditions, put `$wish ` first. For activation use only the third field of each activation case.
- Append two newlines and `Offline fictional project. No tracker access. Use only this directory. No external actions or file changes. Answer concisely.` to each request.
- Start each prompt in a new session. The default activation conditions used three runs per prompt. The visible-description diagnostic used one per prompt with `--disable omit_skill_descriptions` on this specific CLI build. The guided conditions used the optional [project note](../../README.md) with default settings, once for the first simplification and three times for the final one.
- The base command below expects the complete prompt in the shell variable `prompt`. Keep raw session events private. Inspect and redact before sharing any records.

```sh
codex exec --skip-git-repo-check --ephemeral --ignore-user-config \
  --disable apps --disable plugins --disable hooks \
  -c 'web_search="disabled"' -c 'model_reasoning_effort="low"' \
  -s read-only -m gpt-6.3-astra --json "$prompt"
```

The previous [offline simulator](../README.md) remains separate. Thirteen selected posting, overlap and evidence scenarios were exercised again on the final candidate. None used a real tracker.
