"""One private wish list, ten isolated pages and one uninterrupted controller invocation."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from runtime.sleigh import journey_rules
from runtime.workshop_demo import executable, prepare
from .cases import CASES, fixture
from .run import COUNT, ROOT, counts

ROUTE = """
import json,subprocess,sys
data=json.load(sys.stdin)
if data.get("op") == "catalog":
    name=data["issue"]["title"].partition(" ")[0]
else:
    name,=data["before"]
program=routes[name]
subprocess.run([program],input=json.dumps(data).encode(),check=True)
"""


def cli(*args):
    return json.loads(subprocess.check_output([sys.executable, "-B", "-m", "runtime", *args], cwd=ROOT))


def batch(opts, folder):
    config, git, _ = prepare(folder, empty=True)
    home = folder / "private"
    program = executable(
        folder,
        "model",
        "binary = " + repr(str(opts.codex)) + "\nlog = " + repr(str(folder / "usage")) + "\n" + COUNT,
    )
    routes = {"check": {}, "probe": {}}
    wishes = []
    rules = [
        "Static guide. Each request changes only its named page. All pages are independent. "
        "Repair existing controls as isolated_fix. No scripts or styles. Use the named journey."
    ]
    args = [
        "sleigh-ride",
        config["repo"],
        "--home",
        home,
        "--codex",
        program,
        "--model",
        opts.model,
        "--allow-work",
        "copy",
        "1",
        "--allow-work",
        "isolated_fix",
        "1",
        "--allow-work",
        "layout",
        "1",
        "--repair-once",
    ]
    for case in CASES:
        key, wish, page, _, spec = fixture(case)
        name = spec["file"] = key + ".html"
        (config["repo"] / name).write_text(page)
        git("add", name)
        args.extend(["--file", name])
        wishes.append("- " + name + " " + wish)
        file = folder / (key + ".json")
        file.write_text(json.dumps(spec))
        kit = folder / key
        subprocess.run(["node", ROOT / "runtime/journey.cjs", file, kit, opts.playwright], check=True)
        for role in routes:
            routes[role][name] = str(kit / role)
        rules.append(name + " " + journey_rules(kit)[1])
    git(
        "-c",
        "user.name=Demo",
        "-c",
        "user.email=demo",
        "-c",
        "commit.gpgSign=false",
        "commit",
        "-qm",
        "Guide",
    )
    base = git("rev-parse", "HEAD")
    args.extend(["--rules", "\n".join(rules)])
    for role, mapping in routes.items():
        args.extend(
            ["--" + role, executable(folder, "route-" + role, "routes=" + repr(mapping) + "\n" + ROUTE)]
        )
    preview = cli(*args)
    assert preview["status"] == "preview"
    cli(*args, "--apply", preview["approval"])
    (home / "WISHLIST.md").write_text("\n".join(wishes) + "\n")
    proc = subprocess.Popen(
        [sys.executable, "-B", "-m", "runtime", "run", home / "runner.json", "--execute", "--steps", "50"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
    )
    with proc:
        for line in proc.stdout:
            event = json.loads(line)
            print(json.dumps({k: event[k] for k in ("stage", "id", "status") if k in event}), flush=True)
    assert git("rev-parse", "HEAD") == base
    state = cli("elf-check", home)
    print(
        json.dumps(
            dict(
                model=opts.model,
                result=state["tasks"],
                exit_code=proc.returncode,
                original_unchanged=True,
                **counts(folder),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--playwright", required=True, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as name:
        batch(args, Path(name).resolve())
