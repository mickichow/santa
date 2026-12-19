"""Build a single-parent candidate without checking out or running project code."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .rules import Invalid, require


LIMIT = 256 * 1024


class Candidate:
    def __init__(self, repo, project, branch):
        self.repo = Path(repo).resolve(strict=True)
        self.project = project
        self.branch = branch
        self.base_ref = "refs/heads/" + branch
        self.url = "https://github.com/" + project + ".git"
        require(self.git("rev-parse", "--show-toplevel") == str(self.repo), "Use the checkout root")
        origin = self.git("config", "--get", "remote.origin.url")
        require(origin in (self.url, self.url[:-4], "git@github.com:" + project + ".git",
                           "git@github.com:" + project), "Wrong project origin")
        require(not branch.startswith("workshop/"), "Reserve workshop/ for new branches")
        self.git("check-ref-format", self.base_ref)
        self.base = self.git("rev-parse", "--verify", self.base_ref + "^{commit}")
        self.modes = {}

    def git(self, *args, data=b"", index=None, raw=False, remote=False):
        env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_LITERAL_PATHSPECS="1",
                   GIT_AUTHOR_NAME="Santa Workshop", GIT_COMMITTER_NAME="Santa Workshop",
                   GIT_AUTHOR_EMAIL="workshop@example.invalid", GIT_COMMITTER_EMAIL="workshop@example.invalid")
        env["GIT_NO_LAZY_FETCH"] = "1"
        if not remote:
            env["GIT_ALLOW_PROTOCOL"] = ""
        if index:
            env["GIT_INDEX_FILE"] = str(index)
        if remote:
            settings = self.git("config", "--name-only", "--list").lower().splitlines()
            require(not any(k.startswith("url.") and k.endswith((".insteadof", ".pushinsteadof"))
                            for k in settings), "Unexpected Git URL rewrite")
            env.update({k: os.environ[k] for k in ("HOME", "GH_CONFIG_DIR", "GH_TOKEN") if k in os.environ})
        try:
            result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c",
                                     "core.fsmonitor=false", *args], input=data, capture_output=True,
                                    env=env, cwd=self.repo, timeout=60, check=True)
        except (subprocess.SubprocessError, OSError):
            raise Invalid("Git operation failed: " + args[0]) from None
        return result.stdout if raw else result.stdout.decode().strip()

    def read(self, files, parents, *, revision=None):
        for commit in parents.values():
            require(commit, "Missing prerequisite commit")
            self.git("merge-base", "--is-ancestor", commit, self.base)
        require(0 < len(files) <= 32 and len({f.casefold() for f in files}) == len(files),
                "Use at most 32 distinct files")
        before = {}
        remaining = LIMIT
        for path in files:
            parts = path.split("/")
            require(not any(p.casefold() in {".git", ".github", ".gitmodules", ".gitattributes",
                                             ".gitconfig", ".gitlab-ci.yml"} or
                            p.lower().startswith(".env") or p.lower().endswith((".key", ".pem"))
                            for p in parts), "Protected path")
            for i in range(1, len(parts) + 1):
                prefix = "/".join(parts[:i])
                entry = self.git("ls-tree", "-z", revision or self.base, "--", prefix, raw=True)
                if not entry:
                    before[path] = None
                    break
                mode, kind, oid = entry.partition(b"\t")[0].decode().split()
                if i < len(parts):
                    require(kind == "tree", "Non-directory parent")
                    continue
                require(mode in ("100644", "100755"), "Only regular files are supported")
                remaining -= int(self.git("cat-file", "-s", oid))
                require(remaining >= 0, "Split a large task")
                blob = self.git("cat-file", "blob", oid, raw=True)
                require(b"\0" not in blob, "Binary file")
                before[path] = blob.decode("utf-8")
                self.modes[path] = mode
        return before

    def build(self, changes, branch, live):
        with TemporaryDirectory() as tmp:
            index = Path(tmp) / "index"
            self.git("read-tree", self.base, index=index)
            for path, content in changes.items():
                oid = self.git("hash-object", "-w", "--stdin", data=content.encode())
                mode = self.modes.get(path, "100644")
                self.git("update-index", "--add", "--cacheinfo", mode + "," + oid + "," + path,
                         index=index)
            tree = self.git("write-tree", index=index)
        diff = ("diff-tree", "--no-commit-id", "--no-renames", "-r", self.base, tree)
        changed = self.git(*diff, "--name-only", "-z", raw=True).decode().split("\0")[:-1]
        require(sorted(changed) == sorted(changes), "Unexpected candidate paths")
        self.git(*diff, "--check")
        live()
        commit = self.git("commit-tree", tree, "-p", self.base, "-m", "Workshop " + branch)
        commands = f"verify {self.base_ref} {self.base}\ncreate refs/heads/{branch} {commit}\n"
        self.git("update-ref", "--stdin", data=commands.encode())
        return commit
