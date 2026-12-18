"""Start with a text wish and an empty board. The delivery target is a temporary local site."""

import argparse
import json
import sys

from .flow import run
from .review_demo import AUTHOR, CHECK, PAGE, PROBE, REVIEWER
from .rudolph_demo import sandbox
from .workshop_demo import executable


PLANNER = '''
import json, sys
task = json.load(sys.stdin)
if task["title"] == "Improve the page" and not task["answers"]:
    choice = dict(op="ask", question="Which visible change should a reader see?")
else:
    choice = dict(op="plan", kind="copy", files=["index.html"], effects=[], depends_on=[],
                  isolated=True, reversible=True, outcome="Correct Hlep to Help",
                  preserve="Keep the #help destination", proof="Confirm only the link label changed")
print(json.dumps(dict(decision=choice)))
'''

WISH = "W1 | Change Hlep to Help in the link text only. Preserve the #help destination.\n"


def configure(settings, send, folder, *, codex=None, model=None, browser=None, wishes=WISH):
    from datetime import datetime, timedelta, timezone

    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    send("owner", "grant", id="demo-copy", project="demo/atlas", requester="editor", scope="index.html",
         kind="copy", actions=["work", "merge", "deploy", "rollback"],
         until=expiry.strftime("%Y-%m-%dT%H:%M:%SZ"))
    wishlist = folder / "wishes.txt"
    wishlist.write_text(wishes)
    data = dict(project="demo/atlas", branch="main", environment="sandbox", requester="editor",
                board=str(settings["board"]), repo=str(settings["repo"]), wishlist=str(wishlist),
                files=["index.html"], check=executable(folder, "check-label", CHECK),
                probe=browser or executable(folder, "test-page", "baseline = " + repr(PAGE) + "\n" + PROBE),
                driver=settings["driver"], live_probe=settings["probe"])
    if codex:
        data.update(codex=codex, rules="The label on this static page is isolated copy. "
                    + ("Check navigation to #help with a click in Chromium." if browser else
                       "Compare the markup directly. The only allowed difference is the label."))
        if model:
            data["model"] = model
    else:
        data.update(planner=executable(folder, "planner", PLANNER),
                    author=executable(folder, "author", "broken = False\n" + AUTHOR),
                    reviewer=executable(folder, "reviewer", REVIEWER))
    filename = folder / "runner.json"
    filename.write_text(json.dumps(data))
    return filename


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", help="Opt into real planning, coding and review sessions")
    parser.add_argument("--model")
    parser.add_argument("--browser", help="Absolute path of the optional Chromium demo probe")
    parser.add_argument("--fault", action="store_true", help="Break the link at deployment")
    args = parser.parse_args()
    with sandbox(args.fault, empty=True) as (settings, send, folder):
        profile = configure(settings, send, folder, codex=args.codex, model=args.model, browser=args.browser)
        for event in run(profile, execute=True, delivery="sandbox"):
            print(json.dumps(event), flush=True)
        print((settings["board"] / "status.txt").read_text())
        task = send("owner", "show", id="W1")
        return int(task["status"] != ("rolled_back" if args.fault else "live"))


if __name__ == "__main__":
    sys.exit(main())
