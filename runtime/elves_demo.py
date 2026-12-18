"""Simulate local prioritization and handoff, without a daemon or network."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .board import apply, enroll, init


def demo(board):
    project = "demo/atlas"
    init(board, project)

    def key(name):
        return (board / (name + ".key")).read_text().strip()

    def send(actor, op, **args):
        return apply(board, key(actor), dict(op=op, **args))

    for role, name in (("elves", "router"), ("workshop", "north"), ("workshop", "south"),
                       ("reviewer", "check")):
        enroll(board, key("owner"), role, name)
    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    send("owner", "grant", id="copy", project=project, requester="editor", scope="docs",
         actions=["work"], kind="copy", until=expiry.strftime("%Y-%m-%dT%H:%M:%SZ"))
    plans = [
        ("INDEX", 2, "index", ["HELP"], []),
        ("ROLES", 1, "roles", [], ["access"]),
        ("TITLE", 2, "header", [], []),
        ("FOOTER", 4, "footer", [], []),
        ("HELP", 1, "header", [], []),
    ]
    for task, priority, *_ in plans:
        send("wish", "add", id=task, title="Update " + task, requester="editor", priority=priority)
    for task, _, area, parents, impact in plans:
        send("owner", "plan", id=task, version=1, kind="copy", files=["docs/" + task + ".md"],
             effects=impact, areas=[area], depends_on=parents, isolated=True, reversible=True,
             outcome="Update label", proof="Inspect the rendered label", preserve="Keep link")

    print("Local simulation. No external actions.")
    batch = send("member-router", "dispatch")
    for offer in batch["offers"]:
        print(f'Priority {offer["priority"]}  {offer["id"]} -> {offer["worker"]}')
    for item in batch["waiting"]:
        print(f'Waiting     {item["id"]}: {", ".join(item["reasons"])}')

    offer = send("member-north", "inbox")["offer"]
    work = send("member-north", "claim", id=offer["id"], version=offer["version"],
                ticket=offer["ticket"])
    send("member-north", "submit", id=work["id"], version=work["version"],
         files=work["plan"]["files"], candidate="a" * 40, effects=[])
    for offer in send("member-router", "dispatch")["created"]:
        print(f'For review  {offer["id"]} -> {offer["worker"]}')


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        demo(Path(temp) / "board")
