"""Audit paired records offline. Never infer verified delivery from a green unit suite."""

from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median

from .cases import CASES

HERE = Path(__file__).parent
KEY = {case: module for case, _, module, _ in CASES}
FROZEN = "76bf6367ea7a98d2c8d7a13e3337bb3fe6366670aec49d37ee511120c22d3c95"


def require(condition):
    if not condition:
        raise ValueError("Check the recorded comparison")


def read(label, model):
    rows = list(map(json.loads, (HERE / "results" / (label + ".jsonl")).read_text().splitlines()))
    require(len(rows) == len(KEY) == 10 and {r["case"] for r in rows} == set(KEY))
    for row in rows:
        result = row["score"]
        require(row["model"] == model and row["original"] > 0)
        require(row["correct"] is bool(row["scoped"] and result and result["behavior"] is True
                                       and result["existing"] == row["original"]))
        if row["status"] == "verified":
            require(row["criteria"] == dict.fromkeys(("outcome", "preserve", "proof"), "verified")
                    and row["events"][-2:] == ["verified", "idle"])
    return {r["case"]: r for r in rows}


def summary(rows, santa):
    values = list(rows.values())
    result = dict(correct=sum(r["correct"] for r in values),
                  status=dict(Counter(r["status"] for r in values)),
                  median_seconds=round(median(r["seconds"] for r in values), 2),
                  input_tokens=sum(r["tokens"]["input_tokens"] for r in values),
                  output_tokens=sum(r["tokens"]["output_tokens"] for r in values))
    if santa:
        result.update(
            exact_source=sum(rows[k]["files"] == ["boltons/" + v + ".py"] for k, v in KEY.items()),
            exact_tests=sum(rows[k]["tests"] == ["tests/test_" + v + ".py"] for k, v in KEY.items()),
            verified_correct=sum(r["status"] == "verified" and r["correct"] for r in values),
            verified_wrong=sum(r["status"] == "verified" and not r["correct"] for r in values),
            unresolved=sum(r["status"] != "verified" for r in values),
            setup_approvals=sum("local_proof_and_scope" in r["approvals"] for r in values))
    else:
        result.update(direct_test_command=sum(r["test_command"] for r in values))
    return result


if __name__ == "__main__":
    require(hashlib.sha256((HERE / "cases.py").read_bytes()).hexdigest() == FROZEN)
    for model, suffix in (("gpt-6.3-astra", ""), ("gpt-6.2-astra", "2")):
        direct, first, repeat = (read(name + suffix, model) for name in ("control", "santa", "repeat"))
        require(all(direct[k]["original"] == first[k]["original"] == repeat[k]["original"] for k in KEY))
        print(model, "Codex", json.dumps(summary(direct, False)))
        print(model, "Santa", json.dumps(summary(first, True)))
        print(model, "Repeat", json.dumps(summary(repeat, True)))
