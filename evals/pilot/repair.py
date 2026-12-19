"""Inject one bad committed candidate, then let live Codex sessions review and repair it."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime.workshop_demo import executable, prepare
from runtime.review import review
from runtime.workshop import work
from .cases import CASES, fixture
from .run import tools, counts


def exercise(opts, folder):
    _, wish, page, fixed, spec = fixture(CASES[4])
    args, git, send = prepare(
        folder,
        repair_once=True,
        fixture=dict(
            path="index.html",
            title=wish,
            content=page,
            outcome="Raise the maximum to 8. Reject 9.",
            preserve="Keep heading and Free entry notice",
            proof="In Chromium fill 8 and 9 and check validity before and after. Compare markup.",
        ),
    )
    program, check, probe = tools(folder, opts, spec)
    bad = fixed.replace('max="8"', 'max="9"')
    edit = dict(edits=[dict(path="index.html", content=bad)], effects=[])
    args.update(check=check, program=executable(folder, "seed", "print(" + repr(json.dumps(edit)) + ")"))
    first = work(**args)
    assert first["status"] == "review"
    reviewer = dict(
        board=args["board"],
        token=(args["board"] / "member-check.key").read_text().strip(),
        repo=args["repo"],
        project=args["project"],
        program=program,
        probe=probe,
        codex=True,
        model=opts.model,
    )
    send("member-router", "dispatch")
    result = review(**reviewer)
    record = dict(model=opts.model, first=result["status"], criteria=result["report"]["criteria"])
    if result["status"] == "ready":
        send("member-router", "dispatch")
        args.update(program=program, codex=True, model=opts.model)
        fresh = work(**args)
        if fresh["status"] == "review":
            assert fresh["candidate"] != first["candidate"]
            send("member-router", "dispatch")
            second = review(**reviewer)
            record.update(
                second=second["status"],
                new_criteria=second["report"]["criteria"],
                exact=git("show", fresh["candidate"] + ":index.html") == fixed.strip(),
            )
    return dict(record, **counts(folder))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--playwright", required=True, type=Path)
    with TemporaryDirectory() as name:
        print(json.dumps(exercise(parser.parse_args(), Path(name).resolve())))
