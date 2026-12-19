![Santa with check marks for eyes in a winter forest. Turn rough ideas into issues agents can prove done.](art/banner.svg)

# Santa

Turn a rough request into a GitHub issue a coding agent can act on. **Check It Twice** means checking the issue as you write it and checking the solution when it comes back.

| Start here | Claude Code | Codex |
| --- | --- | --- |
| Draft a precise change | `/wish Change “Svae” to “Save” on Profile only` | `$wish Change “Svae” to “Save” on Profile only` |
| Talk through a decision | `/santa Help readers hide finished books` | `$santa Help readers hide finished books` |

Install either skill or both for drafting and reviewing issues. **Automation needs a separate, full Santa checkout.** Copying a skill does not install Workshop, the independent Check It Twice runner or any background service. By default, drafts use the language of the project’s issues. You can request another. Approved labels stay verbatim.

For reliable selection, name the skill as shown above. If you prefer natural requests and have both installed, you can add this optional note to your project’s `AGENTS.md` for Codex.

```text
For a direct GitHub issue draft or ticket, use Wish. For a guided issue interview or a comparison between a change and issue acceptance criteria, use Santa. Skip both for general status, debugging, translation and routine code review.
```

See the [blind draft comparison and activation tests](evals/phase1/README.md) for measured results and limits.

## 1. Check the issue

**Wish List** · “When I mute weekly summaries, delivery alerts stop too. The screen looks right.”

A Save message can hide a bad write. The issue needs to say which setting changes and which one must stay on. Wish drafts directly and asks at most one blocking question. Santa works through open decisions with you one at a time. An isolated typo takes a shorter path.

**Issue preview**

> **Keep delivery alerts on when a customer mutes weekly summaries**
>
> Customers miss delivery updates. With both options on, muting summaries reportedly disables both. Change only how notification preferences are saved.
>
> - [ ] In a test account, mute summaries and sign in again. Summaries stay off.
> - [ ] Delivery alerts stay on. Repeat with the switches reversed to check independence.
> - [ ] Trigger both events locally after muting summaries. Expect one delivery alert and zero summaries in the test inbox.
>
> Reproduce first. Return a repeatable regression check and sanitized counts. Stop before release.

Before calling the draft ready, confirm the scope, target, protected behavior and proof. If drafting ends here, the solution check is still pending.

## 2. Check the solution

Ask **“Does this PR meet the issue criteria?”** with the issue and candidate. Santa handles this comparison. If only Wish is installed, invoke it explicitly with the issue and the candidate. A general progress question does not request an issue review. The [evidence rules](skills/santa/references/evidence.md) apply before Santa calls delivery verified or done.

