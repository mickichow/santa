# Browser proof and bounded repairs

Use a journey when a wish changes a small, static HTML interaction. Start with one visible result, something that must stay true and a check that distinguishes a plausible wrong solution. For instance, raising the maximum group size from six to eight should let a visitor enter eight. A maximum of nine would also satisfy that test. Try nine and require rejection.

## Set up an offline journey

Use a reviewed Santa runtime, Node, an operator-controlled Playwright package with its matching Chromium build already installed and a host that supports Chromium sandboxing. Keep tools and specifications outside the project. Use a disposable account without live credentials. Review all inputs first. No dependencies are fetched by the generator. Pin the runtime, Node, Playwright and browser outside the checkout. Santa hashes generated executables during setup. It does not attest to their transitive dependencies.

For a file called index.html containing `<input id="size" type="number" max="6">`, save this owner-authored JSON in a private file.

```json
{
  "file": "index.html",
  "steps": [
    ["proof", "size", "fill", "8", "8"],
    ["outcome", "size", "valid", "false", "true"],
    ["proof", "size", "fill", "9", "9"],
    ["preserve", "size", "valid", "false", "false"],
    ["proof", "size", "value", "9", "9"]
  ]
}
```

Each row gives a criterion, element ID, operation, baseline and expected result as strings. Use `click` with two empty strings or `fill` with two identical synthetic values. Other operations observe `text`, `value`, `checked`, `visible`, `enabled`, `focus`, `hash` or `valid`. Include at least one observation for each of outcome, preserve and proof. Use short outputs. A missing element or mismatched baseline leaves a gap.

Set `project` to the absolute checkout path, `spec` to the JSON file, `kit` to a new directory and `playwright` to the absolute installed Playwright package directory. Run from Santa.

```sh
node runtime/journey.cjs "$spec" "$kit" "$playwright"
python3 -B -m runtime sleigh-ride "$project" --journey "$kit" \
  --allow-work isolated_fix 2 --watch --repair-once
```

Review the preview and repeat that exact setup with `--apply CODE` only after approval. Use the reported WISHLIST.md. For example, append `- Allow groups of up to 8 instead of 6. Keep 9 invalid.` The planner can still park a wish outside the authorized kind or scope. When changing setup options use a fresh `--home` outside the checkout. The journey is scoped to the approved change. A different change needs matching evidence.

The generated check restricts the **whole document**, including unedited markup. Use a simple HTML page up to 65,536 characters with unique element IDs. Native controls inside inert forms, internal fragment links, an HTML doctype and a UTF-8 charset declaration are supported. Other metadata, form submission, images and arbitrary markup may require a custom probe. See the [tag and operation checks](../runtime/journey.cjs). The independent probe reads committed snapshots, runs both sequences in fresh, offline browser contexts and records actions and values. The reviewer compares these observations with the wish and the actual diff. No application JavaScript, styles, external resources, authentication, persistent sessions or service writes. Use the [application path](application-hosting.md) or an isolated custom probe for richer behavior. A journey stops at local independent review. An authorized host pipeline is a separate choice.

## Optional controls

- `--rules "Keep the notice visible"` supplies owner decisions to planning, implementation and review. Use non-sensitive text. Rules and observations can reach configured model services.
- Repeat `--context-file docs/DECISIONS.md` for up to eight approved read-only references. Put required decisions in `--rules` as well. The extra Workshop session sees their names and requests at most three. The host checks committed content hashes and the combined 32-file, 256 KiB budget. Each reference is limited to 16 KiB. No new edit rights. Custom authors must support the selection request with an `available` list and return `{"paths":[]}` or a subset. Changed references require a new preview.
- `--repair-once` permits one new local candidate after a direct failed check on the first attempt. Only isolated, reversible low-risk work with a matching standing grant and no published PR qualifies. The host retains the failed revision, shares up to three failed observations and the prior snapshot, rechecks authority and requires a different candidate and fresh verification. Keep probe outputs safe to share with the author. A missing observation, stale revision, mere reviewer objection or another failure stops automatic correction. No delivery retry, budget reset or approval change. Raw boards opt in at `init`.
- Repeat `--specialist automation` for named risk categories from [the risk rules](../runtime/rules.py). A matching task gets a second fresh assessment of the same evidence, without seeing the first verdict. Both assessments must be complete and positive to verify. This is a separate session on the configured model. It cannot grant high-risk permission or substitute for required human review.
- Elf Check lists repeated failed or unavailable check IDs across wishes in `recurring`. Inspect the underlying evidence before adopting a regression test or revising the project's decisions. IDs may be reused across tasks. No automatic edits to permissions, guidance or checks.

Standing approvals remain scoped. The risk rules include selected Danish and English terms and cannot understand every language or intent. Verify sensitive changes separately. See the [pilot](../evals/pilot/README.md) for what was measured.
