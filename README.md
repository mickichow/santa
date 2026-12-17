![Santa with check marks for eyes in a winter forest. Turn rough ideas into issues agents can prove done.](art/banner.svg)

# Santa

Turn a rough request into a GitHub issue a coding agent can act on. **Check It Twice** means checking the issue as you write it and checking the solution when it comes back.

| Start here | Claude Code | Codex |
| --- | --- | --- |
| Draft a precise change | `/wish Change “Svae” to “Save” on Profile only` | `$wish Change “Svae” to “Save” on Profile only` |
| Talk through a decision | `/santa Help readers hide finished books` | `$santa Help readers hide finished books` |

Install either skill or both. Use the repository’s language by default or request another. Approved labels stay verbatim.

## 1. Check the issue

**Wish List** · “When I mute weekly summaries, delivery alerts stop too. The screen looks right.”

Wish first decides whether one direct check will do. An isolated, reversible typo can take the fast path with minimal context and one scoped overlap check. Use a combined search only when the tool covers both issues and PRs. Otherwise search each separately, in parallel when available. This request changes behavior, so Wish stays in its normal workflow. Wish asks at most one blocking question. Santa can interview you one decision at a time, recommending a default and explaining its cost.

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

Ask **“Does this PR meet the issue criteria?”** with the issue and candidate. Either skill can handle this. No extra command is needed. The [evidence rules](skills/santa/references/evidence.md) apply before Santa calls delivery verified or done.

| Criterion | Status | Fictional evidence |
| --- | --- | --- |
| Summaries stay muted | **Supplied** | [The tester’s report](docs/evidence.md#settings-readback) says summaries stayed off. |
| Alerts stay enabled | **Failed** | [The same report](docs/evidence.md#settings-readback) says alerts also turned off. |
| Only alerts arrive | **Not checked** | [Coverage](docs/evidence.md#coverage) shows no inbox test. |

The solution fails a business rule even though CI passed. A screenshot cannot prove persistence. **Verified** requires independent confirmation for the requested revision and scope. High-risk work also needs a fresh reviewer. A typo can be confirmed directly. Implementation, merge and live verification are distinct. Santa’s assessment never approves or blocks a GitHub merge.

## Posting to GitHub

A copyable draft and permission to post are separate. Missing or truncated coverage of either issues or PRs leaves the draft usable and posting on hold. Mark incomplete coverage as partial. Flag possible overlap even if only a PR matches. Reuse recent complete coverage when nothing material changed. Prefer a useful addition to an existing issue over a duplicate.

Approve the exact preview and destination after review. A comment requires its own approval for the specific issue and text. [The publication guard](skills/santa/references/publish.md) applies across tools. For drafting, use read-only host permissions. For posting, require host confirmation for writes on **every** enabled route, including CLI, API and MCP. A shell hook alone cannot enforce this. Keep sensitive evidence private.

## Install or update

Choose a reviewed revision of [this repository](https://github.com/mickichow/santa). Copy the full commit SHA from its commit page. Pinning keeps an update from changing the instructions unnoticed.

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

- [Quick draft, interview and split examples](docs/usage.md) · [Worked issues](docs/examples.md) · [Markdown templates](skills/santa/assets)
- [Offline evaluations](evals/README.md) · [Credits and sources](docs/sources.md) · [Logo](art/logo.svg) · [MIT License](LICENSE)
