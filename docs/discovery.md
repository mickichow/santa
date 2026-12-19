# Explore an unfamiliar project

Start with a wish and a complete, trusted local GitHub checkout. The explorer reads committed Git blobs. It cannot run project scripts, edit files, start an agent with shell access or authorize delivery. Work on one wish at a time. Use the [full Santa checkout](../README.md#install-or-update) outside the target.

## See what the model would receive

Set `project` to the checkout root and `codex` to the absolute path of a trusted, authenticated Codex CLI. Add `--branch NAME` throughout if the local branch differs from the remote default. The branch must exist locally.

```sh
wish='Let the label helper capitalize only on request.'
python3 -B -m runtime sleigh-ride "$project" --codex "$codex" --explore "$wish"
```

This first step is local. Inspect the revision, model and candidate paths. Review their contents before authorizing any disclosure. Narrow the search with repeated `--root` paths, for example `--root src/catalog --root tests/catalog`. Include the relevant test tree. Use the same options on the next call.

The host scores common source and test formats by matches in paths and text. It shortlists up to 40 implementation files, 40 test files and four project guides. `outside_shortlist` counts eligible files beyond those limits. No uncommitted changes, symlinks, submodules, binaries, hidden paths or generated dependency trees are needed. The filters skip some sensitive names and secret patterns. They can miss private data or omit relevant files. Use a sanitized copy if necessary. Search is bounded to 50,000 entries and 32 MiB of eligible source. Selected files must fit the 256 KiB runtime limit.

## Ask for a proposal

Only after sharing approval, set `share` to the preview code. Store the result in a new private directory outside the project. This consumes model quota.

```sh
umask 077
private=$(mktemp -d)
python3 -B -m runtime sleigh-ride "$project" --codex "$codex" --explore "$wish" \
  --share "$share" > "$private/proposal.json"
cat "$private/proposal.json"
```

Codex first sees the wish, paths and short excerpts. A fresh session gets the wish, up to four selected implementation files and four existing test files, plus short project-guide excerpts. Both sessions use the tool-free adapter. Treat each output as untrusted. If Santa asks for clarification, refine the wish and start again.

Review the selection reason, proposed behavior, concrete example and behavior to preserve. Read the actual test code where provided. A useful approval sounds like “Use the proposed label helper. Check that opting in returns MILK and the default still returns milk. Run only the listed local checks.” The operator must also approve the exact scope, environment and duration shown at setup. A code is a fingerprint of a preview. Possessing it does not imply consent.

## Prepare a single local workspace

For a compatible pure-Python project on macOS, set `python` to an absolute path inside a separate, trusted virtual environment with pytest and any trusted dependencies installed. No packages are installed by Santa. The interpreter, its environment and the complete project must be safe to use in a disposable test environment. Keep credentials and unrelated data out.

```sh
home="$private/workspace"
python3 -B -m runtime sleigh-ride "$project" --home "$home" --codex "$codex" \
  --proposal "$private/proposal.json" --pytest-python "$python" --allow-work feature 1
```

This previews one hour of local feature work. Omit the grant for manual authorization. Use a matching approved kind for a fix. Inspect the exact preview. Once approved, repeat the same command with `--apply CODE` appended. Santa copies the wish into a dedicated list. The proposal and all test choices are pinned before Workshop runs.

```sh
python3 -B -m runtime run "$home/runner.json" --execute
python3 -B -m runtime elf-check "$home"
```

The existing tests remain read-only. The runner constructs a temporary tree of eligible Python files and a separate proposed module. The original implementation must pass the selected existing tests and `test_control`, while failing `test_change`. The candidate must pass all three with identical test IDs. Check It Twice repeats these observations against the committed candidate and assesses the evidence in a fresh session. A green test can still miss the wish. The generated test module is private and is not added to the project.

The macOS runner disables automatic pytest plugin loading and uses an empty pytest configuration. Project imports occur after OS restrictions on file access, network and child processes are active. This is limited defense for trusted, disposable projects. It cannot make arbitrary model or project code safe. A virtual environment is not a security boundary. Missing data files, unusual layouts, native services, custom plugins and unsupported platforms may require an [external check](workshop.md) and [independent probe](check-it-twice.md). Supply `--check "$check" --probe "$probe"` in place of `--pytest-python`. Confirm that those trusted programs exercise the proposed cases. Discovery never turns a suggested command into shell execution.

This workspace stops at review. Use a fresh proposal for a different wish, an answered question that changes requirements, a changed base or a revised proof. For repeated work on a pre-approved scope, use [ordinary Sleigh Ride](sleigh-ride.md). See the [paired experiment](../evals/discovery/README.md) for what has been measured.
