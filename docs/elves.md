# Elves

Elves is the local dispatcher for Santa’s [task board](task-board.md). It watches wishes already on that board. It never interprets wish text as a command, grants permission, starts model sessions, writes code, posts to GitHub or deploys.

Run `python3 -m runtime.elves_demo` from the repository root for a temporary simulation. Two Workshop slots take a high-priority heading and an unrelated footer. Another heading waits on the same area, an index waits on a dependency and an access change waits on its owner. A synthetic candidate goes to the reviewer.

## Start with a private board

Use Python 3.9+ and a trusted controller on one machine. In this POSIX shell example all credentials stay in a private temporary directory. For longer use, keep the board outside the checkout in a protected persistent directory. An existing board can skip initialization.

```sh
board="$(mktemp -d)/board"
python3 -m runtime init "$board" demo/atlas
python3 -m runtime enroll "$board" "$board/owner.key" elves router
python3 -m runtime enroll "$board" "$board/owner.key" santa intake
python3 -m runtime enroll "$board" "$board/owner.key" workshop north
python3 -m runtime enroll "$board" "$board/owner.key" workshop south
python3 -m runtime enroll "$board" "$board/owner.key" reviewer check
```

Each enrollment creates a distinct `member-NAME.key`. A slot is one named recipient. Enroll only the roles your controller can serve. Use a different name for each slot. A role key authenticates a service, not an independent person. Keep reviewer and implementer isolated. Never give an untrusted agent the directory or a shell with access to it.

**Existing boards** · Back up the stopped board first. First enrollment or a plan with named areas advances the storage format to version 2. Earlier controllers refuse it. A role with named workers now requires tickets for its scheduled transitions, even after its last worker retires. Manual tasks already working can still be submitted with the original Workshop credential. An owner may still plan manually. Installing the code alone does not enroll anyone.

## Add a wish and run one pass

```sh
python3 -m runtime call "$board" "$board/wish.key" \
  '{"op":"add","id":"W1","title":"Correct the Help heading","requester":"editor","priority":2}'
router="$board/member-router.key"
python3 -m runtime watch "$board" "$router" --dry-run --once
python3 -m runtime watch "$board" "$router" --once
python3 -m runtime call "$board" "$board/member-intake.key" '{"op":"inbox"}'
```

The preview has no new ticket. The committed pass creates a durable offer. Each recipient reads its own inbox. Copy the exact `id`, `version` and `ticket` from the offer into the matching response. This example assumes a new board with a single wish.

```sh
python3 -m runtime call "$board" "$board/member-intake.key" \
  '{"op":"plan","id":"W1","version":1,"ticket":1,"kind":"copy","files":["docs/help.md"],"areas":["header"],"effects":[],"isolated":true,"reversible":true,"outcome":"Change Hlep to Help","preserve":"Keep the link","proof":"Inspect the heading and link","depends_on":[]}'
python3 -m runtime watch "$board" "$router" --once
```

W1 waits on `approval:work`. Only the owner can issue an [applicable grant](task-board.md#owner-policy). The next poll after approval will offer the task to an idle Workshop slot. Read the slot’s inbox and use its current ticket to claim work before making any change. An offer alone never authorizes implementation.

Run a [Workshop worker](workshop.md#run-a-worker) for each coding slot you want to serve. It reads the offer and claims the ticket itself. Leave manual claims to manual workers.

A [review worker](check-it-twice.md#run-a-reviewer) consumes Workshop candidates. Evidence gaps wait for owner retry. Other wishes can continue.

## Keep watching

```sh
python3 -m runtime watch "$board" "$router" --interval 10
```

This foreground process polls every ten seconds by default. It prints one JSON line initially and when the queue changes. Use `--ticks 3` for a bounded run, `--once` for one pass, or `--dry-run` for a preview. Stop with Ctrl+C. Restarting reads persisted offers. If the machine sleeps or the process stops, polling stops. No service is installed.

## How assignment works

| Task state | Destination | What the recipient does |
| --- | --- | --- |
| `new` | Santa | Use the ticket to `plan` or `ask`. An answer returns the task to planning. |
| `ready` | Workshop | Use the ticket to `claim`. Only that worker may `submit` the resulting working version. |
| `review` | Reviewer | Use [Check It Twice](check-it-twice.md) for Workshop commits. Review manual candidates with the ticket and independent evidence. |
| Waiting, failed or blocked | No automatic retry of started work | Resolve the reason, then let the next poll reassess. |
| Verified or merged | Outside Elves | Delivery permissions and actual external evidence remain separate. |

- A lower number has higher priority. Default is 3. Equal priorities follow original intake order. Elves rotates among idle members of each role. An urgent arrival does not interrupt an existing offer.
- Every prerequisite must be merged or live. High risk always needs a version-specific owner approval for work. Expiration, revocation, pausing and changed plans invalidate outstanding offers. Acceptance rechecks the board rules in the same transaction.
- Each worker gets at most one assignment. Pending Workshop tickets reserve the plan’s files and optional areas. A matching file or area blocks a second assignment through implementation, review and verification. File and area comparisons ignore case.
- Offers expire after five minutes by default, or earlier when their grant expires. A late reply cannot consume a replacement ticket. Expiry reopens the slot without counting an implementation attempt. Once claimed, work stays locked until a real transition. If a worker crashes, stop it before using the owner’s `reset` command.
- `offers` is the current snapshot. `created` lists new offers on a committed pass. `waiting` gives the task ID, priority, risk and reasons such as `at_capacity:workshop`, `dependency:W1` or `reserved:W2`. Consumers should use their inbox and ticket, never replay a log line as a new task.

## Controller commands

Use `python3 -m runtime call BOARD KEY_FILE` with a JSON command on stdin. The original [task fields and evidence requirements](task-board.md#host-contract) still apply.

| Credential | Example command |
| --- | --- |
| Elves or owner | `{"op":"queue"}` previews current and proposed assignments. |
| Elves | `{"op":"dispatch"}` performs one atomic pass. |
| Named worker | `{"op":"inbox"}` returns the pending offer or active work. |
| Named Workshop worker | `{"op":"claim","id":"W1","version":2,"ticket":2}` uses actual inbox values. |
| Owner | `{"op":"prioritize","id":"W1","version":2,"priority":1}` changes pending priority and invalidates the old version and its single-use approval. |
| Owner | `{"op":"set_lease","seconds":120}` sets future offers to 1–86400 seconds. |
| Owner | `{"op":"retire","name":"south"}` revokes an idle worker and releases pending offers. Use a fresh name for a replacement. |
| Owner | `{"op":"pause"}` drops pending tickets. `{"op":"resume"}` permits new assignments. Neither command kills external processes. |

Multiple watchers can share one local SQLite board. A poll serializes selection and reservation, and an unchanged queue writes no new dispatch event. Keep the controller responsible for verifying identity, isolating worker access, enforcing actual permissions and handling process failures.