| Criterion | Status | Fictional evidence |
| --- | --- | --- |
| Summaries stay muted | **Supplied** | [The tester’s report](docs/evidence.md#settings-readback) says summaries stayed off. |
| Alerts stay enabled | **Failed** | [The same report](docs/evidence.md#settings-readback) says alerts also turned off. |
| Only alerts arrive | **Not checked** | [Coverage](docs/evidence.md#coverage) shows no inbox test. |

The solution fails a business rule even though CI passed. A screenshot cannot prove persistence. **Verified** requires independent confirmation for the requested revision and scope. The implementer’s own positive checks are **Supplied**. A fresh session counts only if it took no part in implementation and directly verifies the candidate. For a typo, a non-author can confirm the result directly. High-risk work requires a fresh reviewer. Implementation, merge and live verification are distinct. Santa’s assessment never approves or blocks a GitHub merge.

## Posting to GitHub

A copyable draft and permission to post are separate. Missing or truncated coverage of either issues or PRs leaves the draft usable and posting on hold. Mark incomplete coverage as partial. Flag possible overlap even if only a PR matches. Reuse recent complete coverage when nothing material changed. Prefer a useful addition to an existing issue over a duplicate.

Approve the exact preview and destination after review. A comment requires its own approval for the specific issue and text. [The publication guard](skills/santa/references/publish.md) applies across tools. For drafting, use read-only host permissions. For posting, require host confirmation for writes on **every** enabled route, including CLI, API and MCP. A shell hook alone cannot enforce this. Keep sensitive evidence private.

## Optional local automation

The two skills above work with GitHub issues. The local runtime below takes wishes from a private file. It has its own planner, permissions and tests. Posting an issue does not start it. The [runtime pilot](evals/pilot/README.md) measures delivery and review separately from skill activation.

### Start on an existing project

**Sleigh Ride** previews the project and builds a private workspace after approval. **Elf Check** reports what is ready and what needs attention. These two modes use a reviewed copy of the Santa runtime outside the project. The installed skill alone can still draft and review issues.

| Task | Claude Code | Codex |
| --- | --- | --- |
| Preview setup | `/santa sleigh-ride` | `$santa sleigh-ride` |
| Inspect the workspace | `/santa elf-check` | `$santa elf-check` |

From a trusted Santa checkout, run `python3 -m runtime sleigh-ride "$project"` with the path to your existing checkout. See the [walkthrough](docs/sleigh-ride.md) for a one-time approval, background monitoring, checks and stopping safely.

When the relevant files are unknown, [explore one wish](docs/discovery.md). Review the sharing scope, then the proposed changes, existing tests and evidence. See the [comparison with ordinary Codex](evals/discovery/README.md).

For a change spanning source and regression tests, [approve an exact file set](docs/sleigh-ride.md#code-and-its-tests-together) for local work. The [Django pilot](evals/framework/README.md) used five development exercises, operator-selected files and a subset of upstream tests. Those exercises were used to improve Santa and do not estimate success on unseen requests.

For a small HTML interaction, [set up a Chromium journey](docs/journeys.md) to test the exact action and a negative case. Sleigh Ride also offers read-only project references, one bounded correction and a second assessment for selected risks.

Append a line to the private **WISHLIST.md** and follow **STATUS.md**. Santa supplies the ID.

```markdown
- Replace "Hlep" with "Help"
```

The default watcher stops at independent review. For hands-off edits, preview `python3 -m runtime sleigh-ride "$project" --autopilot 24`. After approval, **Dress Rehearsal** tests a change and restores a disposable copy. **Autopilot** then processes approved wishes for up to 24 hours or 100 actions. The default destination is private staging.

A dedicated static HTML site can use the built-in release and rollback tools. For supported Python, Node and PHP apps, Sleigh Ride can [generate and rehearse a hosting integration](docs/application-hosting.md) using a local Docker image. Start in private staging or connect an existing release directory. [Provider and database integrations](docs/infrastructure.md) can run staging on AWS Lambda or Kubernetes and check multiple live origins. For small PostgreSQL or SQLite tables, [rehearse a column copy](docs/infrastructure.md#production-migration) and approve the exact data change separately. [Choose a target](docs/sleigh-ride.md#autopilot) before granting delivery access. Installing the skill alone starts nothing.

## Run the whole wish list

After [one-time setup](docs/wish-list.md), add a line such as `W1 | Change Hlep to Help. Keep the link destination.` to a private text file. If Santa needs clarification, the board’s status report shows the question. Append your answer and the next pass picks it up.

Try `python3 -m runtime.flow_demo` to follow one wish from an empty board to a checked local release. Add `--fault` to see recovery. The demo uses stand-in agents by default and supports real Codex sessions.

For your own project, `python3 -m runtime run "$profile"` previews intake. Add `--execute` for planning, implementation and independent checks. Draft PRs and delivery each need separate opt-in. The [operator guide](docs/wish-list.md#run-and-monitor) covers polling, budgets and safe stops.

## Elves · Watch and assign wishes

[Elves](docs/elves.md) watches the local [task board](docs/task-board.md). It offers new wishes to Santa, approved work to Workshop and submitted candidates to a reviewer. Priorities run from 1 to 5. A task waiting for an answer, approval, dependency or busy area does not block unrelated work.

Try it from a checkout with Python 3.9 or newer.

```sh
python3 -m runtime.elves_demo
```

The demo uses temporary data. The real watcher runs only when started explicitly. It assigns work to local inboxes. It does not launch agents, edit code, poll GitHub, merge or deploy. Installing a drafting skill alone leaves the board and watcher disabled.

## Workshop · Implement assigned changes

[Workshop](docs/workshop.md) starts a coding agent for an approved Elves assignment. A host check must pass before Workshop creates a local branch and hands the commit to an independent reviewer. Draft PRs require explicit opt-in for the named repository. Review, merge and deployment remain separate.

Try `python3 -m runtime.workshop_demo` for an offline exercise with a stand-in agent, a real Git branch and a reviewer handoff. The [worker guide](docs/workshop.md#run-a-worker) covers Codex, custom agents, checks and stopping safely.

## Check It Twice · Test the candidate

[A fresh reviewer](docs/check-it-twice.md) selects checks and evaluates independent observations against the issue. It gets the committed files without Workshop’s explanation. Missing proof keeps the task in review. Only confirmed behavior can count toward verification.

Run `python3 -m runtime.review_demo` to see two changes pass the same label check. One breaks the link. The [optional Chromium exercise](docs/check-it-twice.md#optional-chromium-exercise) tests the actual click.

## Rudolph · Deliver and check the release

[Rudolph](docs/rudolph.md) can merge an independently verified candidate, deploy it through a project adapter and check the served version. A confirmed regression triggers an authorized rollback. Uncertain results stop delivery for inspection.

Try `python3 -m runtime.rudolph_demo` for two offline runs with Git, a local HTTP site and cache invalidation. The first change goes live in the sandbox. The second restores the previous version.

## Install or update

Choose a reviewed revision of [this repository](https://github.com/mickichow/santa). Copy the full commit SHA from its commit page. Pinning keeps an update from changing the instructions unnoticed.

**For local automation** keep the complete clone outside your project. Set `REV` first and choose an unused directory for `SANTA_RUNTIME`. Run the runtime commands from that directory.

```sh
git clone --no-checkout https://github.com/mickichow/santa.git "${SANTA_RUNTIME:?Choose a new directory}" &&
  git -C "$SANTA_RUNTIME" checkout --detach "${REV:?Set the full SHA}" &&
  test "$(git -C "$SANTA_RUNTIME" rev-parse HEAD)" = "$REV" &&
  cd "$SANTA_RUNTIME" && python3 -B -m runtime sleigh-ride --help
```

**For the conversational skills** copy the individual folders into a discovery directory.

| Host | Current project | All projects for your user |
| --- | --- | --- |
| Codex | `.agents/skills` | `~/.agents/skills` |
| Claude Code | `.claude/skills` | `~/.claude/skills` |

From the target project, this POSIX shell example installs Wish for Codex. Set `REV` to the reviewed SHA first. Choose `name=santa` for the interview skill or change `dest` to another location in the table. Use a fresh download for each run.

```sh
name=wish
dest=.agents/skills
download=$(mktemp -d) &&
  git clone --no-checkout https://github.com/mickichow/santa.git "$download" &&
  git -C "$download" checkout --detach "${REV:?Set REV to the full commit SHA}" &&
  test "$(git -C "$download" rev-parse HEAD)" = "$REV" &&
  mkdir -p "$dest" && mkdir "$dest/$name" &&
  cp -R "$download/skills/$name/." "$dest/$name/"
```

**Windows or manual install** · Browse the selected commit on GitHub, download its ZIP and extract it. Copy the complete `skills/wish` or `skills/santa` folder into the chosen destination. On Windows, use your user profile directory for `~`. The resulting path ends in `wish/SKILL.md` or `santa/SKILL.md`.

**Update** · Move your previous skill folder to a backup outside the discovery directories. Install from the next reviewed SHA and start a fresh session. Restore the backup to roll back. Never overlay files from different revisions.

Discovery was checked on macOS in isolated project and user directories for both hosts. Windows instructions are untested. See [test details and limits](evals/README.md).

## Explore

- [Quick draft, interview and split examples](docs/usage.md) · [Worked issues](docs/examples.md) · [Issue formats](skills/santa/references/workflow.md#compose-and-check)
- [Offline evaluations](evals/README.md) · [Credits and sources](docs/sources.md) · [Logo](art/logo.svg) · [MIT License](LICENSE)
