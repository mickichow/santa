"""A candidate can fix the visible label and still break the link."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .review import review
from .workshop import work
from .workshop_demo import executable, prepare


PAGE = '<a href="#help">Hlep</a><section id="help">Guide</section>\n'

AUTHOR = '''
import json, sys
page = json.load(sys.stdin)["before"]["index.html"].replace("Hlep", "Help")
if broken:
    page = page.replace("#help", "#home")
print(json.dumps(dict(edits=[dict(path="index.html", content=page)], effects=[])))
'''

# Intentionally narrow. Both candidates pass Workshop's own label check.
CHECK = '''
import json, sys
if ">Help<" not in json.load(sys.stdin)["after"]["index.html"]:
    sys.exit(1)
print(json.dumps(dict(effects=[])))
'''

REVIEWER = '''
import json, sys
request = json.load(sys.stdin)
if request["op"] == "select":
    print(json.dumps(dict(extra=["target"])))
else:
    result = {}
    for case in request["cases"]:
        key = case["criterion"]
        if result.get(key) != "failed":
            observation = case["observation"]
            mismatch = observation.endswith(("(no)", "-> #home", "exists false"))
            result[key] = "failed" if mismatch else "verified"
    print(json.dumps(result))
'''

PROBE = '''
import json, sys
data = json.load(sys.stdin)
if data["op"] == "catalog":
    tests = [("label", "outcome", "Read link text"),
             ("link", "preserve", "Compare href to baseline"),
             ("page", "proof", "Compare both documents for a label-only change"),
             ("target", "preserve", "Check the destination exists")]
    print(json.dumps(dict(cases=[dict(id=k, criterion=c, description=d, required=k!="target")
                                 for k,c,d in tests])))
else:
    before = data["before"]["index.html"]
    after = data["after"]["index.html"]
    assert before == baseline
    known = baseline.replace("Hlep", "Help")
    checks = {"label": (">Help<" in after, "Label is Help"),
              "link": ('href="#help"' in after, "Link retains #help"),
              "page": (after == known, "Only the label changed"),
              "target": ('id="help"' in after and '#help' in after, "Target resolves")}
    rows = {k:dict(status="verified" if passed else "failed",
                   observation=description + (" (yes)" if passed else " (no)"))
            for k,(passed,description) in checks.items() if k in data["ids"]}
    print(json.dumps(dict(candidate=data["candidate"], run=data["run"], observations=rows)))
'''


def setup(folder, broken=False, browser=None, author=None, model=None):
    proof = ("Click the link in Chromium and confirm navigation to #help" if browser else
             "Compare the markup to confirm only the label changed")
    fixture = dict(path="index.html", content=PAGE, title="Correct the Help link",
                   outcome="Change Hlep to Help", preserve="Keep the #help destination", proof=proof)
    args, git, send = prepare(folder, fixture=fixture)
    args.update(program=executable(folder, "author", "broken = " + repr(broken) + "\n" + AUTHOR),
                check=executable(folder, "label", CHECK))
    if author and not broken:
        args.update(codex=True, program=author, model=model)
    built = work(**args)
    if built["status"] != "review":
        raise RuntimeError("The synthetic handoff did not reach review")
    send("member-router", "dispatch")
    settings = dict(board=args["board"], repo=args["repo"], project=args["project"],
                    token=(args["board"] / "member-check.key").read_text().strip(),
                    program=executable(folder, "reviewer", REVIEWER),
                    probe=browser or executable(folder, "probe", "baseline = " + repr(PAGE) + "\n" + PROBE))
    return settings, git, send


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", help="Opt into fresh model sessions on synthetic data")
    parser.add_argument("--model")
    parser.add_argument("--real-author", action="store_true", help="Also use Codex to build the good case")
    parser.add_argument("--browser", help="Absolute path to the optional browser probe")
    args = parser.parse_args()
    if args.real_author and not args.codex:
        parser.error("--real-author needs --codex")
    passed = True
    for broken in (False, True):
        with TemporaryDirectory() as tmp:
            options, _, _ = setup(Path(tmp).resolve(), broken, args.browser,
                                  args.codex if args.real_author else None, args.model)
            if args.codex:
                options.update(codex=True, program=args.codex, model=args.model)
            result = review(**options)
            print(json.dumps(result), flush=True)
            passed &= result["status"] == ("failed" if broken else "verified")
    return int(not passed)


if __name__ == "__main__":
    sys.exit(main())
