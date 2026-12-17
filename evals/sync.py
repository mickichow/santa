"""Keep standalone Wish references identical to Santa's canonical files."""
import argparse
from pathlib import Path

skills = Path(__file__).resolve().parents[1] / "skills"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
for name in ("workflow.md", "evidence.md", "publish.md"):
    source = skills / "santa" / "references" / name
    target = skills / "wish" / "references" / name
    if args.check:
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            parser.error(f"Rebuild {name} with python3 evals/sync.py")
    else:
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(source.read_bytes())
