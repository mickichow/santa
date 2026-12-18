"""Optional draft PR creation by the trusted host only. Never repeat an uncertain write."""

import json
import os
import subprocess

from .rules import Invalid, require


def github(project, endpoint, data=None):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "GH_CONFIG_DIR", "GH_TOKEN") if k in os.environ}
    args = ["gh", "api", "--hostname", "github.com", "repos/" + project + ("/" + endpoint if endpoint else "")]
    if data:
        args += ["--method", "POST", "--input", "-"]
    try:
        result = subprocess.run(args, input=json.dumps(data).encode() if data else b"",
                                env=env, timeout=60, capture_output=True, check=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Invalid("GitHub request failed") from None


def publish(source, branch, candidate, live):
    project, base = source.project, source.branch
    require(github(project, "")["full_name"] == project, "Unexpected GitHub project")
    endpoint = "git/ref/heads/"
    require(github(project, endpoint + base)["object"]["sha"] == source.base, "Remote base moved")
    live()
    # An empty expected value requires that the new branch does not exist.
    ref = "refs/heads/" + branch
    pushed = source.git("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
               "-c", "http.followRedirects=false", "push", "--porcelain", "--no-follow-tags",
               "--force-with-lease=" + ref + ":", source.url, candidate + ":" + ref, remote=True)
    require(any(line.startswith("*\t") for line in pushed.splitlines()), "Expected a new branch")
    require(github(project, endpoint + branch)["object"]["sha"] == candidate, "Remote head moved")
    live()
    pr = github(project, "pulls", dict(head=branch, base=base, draft=True,
                                      title="Workshop " + branch,
                                      body="Candidate `" + candidate + "` awaits independent review."))
    require(pr["head"]["sha"] == candidate and pr["base"]["sha"] == source.base
            and pr["base"]["ref"] == base and pr["draft"] is True
            and pr["head"]["repo"]["full_name"] == project == pr["base"]["repo"]["full_name"]
            and pr["head"]["ref"] == branch and type(pr["number"]) is int,
            "Inspect GitHub before proceeding")
    return pr["number"]
