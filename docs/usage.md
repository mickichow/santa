# Two ways to write an issue

These fictional sessions use Claude Code syntax. In Codex, substitute `$wish` and `$santa`. Assume the described repository and search results were supplied for the exercise.

## Express

> /wish Correct “Svae” to “Save” on the profile form. Same submit action.

**Draft — ready for review.** Open and closed issues and PRs were checked, including merged work. This tracker supports combined search. On a split tracker, search each type separately. Neither type matched. Nothing published. Delivery verification remains for the implementer.

> **Correct the profile form’s Save button**
>
> Users see “Svae” when saving their profile. Change only that label to “Save” and preserve the submit action. Check the rendered form and return the label diff. Stop at implementation.

## Interview

> /santa Let readers hide finished books.

The agent checks the library and finds that the existing search resets each session. No matching issue or PR turns up.

**Santa** — Should the filter reset when the library reopens? I recommend resetting alongside search. That keeps the full list visible on return, but frequent users must apply the filter again.

**Author** — Reset it. Preserve the search while filtering. Show “Nothing left” for no results.

**Santa** — Draft ready for review. The search covered open and closed issues and PRs. Nothing was filed.

> **Let readers hide finished books for this session**
>
> Readers scan finished books in the full list. Add a temporary filter without changing search text or reading status.
>
> Start with a query matching one finished and one unfinished book. Turn the filter on. Only the unfinished match remains. Turn it off. Both return. A query matching only finished books shows “Nothing left” with the filter on.
>
> Reopen the library and verify the filter is off. Return the observed states and unchanged reading statuses with the implementation.

## Separate outcomes

> /wish Fix the profile typo and add the library filter from the interview.

**Proposed split** — The label and filter can ship independently. Preview 1 covers only the button and its action. Preview 2 covers the filter, query and reset. Show both full previews as above, with the verified destination and visibility. Approval for preview 1 covers only the label. If the tracker has changed, refresh the search. A new matching PR puts that preview on hold.

## Unclear outcome

> /wish Make search better.

**Draft — not ready.** No success condition is known. What should a user be able to find that they cannot find today?

If repository access is also missing, state that search coverage remains unknown. Do not invent a latency target or ask another round of express questions.
