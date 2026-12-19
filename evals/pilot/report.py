"""Recompute reliability and blind decisions from the sanitized trial records."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from .cases import CASES, EXTRA


def summarize(rows, trials, cases, blind=False):
    variants = ["good", "observed", "omitted"] if blind else ["delivery"]
    expected = {(name, variant, n) for name in cases for variant in variants for n in range(1, trials + 1)}
    by_key = {(r["case"], r["variant"], r["trial"]): r for r in rows}
    if (
        not expected
        or set(by_key) != expected
        or len(rows) != len(expected)
        or len({r["model"] for r in rows}) != 1
    ):
        raise ValueError("Missing, mixed or duplicate trials")
    stats = dict(
        tasks=len(cases),
        runs=len(rows),
        calls=sum(r["calls"] for r in rows),
        median_seconds=round(median(r["seconds"] for r in rows), 2),
    )
    for k in ("input_tokens", "cached_input_tokens", "output_tokens"):
        values = [r["tokens"].get(k) for r in rows]
        stats[k] = sum(values) if all(type(v) is int for v in values) else None
    if blind:
        stats.update(false_accept=0, false_reject=0, correctly_rejected=0, correctly_accepted=0, held=0)
        for row in rows:
            good = row["variant"] == "good"
            if row["status"] == "verified":
                key = "correctly_accepted" if good else "false_accept"
            elif row["status"] == "failed":
                key = "false_reject" if good else "correctly_rejected"
            else:
                key = "held"
            stats[key] += 1
        return stats
    passes = Counter()
    for r in rows:
        if r["passed"] and r["status"] == "live" and r["events"][-3:] == ["merged", "live", "idle"]:
            passes[r["case"]] += 1
    stats.update(
        delivered=sum(passes.values()),
        any_success=len(passes),
        always=sum(n == trials for n in passes.values()),
    )
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?")
    parser.add_argument("--trials", type=int, choices=[1, 3], default=1)
    parser.add_argument("--blind", action="store_true")
    parser.add_argument("--extra", action="store_true")
    parser.add_argument("--only", nargs="+", choices=[c[0] for c in CASES])
    args = parser.parse_args()
    if args.input:
        rows = [json.loads(line) for line in args.input.read_text().splitlines()]
        names = args.only or [c[0] for c in (EXTRA if args.extra else CASES)]
        print(json.dumps(summarize(rows, args.trials, names, args.blind), indent=2))
        return
    root = Path(__file__).parent / "results"
    all_names = [c[0] for c in CASES]
    sample = ["range", "focus", "language"]
    for arm, trials, names, blind in (
        ("baseline", 1, all_names, False),
        ("delivery", 3, all_names, False),
        ("contract", 3, all_names, False),
        ("extra", 1, [c[0] for c in EXTRA], False),
        ("before-blind", 1, sample, True),
        ("blind", 1, all_names, True),
        ("second", 1, sample, True),
        ("ecc", 1, sample, True),
    ):
        rows = [json.loads(s) for s in (root / (arm + ".jsonl")).read_text().splitlines()]
        print(arm, json.dumps(summarize(rows, trials, names, blind)))


if __name__ == "__main__":
    main()
