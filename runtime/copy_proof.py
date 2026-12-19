#!/usr/bin/env python3
"""Offline check and independent probe for one literal copy correction."""

import json
import re
import sys


CASES = {"replacement": ("outcome", "Read the requested replacement in the committed text"),
         "unchanged": ("preserve", "Compare all other characters with the original"),
         "unique": ("proof", "Locate exactly one original occurrence in the selected document")}


def correction(title):
    phrase = r'["“]([^"“”\n]{1,500})["”]'
    match = re.fullmatch(r'(?:replace|ret|skift) ' + phrase + r' (?:with|til|med) ' + phrase
                         + r'(?: (?:in|i) ([a-z0-9_./-]+?))?[.]?', title, re.I)
    return match.groups() if match else None


def requested(issue):
    # A clarification supersedes the earlier request even when it needs another question.
    answers = issue.get("answers", [])
    return correction(answers[-1]["answer"] if answers else issue["title"])


def check(data):
    if data.get("op") == "catalog":
        return dict(cases=[dict(id=k, criterion=c, description=d, required=True)
                           for k, (c, d) in CASES.items()])
    before, after = data["before"], data["after"]
    valid = len(before) == 1 and before.keys() == after.keys()
    name = next(iter(before), "")
    valid = valid and name.lower().endswith((".txt", ".md")) and bool(before[name])
    edit = requested(data["issue"])
    if "op" not in data:
        if not valid or not edit or data["plan"]["kind"] != "copy":
            raise ValueError("A single literal document change is required")
        old, new, target = edit
        pos = before[name].find(old)
        if (target not in (None, name) or pos < 0 or old == new or before[name].rfind(old) != pos
                or after[name] != before[name][:pos] + new + before[name][pos + len(old):]):
            raise ValueError("The change differs from the requested replacement")
        return {"effects": []}
    rows = {k: dict(status="not_checked", observation="Need one exact replacement in one document")
            for k in data["ids"]}
    if valid and edit:
        old, new, target = edit
        a, b = before[name], after[name]
        pos = a.find(old)
        unique = pos >= 0 and a.find(old, pos + 1) == -1 and old != new and target in (None, name)
        checks = {"unique": unique, "replacement": unique and b[pos:pos + len(new)] == new,
                  "unchanged": unique and a.replace(old, new, 1) == b}
        for key in rows:
            rows[key] = dict(status="verified" if checks[key] else "failed",
                             observation=CASES[key][1] + (" (yes)" if checks[key] else " (no)"))
    return dict(candidate=data["candidate"], run=data["run"], observations=rows)


if __name__ == "__main__":
    print(json.dumps(check(json.load(sys.stdin))))
