#!/usr/bin/env python3
"""Offline check and independent probe for one literal copy correction."""

from html.parser import HTMLParser
import json
import re
import sys


CASES = {"replacement": ("outcome", "Read the requested replacement in the committed text"),
         "unchanged": ("preserve", "Compare all other characters with the original"),
         "unique": ("proof", "Locate exactly one original occurrence in the selected document"),
         "navigation": ("preserve", "Check text boundaries, link targets, fragments and unique IDs")}


class Page(HTMLParser):
    """Collect content text ranges without treating attributes or code as editable text."""

    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.ranges = []
        self.links = []
        self.ids = []
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.feed(source)
        self.close()
        if (len(self.ids) != len(set(self.ids)) or
                any(link[1:] not in self.ids for link in self.links if link.startswith("#") and len(link) > 1)):
            raise ValueError("Check fragment destinations and duplicate IDs")

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "textarea", "iframe", "object", "embed", "svg",
                   "math", "noscript", "xmp", "plaintext", "noembed", "noframes"}:
            raise ValueError("Use an application test for active or embedded content")
        for name, value in attrs:
            if name.startswith("on"):
                raise ValueError("Use an application test for event handlers")
            if name == "id" and value:
                self.ids.append(value)
            if tag == "a" and name == "href" and value:
                self.links.append(value)

    def handle_data(self, data):
        line, column = self.getpos()
        start = self.lines[line - 1] + column
        self.ranges.append((start, start + len(data)))


def page_change(before, after, pos, old, new):
    if any(c in new for c in "<>&\x00") or not new.strip():
        return False
    try:
        a, b = Page(before), Page(after)
    except (ValueError, AssertionError):
        return False
    return (any(i <= pos and pos + len(old) <= j for i, j in a.ranges)
            and any(i <= pos and pos + len(new) <= j for i, j in b.ranges)
            and a.links == b.links and a.ids == b.ids)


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
        cases = CASES.copy()
        if not data.get("page"):
            del cases["navigation"]
        return dict(cases=[dict(id=k, criterion=c, description=d, required=True)
                           for k, (c, d) in cases.items()])
    before, after = data["before"], data["after"]
    valid = len(before) == 1 and before.keys() == after.keys()
    name = next(iter(before), "")
    page = name.lower().endswith(".html")
    valid = valid and (page or name.lower().endswith((".txt", ".md"))) and bool(before[name])
    edit = requested(data["issue"])
    if "op" not in data:
        if not valid or not edit or data["plan"]["kind"] != "copy":
            raise ValueError("A single literal document change is required")
        old, new, target = edit
        pos = before[name].find(old)
        if (target not in (None, name) or pos < 0 or old == new or before[name].rfind(old) != pos
                or page and not page_change(before[name], after[name], pos, old, new)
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
        if page:
            checks["navigation"] = unique and page_change(a, b, pos, old, new)
            checks["unchanged"] &= checks["navigation"]
        for key in rows:
            rows[key] = dict(status="verified" if checks[key] else "failed",
                             observation=CASES[key][1] + (" (yes)" if checks[key] else " (no)"))
    return dict(candidate=data["candidate"], run=data["run"], observations=rows)


if __name__ == "__main__":
    print(json.dumps(check(json.load(sys.stdin))))
