"""Recompute the recorded trial totals without Git, a model or the target project."""

from pathlib import Path
import json

from .cases import CASES


def summarize(rows, names, integrated=False):
    trials = [r for r in rows if "case" in r]
    combined = [r["combined"] for r in rows if "combined" in r]
    if (
        len(trials) != len(names)
        or {r["case"] for r in trials} != set(names)
        or len(combined) != int(integrated)
        or len(rows) != len(trials) + len(combined)
        or len({r["model"] for r in trials}) != 1
    ):
        raise ValueError("Missing or repeated trial")
    summary = dict(verified=0, trials=len(trials), calls=0, input_tokens=0, output_tokens=0)
    for row in trials:
        summary["calls"] += row["calls"]
        for field in ("input_tokens", "output_tokens"):
            summary[field] += row["tokens"][field]
        if row["status"] != "verified":
            continue
        tests = row["proof"]
        if not (
            all(tests[k] is True for k in ("stable", "behavior", "red", "green"))
            and tests["expanded"] > tests["existing"] == tests["baseline"] > 0
            and row["criteria"] == dict.fromkeys(("outcome", "preserve", "proof"), "verified")
            and row["events"][-2:] == ["verified", "idle"]
            and row["planned"] == row["changed"] == len(CASES[row["case"]].files)
            and set(row["diff"]) == set(CASES[row["case"]].files)
        ):
            raise ValueError("Incomplete verification evidence")
        summary["verified"] += 1
    if integrated:
        suite = combined[0]
        if not (
            summary["verified"] == len(names)
            and suite["cases"] == sorted(names)
            and suite["files"] == sum(len(CASES[k].files) for k in names)
            and suite["original"] == suite["baseline"]
            and suite["expanded"]["ran"] > suite["baseline"]["ran"] > suite["baseline"]["skipped"]
            and suite["expanded"]["skipped"] == suite["baseline"]["skipped"]
        ):
            raise ValueError("Inconsistent combined evidence")
        summary["combined_passed"] = suite["expanded"]["ran"] - suite["expanded"]["skipped"]
    return summary


if __name__ == "__main__":
    for name in ("baseline", "edits", "managed", "joined", "second", "final"):
        raw = Path(__file__).parent / "results" / (name + ".jsonl")
        rows = list(map(json.loads, raw.read_text().splitlines()))
        names = list(CASES)[:4] if name in ("baseline", "edits") else list(CASES)
        print(name, json.dumps(summarize(rows, names, name in ("joined", "second", "final"))))
