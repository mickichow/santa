"""Recompute the recorded session totals locally. No models or network."""
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent


def read(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    quality = read("quality.jsonl")
    activation = read("activation.jsonl")
    prompts = {row[0] for row in cases["quality"]}
    expected = {row[0]: row[1] for row in cases["activation"]}
    check(len(prompts) == 15 and len(expected) == 20, "Unexpected case count")
    for row in quality + activation:
        check(len(row["revision"]) == 40 and row["model"] and row["host"], "Missing provenance")
        check(row["elapsed_ms"] > 0 and row["commands"] == len(row["requests"]), "Bad trace")
    check(len(quality) == 60, "Expected four sets of fifteen drafts")
    print("Quality: points / 150, words, tool calls, median ms, sum ms")
    for arm in ("control", "before", "after", "final"):
        rows = [r for r in quality if r["arm"] == arm]
        check({r["id"] for r in rows} == prompts and len(rows) == len(prompts), arm)
        scores = [r["ratings"][judge][0] for r in rows for judge in ("m", "n")]
        check(all(len(s) == 5 and set(s) <= {"0", "1"} for s in scores), "Bad rating")
        check(all(r["words"] == len(r["answer"].split()) for r in rows), "Bad length")
        times = [r["elapsed_ms"] for r in rows]
        print(arm, sum(s.count("1") for s in scores), sum(r["words"] for r in rows),
              sum(len(r["tools"]) for r in rows), median(times), sum(times))
    print("Activation: correct positive routes, missed or wrong, unexpected negative routes")
    arms = {"before": 3, "after": 3, "final": 3, "visible-before": 1,
            "visible-after": 1, "guided-after": 1, "guided-final": 3}
    check(len(activation) == len(expected) * sum(arms.values()), "Missing sessions")
    for arm, repeats in arms.items():
        rows = [r for r in activation if r["arm"] == arm]
        check({(r["id"], r["rep"]) for r in rows} ==
              {(key, n) for key in expected for n in range(1, repeats + 1)}, arm)
        for row in rows:
            reads = row["path_reads"]
            refs = {s.split(":")[0] for s in reads if s.endswith(":reference")}
            choice = refs or {s.split(":")[0] for s in reads}
            check(row["observed"] == ("+".join(sorted(choice)) or "none"), row["id"])
        positives = [r for r in rows if expected[r["id"]] != "none"]
        hits = sum(r["observed"] == expected[r["id"]] for r in positives)
        false = sum(expected[r["id"]] == "none" and r["observed"] != "none" for r in rows)
        print(arm, hits, len(positives) - hits, false)


if __name__ == "__main__":
    main()
