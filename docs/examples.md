# Worked examples

All reports, environments and search results are fictional. For the first four, assume complete searches of open and closed issues and pull requests, including merged work, found no relevant match. Each is a draft ready for review. In real use, report coverage outside the issue. No checks have been executed.

## Small fix

**Request** — “The invoice button has a typo.” The author confirmed the wording and destination.

> **Correct “Create invoice” on the empty Invoices page**
>
> New users see “Create invioce”. Change only that label to “Create invoice” and keep the existing editor action.
>
> Open the empty page, confirm the corrected label and click it once. Return the text diff and confirm the same editor opens. Stop at implementation.

## Bug with a misleading success signal

**Request** — “Muting summaries still silences delivery alerts. Save says it worked and CI passed.”

> **Keep delivery alerts on when a customer mutes weekly summaries**
>
> Customers miss delivery updates. With both preferences on, saving weekly summaries as off reportedly turns both off when settings reopen. Each preference must save independently.
>
> **Scope** — Limit the change to saving notification preferences. Preserve defaults and message content. Use a synthetic account and local message sink only.
>
> **Acceptance and proof**
>
> - [ ] In Notification settings, start with both on. Turn weekly summaries off, save and reopen in a fresh session. Record both values before and after the fix. Expect summaries off and delivery alerts on.
> - [ ] From that saved state, trigger one synthetic event of each kind. After both events finish processing, the empty test inbox should have received one delivery alert and zero summaries.
> - [ ] Reset to both on. Disable delivery alerts only. Save and reopen. Summaries stay on and delivery alerts stay off.
>
> **Handoff** — Reproduce the first case before editing. Turn the two saved-state cases into a repeatable regression check with fixed inputs. Return the focused results and sanitized counts for independent review. Stop before release.

**Why the easy test fails** — An implementation that writes the edited value to both preferences can pass a test that checks only the switch the customer touched. Even a screenshot of the correct pair before reload can hide a bad write. The fresh read checks both values. The test inbox establishes which messages would reach the customer.

## Feature with visual states

**Request** — “Add an unread filter. It must work with search.” The author supplied both widths, placement and empty-state text. The project form has two fields.

> **Let readers show only unread results in the library**
>
> **Summary** — Readers currently scan all search results. Add an unread toggle to the library. Keep the query and read status unchanged.
>
> **Checks**
>
> - [ ] Search for a term matching one read and one unread item. Switch the filter on. Only the unread match remains. Switch it off. Both return with the same query.
> - [ ] With only read matches, enabling the filter shows “No unread matches”.
> - [ ] At 360 CSS px, the toggle sits below search without clipping. At 1280 CSS px, it sits to the right on the same row. Capture the filtered and empty states at each width.
>
> Start with the two-item search. Return the result counts and captures with the implementation. Stop before merge.

## Spike

**Request** — “Is renderer B worth switching to?” An approved snapshot set and decision threshold exist.

> **Decide whether renderer B shortens preview waits without changing the images**
>
> Current preview speed is unmeasured. Use the same sandbox machine and ten fixed synthetic pages for each renderer. Make no product changes.
>
> Measure the current renderer first. Record per-page times, each median and snapshot differences. Recommend B only if all ten outputs match approved snapshots and its median is at least 20% lower. Keep the current renderer if B misses either condition. Report inconclusive if the comparison is invalid.
>
> Return a decision memo with the measurements and limitations. Stop before implementation.

## Hold for a possible duplicate

**Request** — “File a ticket. History export is too slow.”

**Draft — not ready.** A search of open and closed issues and PRs found an open bulk export issue and a merged timeout change. Deployment and current impact are unknown. Nothing was filed.

**Suggested addition** — A user reported slow History export. Check the affected version against the timeout change, then measure the same export workload before and after the change in a safe environment.

**One question** — Which export mode, version, environment and row count showed the delay, how long did it take and what time would be acceptable?
