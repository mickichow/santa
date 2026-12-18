"""A short, local demonstration. All identities and evidence are synthetic."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .board import apply, init


def demo(directory):
    project = "demo/atlas"
    init(directory, project)
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def send(role, op, **args):
        key = (directory / (role + ".key")).read_text().strip()
        item = apply(directory, key, dict(op=op, **args))
        if "decision" in item:
            d = item["decision"]
            gate = ", ".join(d["blockers"]) or d["grant"] or "-"
            print(f'{item["id"]}  {item["status"]:10} {d["risk"]:7} {gate}')
        return item

    print("Simulation only. No external actions.\nID  Status     Risk    Grant or hold")
    send("owner", "grant", id="docs-copy", project=project, requester="editor", scope="docs",
         actions=["work", "merge"], kind="copy", until=expiry)
    for task, title, parents, impact in [
        ("W1", "Correct the Help heading", [], []),
        ("W2", "Update the index after Help merges", ["W1"], []),
        ("W3", "Change access to the private guide", [], ["access"]),
    ]:
        send("wish", "add", id=task, title=title, requester="editor")
        send("santa", "plan", id=task, version=1, kind="copy", isolated=True,
             reversible=True, files=[f"docs/{task}.md"], depends_on=parents,
             effects=impact, outcome=title, proof="Check the result in a test preview",
             preserve="Keep unrelated pages and permissions unchanged")

    send("workshop", "claim", id="W1", version=2)
    send("workshop", "submit", id="W1", version=3, candidate="a" * 40,
         files=["docs/W1.md"], effects=[])
    send("reviewer", "review", id="W1", version=4, candidate="a" * 40,
         result="verified", evidence="Simulated heading and link checked")
    send("rudolph", "record_merge", id="W1", version=5, candidate="a" * 40, branch="main",
         merged_commit="b" * 40, evidence="Simulated target readback")
    send("workshop", "claim", id="W2", version=2)
    print("W1 awaits deploy approval. W2 can now start. W3 still needs an owner.")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        demo(Path(temp) / "board")
