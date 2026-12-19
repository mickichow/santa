# Finding files and tests from a wish

Can Santa identify the implementation and existing tests in a project without an operator-supplied file list? Can it propose executable evidence and verify the resulting change? How does that compare with a regular coding session?

The target was a public [Boltons 25.0.0 checkout](https://github.com/mahmoud/boltons/tree/c23dbdadb6fecdf505eb4231559561913b84c13f) with 110 tracked files. The [upstream license](https://github.com/mahmoud/boltons/blob/c23dbdadb6fecdf505eb4231559561913b84c13f/LICENSE) applies to that checkout. No upstream files, patches or transcripts are distributed. All writes stayed in disposable local copies.

## First attempts

| Model and mode | Exact source / existing test module | Passed independent scoring | Correct and verified by Santa | Held for evidence | Waiting to start | Median seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [GPT-6.3 Astra, ordinary Codex](results/control.jsonl) | See command counts below | 10/10 | — | — | — | 25.1 |
| [GPT-6.3 Astra, Santa](results/santa.jsonl) | 10/10 each | 9/10 | 2/10 | 7 | 1 | 64.45 |
| [GPT-6.2 Astra, ordinary Codex](results/control2.jsonl) | See command counts below | 10/10 | — | — | — | 22.7 |
| [GPT-6.2 Astra, Santa](results/santa2.jsonl) | 10/10 each | 8/10 | 2/10 | 6 | 2 | 59.45 |

Santa selected the expected implementation and test module on all 20 first attempts. Ordinary Codex got more requests right and finished faster in this small comparison. Each of its 20 edits touched only the expected source file. A successful command naming the expected test file appeared in 9/10 and 10/10 sessions respectively. This command count can miss broader runs and does not establish test success. The separate scorer ran the same relevant existing suite for both approaches.

In Santa's first runs, 17 candidates passed the outside checks. Only four received a verified verdict. A correct score means the candidate passed the finite scoring checks. It can still lack evidence for another behavior. No scored failure received verification. This exercise supplied no deliberately broken candidates and cannot estimate false acceptance rates.

## What required help

- Every Santa attempt used two authorization decisions. The harness approved sharing the public fixture and approved local scope, evidence and work in a disposable sandbox. No person typed a reply. This does not measure human review time or establish that a real owner would approve. No human supplied a path, test example or adapter per wish.
- After those approvals, eight requests per model still needed intervention in the first attempts. The reviewer held seven and six for evidence. The other one and two waited for work approval. The dictionary request mentioned missing keys. The existing risk floor flags “keys” even for ordinary mappings. The second model also hit a security hold on query parsing. The experiment never overrode these holds.
- Ordinary Codex received one local coding task per session with write access to its scratch project. All 20 returned a scored change without a follow-up. It had no Santa review or approval workflow.

## Development repeats

The first runs exposed a mismatch between the approved example and the example a planner could later ask the reviewer to check. For instance, one review requested a different date and interval. The explorer now asks for an assertion for each named control. The reviewer can connect the exact frozen test bodies to the test results. The planner is instructed to reuse the approved examples.

| Santa repeat | Exact source / existing test module | Passed independent scoring | Correct and verified | Held for evidence | Waiting to start | Failed before review | Median seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [GPT-6.3 Astra](results/repeat.jsonl) | 10/10 each | 8/10 | 8/10 | 0 | 2 | 0 | 56.45 |
| [GPT-6.2 Astra](results/repeat2.jsonl) | 10/10 each | 7/10 | 5/10 | 2 | 2 | 1 | 56.5 |

Across repeats, verified results rose from four to thirteen while candidates passing independent scoring fell from seventeen to fifteen. The gap between coding and verification narrowed. This does not show better coding. Both repeats stopped for work approval on dictionary and query keys. In the GPT-6.2 repeat, the reviewer wanted additional observations for the relative-time and formatting requests. The circular-pair request stopped in Workshop without a candidate. The saved record cannot distinguish a bad edit, a check failure or an environment problem for that stop.

These are development repeats on the same wishes. The GPT-6.3 repeat used the revised prompts and observations. The GPT-6.2 repeat also used the final host-side binding of approved proof and preservation fields. A separate deterministic test feeds the planner a different example and checks the board retained the approved one. No scoring key, risk rule or verification threshold was changed to obtain these results.

## Method and limits

The [ten requests and scoring key](cases.py) were written for this exercise after examining the public APIs. Their SHA-256 was recorded locally before either arm and is checked in [the report](report.py). The development process knew the tasks. Each coding session was fresh and received only its own wish and role context. This is a fixed comparison, with no remaining untouched holdout. Prior model knowledge of the public library is unknown.

- The [control](control.py) had ordinary sandboxed local shell, read and edit tools. It received the same wish with instructions to edit implementation only, leave tests intact and run checks. It received no Santa files, path hints or acceptance checks.
- The [Santa runner](trial.py) used the normal Sleigh Ride discovery, proposal, setup and local execution paths. Codex selected the files and wrote a test for the requested change and a control. Project code and tests ran separately from the model. The same model family planned, edited and assessed in separate tool-free sessions. No tasks were retried within a row.
- The scorer used the expected module only after the session. Each candidate had to change only that file, pass the separate behavioral assertions and keep the original passing count on that module's upstream test file. The original implementation failed all ten new checks. A request without a candidate counts as unsuccessful. Test modules are reused between requests. These counts do not represent the full upstream suite.
- Records include scope, case outcome, token counts, elapsed time and, where available, review findings. The first GPT-6.3 run predates recording individual blocker reasons and findings. The control's `calls` counts shell commands. Santa's counts model sessions. Durations exclude outside scoring and include local orchestration. Runs overlapped. There was no monetary cost measurement.
- Nine modules in one Python package, mostly small optional arguments and one Danish request, provide limited evidence for larger codebases, missing tests, other languages or ambiguous requirements. No production service, release or third-party write was exercised.

## Separate discovery check on a larger project

On the [previously used Django checkout](../framework/README.md), a local preview shortlisted 82 paths with 1,564 other eligible paths outside the shortlist. With GPT-6.3 Astra, asking the paginator to show the page item range and preserve empty pages produced a clarification about an existing display versus a new method. After specifying a method with inclusive positions, an empty result of (0, 0) and unchanged query counts, Santa selected `django/core/paginator.py` and `tests/pagination/tests.py`. It proposed examples and left the pytest module empty. Django needs a project runner. This checked discovery and clarification only. No Django edits were made.

## Recompute or repeat

From the full checkout, run `python3 -B -m evals.discovery.report` to validate paired records and recompute totals offline. CI does this without API calls. For a live run use a disposable macOS host, Python 3.12, Git and a trusted authenticated Codex CLI. The recorded versions were Python 3.12.16, pytest 8.4.2 and Codex CLI 0.179.0-alpha.5.1 with low reasoning effort. This shares public source, executes generated code and consumes model quota. Review the [runner limits](../../docs/discovery.md). Use paths without spaces for generated interpreter directives.

Set `work` to an empty directory outside Santa, `codex` to the absolute binary path and `model` to an available model. Use a fresh clone and private, trusted environment. The harness automatically authorizes only this specific public fixture. Do not use it as an approval policy on another project.

```sh
git clone --depth 1 --branch 25.0.0 --no-tags https://github.com/mahmoud/boltons.git "$work/target"
git -C "$work/target" branch main HEAD
python3.12 -m venv "$work/env"
"$work/env/bin/python" -m pip install pytest==8.4.2
"$work/env/bin/python" -B -m evals.discovery.control --source "$work/target" --codex "$codex" --model "$model"
"$work/env/bin/python" -B -m evals.discovery.trial --source "$work/target" --codex "$codex" --model "$model"
```

The measured runs used two or three parallel temporary projects with `--jobs`. The current runner exercises the final implementation. Live responses, timing and verdicts can vary.
