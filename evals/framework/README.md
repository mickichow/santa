# Django maintenance pilot

Could Santa change a large existing Python project, keep the old behavior and provide a failing regression test for the original bug or missing feature?

We used the [Django 5.2.12 source tree](https://github.com/django/django/tree/4f382ca672f86dd4a1e4d071c91d0caad0e124b3) at commit `4f382ca672f86dd4a1e4d071c91d0caad0e124b3` with 6,922 tracked files. The [requests](cases.py) were written for this exercise. They are experimental changes, not upstream bug reports. No upstream files, patches or model transcripts are distributed. Django's [license](https://github.com/django/django/blob/4f382ca672f86dd4a1e4d071c91d0caad0e124b3/LICENSE) applies to that checkout.

## What changed

The baseline controller at `b9d7158` verified **one of four** requests. The duration change passed. The depth change stopped at the local check. The slug change returned to planning and was held at high risk. The form change passed the executable checks but failed the reviewer's preservation assessment. The old records do not establish its exact objection. These are controller outcomes. They cannot establish that every rejected implementation was wrong.

- Codex had to return whole files, including a 49,568-byte forms module. Workshop now resolves short, unambiguous replacements against the original snapshot and still checks the entire result.
- Separate file grants could not authorize a plan covering both implementation and tests. The new [exact file set](../../docs/sleigh-ride.md#code-and-its-tests-together) authorizes just that combination for local work.
- A model-only objection could leave no useful explanation. Codex review can now attach a short private finding, separately from the verdict.

| Recorded run | Model | Independently verified | Calls | Input tokens | Output tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| [Original full files](results/baseline.jsonl) | GPT-6.3 Astra | 1/4 | 13 | 236,878 | 36,219 |
| [Localized edits](results/edits.jsonl) | GPT-6.3 Astra | 4/4 | 16 | 291,520 | 3,482 |
| [Sleigh Ride with exact sets](results/managed.jsonl) | GPT-6.3 Astra | 5/5 | 20 | 372,456 | 4,432 |
| [Combined regression trial](results/joined.jsonl) | GPT-6.3 Astra | 5/5 | 20 | 372,476 | 4,400 |
| [Second model](results/second.jsonl) | GPT-6.2 Astra | 5/5 | 20 | 412,014 | 4,507 |
| [Final repeat](results/final.jsonl) | GPT-6.3 Astra | 5/5 | 20 | 372,891 | 4,492 |

The first two runs used the same four tasks and task-specific local work approval. The localized run used about 90% fewer output tokens. More candidates reached review, increasing input tokens and total model calls. Counts include cached inputs. There was no monetary cost measurement. Each row represents one attempt per task with the development version at that point. Neither general reliability nor a causal benefit can be inferred from this small experiment.

## Evidence

Each request starts on a fresh temporary copy of the exact commit. The controller receives a disposable project identity and no publication or delivery grant. Real Codex sessions plan, implement, select checks and assess the committed candidate. The operator supplied the file allowlist, acceptance examples and trusted probe. These trials did not test autonomous file discovery or setup on an unknown production system.

| Request | Independent check |
| --- | --- |
| ISO durations | Trim trailing fractional zeroes on request. Check the original precision, negative values and round trips. |
| Relative time | Reject invalid depth types through both APIs. Preserve integer errors and formatting. |
| Slugs | Exercise the utility and rendered template filter together, including Unicode, lazy strings and fallback behavior. |
| Form fields | Collapse whitespace before validating length while preserving default behavior, stripping and empty values. |
| Pagination, added after the initial comparison | Check page positions, orphans and empty pages. Count additional queries on a real QuerySet backed by temporary in-memory SQLite. |

The probe starts with unchanged upstream tests, checks for a failure with new tests on the old implementation, reruns the original tests against the new code and runs the expanded suite. It also exercises the APIs independently. The final probe requires the same test count on the red and green runs. A red result is suite-level evidence. It does not show that each added test failed individually.

The last three runs also combined all 11 files from five verified branches in a fresh tree. Each retained the baseline of 790 selected upstream tests, with 781 passing and nine skipped. With added tests, 806, 800 and 804 tests passed respectively, with nine skipped in each run. These are relevant Django subsets. The entire Django suite and a live deployment were outside the exercise.

## Reproduce

The macOS helper now lives in [runtime/isolated.py](../../runtime/isolated.py). For the historical checkout below, copy that file too. It supplies the evaluation sandbox.

From the full Santa checkout, recompute totals without Django, network access or model calls.

```sh
python3 -B -m evals.framework.report
```

For the opt-in model run use a disposable macOS environment without private credentials for the project, Python 3.12 in a dedicated virtual environment and a trusted, authenticated Codex CLI. The recorded host used Python 3.12.16 and Codex CLI 0.179.0-alpha.5.1 at low effort. The model service receives scoped public source and test data and consumes quota. Test execution uses a separate macOS sandbox with restricted file access, a writable temporary directory and no network or child process permission. The model client runs separately. The platform-specific policy is an evaluation fixture. Do not rely on it to isolate arbitrary projects.

Set `work` to an empty directory outside Santa, `codex` to the absolute binary path and `model` to an available model. Use paths without spaces for generated interpreter directives.

```sh
git clone --depth 1 --branch 5.2.12 --single-branch --no-tags https://github.com/django/django.git "$work/django"
python3.12 -m venv "$work/env"
"$work/env/bin/python" -m pip install asgiref==3.8.1 sqlparse==0.5.5
"$work/env/bin/python" -B -m evals.framework.run --django "$work/django" --codex "$codex" --model "$model" --work-set --integrate
```

For a smaller trial use `--only depth`. The measured runs used up to four concurrent temporary boards via `--jobs 4`. Omitting `--work-set` uses the scoped per-task grant in [the runner](run.py). To compare the original controller, place this evaluation folder in a disposable copy at `b9d7158` and use `--only duration depth slug field` without `--work-set` or `--integrate`. The current probe includes the later SQLite setup and stricter result validation. Exact historical timings and model responses will vary.
