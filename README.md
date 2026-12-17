![Santa with check marks for eyes in a winter forest. Turn rough ideas into issues agents can prove done.](art/banner.svg)

# Santa

Santa turns a rough idea into a GitHub issue a coding agent can act on. It asks what should change, what must stay true and how to prove both.

| Start here | Claude Code | Codex |
| --- | --- | --- |
| Draft a clear request quickly | `/wish Fix the typo on Save` | `$wish Fix the typo on Save` |
| Talk through a decision | `/santa Help readers hide finished books` | `$santa Help readers hide finished books` |

Both paths share [templates](skills/santa/assets) and the [publication guard](skills/santa/references/workflow.md#publication-guard-for-both-entry-points). **Drafts come first.** Nothing gets filed until you approve the exact previews and destination.

## Wish List → issue → Check It Twice

**Wish List** · “When I mute weekly summaries, delivery alerts stop too. The screen looks right.”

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

**Check It Twice** · Ask `/santa Check It Twice` or `$santa Check It Twice` with the issue and evidence. This optional review is read-only and nonblocking. Here is a fictional example.

| Criterion | Verdict | What the evidence shows |
| --- | --- | --- |
| Summaries stay muted | **Nice** | [Fresh sign-in](docs/evidence.md#settings-readback) shows summaries off. |
| Alerts stay enabled | **Naughty** | [The same readback](docs/evidence.md#settings-readback) shows alerts off too. The reverse case remains unchecked. |
| Only alerts arrive | **Not checked** | [Coverage](docs/evidence.md#coverage) shows no inbox test. |

**Overall · Naughty.** One saved setting contradicts the rule. Green CI cannot establish intent or safety. A screenshot cannot prove persistence. The review distinguishes implementation, merge and live verification. It never approves or blocks a merge.

## Install both skills

From the target project root, run the common step and then one install block in a POSIX shell. Use a fresh download directory. The commands leave existing skill folders untouched.

```sh
git clone --depth 1 https://github.com/mickichow/santa.git santa-download
```

**Codex**

```sh
mkdir -p .agents/skills &&
  mkdir .agents/skills/santa .agents/skills/wish &&
  cp -R santa-download/skills/santa/. .agents/skills/santa/ &&
  cp -R santa-download/skills/wish/. .agents/skills/wish/
```

**Claude Code**

```sh
mkdir -p .claude/skills &&
  mkdir .claude/skills/santa .claude/skills/wish &&
  cp -R santa-download/skills/santa/. .claude/skills/santa/ &&
  cp -R santa-download/skills/wish/. .claude/skills/wish/
```

Keep the two folders side by side. The download is no longer needed after copying. Open a new session in that project. In Codex, look for `$wish` and `$santa` in the skill picker. In Claude Code, look for `/wish` and `/santa`.

## How a wish becomes an issue

1. **Check the project.** Local rules come first. Wish can fast-track a single precise, reversible, low-risk edit such as an isolated typo. It uses one read-only duplicate search and one concrete check. If the tracker is unavailable, you still get a copyable draft marked unchecked and blocked from publication. Uncertain requests, behavior changes and permission changes stay in normal Wish.
2. **Choose the conversation.** Wish asks at most one blocking question. Santa asks one consequential question at a time, suggests a default and explains the tradeoff. Both stop when the outcome and proof are clear.
3. **Review the preview.** A wording fix may need two sentences. Split only outcomes that can ship independently. For a larger change, expect the user impact, current and target behavior, scope, focused proof and handoff.
4. **Publish only if requested.** Approve specific previews for a verified destination after reading them. Even after a fast draft, the agent rechecks permissions and searches open and closed issues and PRs separately. A separate approval is needed for labels. GitHub access comes from your host. No token belongs in a prompt.

These skills provide instructions. Your host controls permissions. Use a private reporting channel for sensitive evidence and suspected vulnerabilities.

## Explore

- [Quick draft, interview and split examples](docs/usage.md) · [Four worked issues](docs/examples.md)
- [Review rubric](skills/santa/references/review.md) · [Offline evaluations](evals/README.md)
- [Credits and sources](docs/sources.md) · [Logo](art/logo.svg) · [MIT License](LICENSE)
