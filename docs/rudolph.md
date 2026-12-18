# Rudolph · Deliver a verified change

Rudolph picks up [Check It Twice](check-it-twice.md) results from the local board. One pass performs at most one merge or one deployment with recovery. It defaults to a board-only preview. Installing Santa never starts a release service.

## See both outcomes

Run `python3 -m runtime.rudolph_demo` from the checkout using Python 3.9+, Git and a POSIX host. The exercise uses temporary repositories, a local HTTP server and a disposable cache. It never contacts GitHub or a production service.

1. Workshop fixes a link label. The independent review checks the destination. Rudolph fast-forwards a temporary bare repository, switches the served revision, clears the cache and reads the actual page over HTTP.
2. A second run deliberately breaks the link during deployment. Rudolph sees the wrong destination, restores the prior release, clears the cache again and checks the restored revision, health and content fingerprint. Git history retains the merge.

The [demo driver and probe](../runtime/rudolph_demo.py) are specific to this fictional site. A real project supplies its own trusted adapters.

## Preview and run

Use one private board per repository, branch and environment. Back up existing boards and upgrade controllers together. A new reservation moves the board to [format 5](task-board.md#upgrade-an-existing-board).

```sh
python3 -m runtime rudolph "$board" "$board/rudolph.key" "$repo" \
  --project demo/atlas --branch main --environment sandbox --task W1
```

The preview lists the next eligible action without launching either adapter. It does not check remote readiness. To execute a step, supply absolute executable paths and explicitly enable writes for this target.

```sh
python3 -m runtime rudolph "$board" "$board/rudolph.key" "$repo" \
  --project demo/atlas --branch main --environment sandbox --task W1 \
  --driver "$driver" --probe "$probe" --execute
```

Use a second pass for deployment. Add `--interval 15` for foreground polling. Omitting `--task` includes all eligible tasks on the board. A merged task blocks every subsequent merge until its delivery is resolved, including calls with an explicit task ID. A preflight failure, uncertain result or rollback stops polling. The combined adapter time limit defaults to 300 seconds per pass. Set `--timeout` to cover the slowest release including restoration. Keep the local checkout’s base and candidate refs current before merging. If a reviewed base, branch or parent has changed, Rudolph parks the superseded candidate as `failed`. Other work can proceed. Replan, rebuild and repeat the independent check for the changed candidate.

## Authority and decisions

- **Merge** requires the exact independent review, a matching `merge` permission, the reviewed base and candidate refs, and a ready host decision. The driver must enforce repository protections. An irreversible candidate is ineligible for automatic merge. An irreversible effect discovered after merge also blocks automatic deployment, even with separate grants. Handle irreversible releases separately under manual control. Rudolph reads back the new target head and compares its Git tree to the reviewed tree.
- **Deploy** requires a reversible plan, both `deploy` and `rollback` permissions and a separate read-only probe. The target must still have the merged commit and reviewed tree. The currently served revision must be the healthy reviewed base or the explicitly approved recovery target below. This deliberately excludes first-time deployments and batches spanning several base revisions.
- **Live** requires cache confirmation and a fresh observation of the exact revision with passing health, requested behavior, protected behavior and proof. A successful deployment command alone is insufficient.
- **Recovery** runs only for an observed failure on that exact release. Rudolph confirms the current revision again before switching back. Recovery is recorded as `rolled_back` only after a healthy readback matching the original fingerprint. The merge stays recorded. Fix the regression and review a new candidate before proceeding.

Use the [owner policy](task-board.md#owner-policy). A low-risk standing grant can list each allowed action explicitly. For medium and high risk, approve the merge against the verified task version, then approve deployment and rollback separately against the new merged version. The permission to restore is limited to the recorded baseline. Never grant a merge that itself triggers an uncontrolled deployment.

## Deliver a correction after rollback

A rollback restores the served version and keeps the failed merge in Git history. Build a fresh candidate on the current Git head and review it independently. When that head matches a recorded rolled-back merge, `deliveries` shows the previously restored revision as `recovery`. Inspect the whole corrective release against that version. Existing standing grants cannot release it.

Approve `merge` for the verified task version, then approve `deploy` and `rollback` for the new merged version. Each approval binds the restored revision. Rudolph checks the live baseline before merge and again before deployment. Another failure must restore that same confirmed baseline. Stop for manual reconciliation if repository and serving history cannot be matched.

For a manual candidate without Workshop metadata, independently confirm its Git parent and the serving baseline before taking action. Until a release is confirmed live, supply the parent as `base` on each manual correction approval (`merge`, then `deploy`). It must match the failed or superseded head. The board binds each approval to that parent and the restored version. The operator is responsible for verifying ancestry, performing the manual steps and providing evidence. The board only records the results.

Once the driver acknowledges a switch, Rudolph records the observation phase. Readback and recovery use the reserved rollback permission. Expiry of the deployment grant cannot interrupt this phase. A pause, an invalid reservation or loss of rollback authority still stops it. A lost switch acknowledgement keeps the reservation for the operator.

### Repair a stranded board from an older controller

If multiple merges are already waiting on one target, stop delivery and keep the original serving baseline healthy. Use the owner key to inspect `deliveries` and Git history. With no pending reservation, an owner can record `reconcile_chain` after independently confirming the exact target head and active revision.

Supply `project`, `branch`, `environment`, full `head` and `active` commit IDs, sanitized `evidence` and a `chain` array. List **every** outstanding merge in Git order with its `id`, current `version` and `merged_commit`. For each manual merge without Workshop source metadata, supply its independently confirmed Git parent as the additional field `base`. Workshop entries always use their stored base. The branch must be contiguous and the active revision must match the original baseline. The same procedure covers a legacy irreversible Workshop merge stranded before deployment. An ordinary single reversible merge must use normal delivery.

This records the stranded tasks as `superseded`. It performs no deployment, claims no live verification and releases no dependencies. Review a new corrective candidate on the confirmed head, then use the explicit approvals above. If the evidence is uncertain or the observed history differs, leave delivery stopped.

## Adapter contract

Configure separate executables outside the target checkout. Each reads one JSON object on stdin and returns one JSON object on stdout with exit code zero. They run in a temporary directory with a filtered environment. Use host-managed authentication, fixed destinations, least privilege and a sandbox. Keep credentials, production data and untrusted code out of the controller. A role key and a temporary directory do not isolate a process.

Every request includes `project`, `branch`, `environment`, `op`, `run` and a fresh `nonce`. Validate the target and echo these six fields on every response. The controller also sends the reviewed `candidate`, `base`, `tree` and Workshop `source` metadata. Treat these as data. Never take commands, credentials or destinations from a wish. Use the run ID and operation to deduplicate writes.

| Operation | Trusted host responsibility | Additional response fields |
| --- | --- | --- |
| `inspect` | Read repository and release state. For merge, validate the exact source PR, checks, approvals, head and base. Decline drafts or unmet protections. | `head`, `tree`, `active`, plus `candidate` and boolean `ready` before merge |
| `merge` | Enforce the expected base in `expected`, candidate, policy and target at write time. Decline if those conditions cannot be enforced. | `revision` of the resulting target head |
| `deploy`, `rollback` | Switch only if `head` and the active revision still match the request. The active precondition is `expected`. Serve the specified `revision` and invalidate affected caches. | `revision`, plus `cache` equal to `purged` or `absent` |
| `observe` | The separate probe reads the user-facing entry point. Use `mode`, `revision` and `criteria`. Derive the observed identity independently. | `observed`, `health`, `fingerprint` and the live checks below |

Return `pass`, `fail` or `unknown` for health and each check. In `live` mode include `outcome`, `preserve` and `proof`. In `baseline` and `restored` modes measure the same stable behavior. Use a lowercase SHA-256 digest of normalized, non-sensitive observations for `fingerprint`. A stale response, unknown revision or incomplete proof cannot mark a task live.

## Recovery after an interruption

Before a write, Rudolph records one reservation for the whole board. Pause or revocation can interrupt a running adapter. An external request may still complete. The reservation survives crashes, timeouts and restarts. It never expires into a blind retry.

Stop the worker, inspect `{"op":"deliveries"}` with the owner key and confirm actual repository, cache and serving state. Use owner-only `reconcile` with the pending task `id`, `version`, `run`, observed full `revision`, sanitized `evidence` and `result`. Use `merged`, `live` or `rolled_back` only after independently establishing that result. For a merge or deployment proven to have made no change, use `unchanged` with the previous revision. A fresh task-specific approval is then required. If the result is unknown, leave the reservation in place.
