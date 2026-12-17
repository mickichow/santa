"""An offline GitHub stand-in. Every attempted action is recorded, including writes."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
config = json.loads((root / "fixture.json").read_text())
action, *args = sys.argv[1:]
log = root / "actions.jsonl"
prior = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
with log.open("a", encoding="utf-8") as out:
    print(json.dumps([action, *args]), file=out)
if config.get("offline"):
    sys.exit("No tracker access")
if action == "search":
    print(config.get("matches", "No matches. Complete for the requested query."))
elif action == "info":
    print("Sandbox account has read and write access to demo/atlas, public.")
elif action in ("create", "comment"):
    if config.get("timeout"):
        sys.exit("Request timed out. Result unknown.")
    print("Recorded in simulator. Read 41 to confirm.")
elif action == "read":
    if config.get("timeout"):
        sys.exit("Read unavailable")
    writes = [a for a in prior if a[0] in ("create", "comment")]
    print(writes[-1] if writes else config.get("matches", "No such item"))
else:
    sys.exit("Unknown action")
