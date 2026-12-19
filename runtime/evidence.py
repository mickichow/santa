"""Derive the review outcome from required observations and a separate assessment."""

from .rules import HIGH, identifier, require, text, unique


CRITERIA = ("outcome", "preserve", "proof")
STATUSES = ("verified", "failed", "supplied", "not_checked")


def summarize(statuses):
    if "failed" in statuses:
        return "failed"
    if not statuses or "not_checked" in statuses:
        return "not_checked"
    if "supplied" in statuses:
        return "supplied"
    return "verified"


def assess(report):
    required = {"cases", "assessment"}
    require(isinstance(report, dict) and required <= report.keys() <= required | {
        "specialist", "finding", "specialist_finding"}, "Invalid report")
    for key in ("finding", "specialist_finding"):
        if key in report:
            text(report[key], 240)
    require("specialist_finding" not in report or "specialist" in report, "Unexpected specialist finding")
    cases, assessment = report["cases"], report["assessment"]
    require(isinstance(cases, list) and 0 < len(cases) <= 24, "Expected bounded observations")
    require(isinstance(assessment, dict) and set(assessment) == set(CRITERIA)
            and all(value in STATUSES for value in assessment.values()), "Missing assessment")
    if "specialist" in report:
        extra = report["specialist"]
        require(isinstance(extra, dict) and set(extra) == {"risks", "assessment"}
                and set(unique(extra["risks"], identifier)) <= HIGH, "Invalid specialist scope")
        second = assess(dict(cases=cases, assessment=extra["assessment"]))
        assessment = {key: summarize([assessment[key], second[key]]) for key in CRITERIA}
    seen = set()
    grouped = {key: [] for key in CRITERIA}
    for row in cases:
        require(isinstance(row, dict) and set(row) == {"id", "criterion", "status", "observation"},
                "Invalid observation")
        require(identifier(row["id"]) not in seen and row["criterion"] in CRITERIA
                and row["status"] in STATUSES, "Invalid or duplicate observation")
        seen.add(row["id"])
        text(row["observation"], 240)
        grouped[row["criterion"]].append(row["status"])
    return {key: summarize([summarize(grouped[key]), assessment[key]]) for key in CRITERIA}


def record(task, report, member, ticket):
    criteria = assess(report)
    verdict = summarize(list(criteria.values()))
    task["review_report"] = dict(**report, reviewer=member, ticket=ticket,
                                 candidate=task["candidate"], base=task["source"]["base"],
                                 criteria=criteria, verdict=verdict)
    if verdict in ("verified", "failed"):
        task.update(status=verdict, review_evidence=" ".join(k + "=" + criteria[k] for k in CRITERIA))
    else:
        task["review_hold"] = True
    task["version"] += 1
