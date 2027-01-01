"""PROTOTYPE. Was an existing test weakened? The patterns come from the language preset and the project.

It reads lines, not meaning: an error check that is gone from product code, or a real database replaced by a fake one, is for
the cross-model check (references/BLIND_SPOT_PROBE.template.md)."""

from __future__ import annotations

import re
from typing import Any

from .change import REPLAY, Change, any_regex, count, git, matches, rules_of, split_inline, split_tests

REASON = re.compile(r"^Test-Change-Reason:\s*(\S.*?)\s+(?:—|--)\s+(\S.*?)\s*$", re.M)


def check_tamper(change: Change, cfg: dict[str, Any], register: dict[str, Any], own: dict[str, Any]) -> dict[str, Any]:
    rules = cfg["tamper"]
    functions, asserts, skips, mutes = (any_regex(rules[k]) for k in ("functions", "assertions", "skips", "suppressions"))
    flags: list[dict[str, str]] = []
    notes: list[str] = []

    def flag(kind: str, path: str, detail: str) -> None:
        if not any(f["kind"] == kind and f["path"] == path and f["detail"] == detail for f in flags):
            flags.append({"kind": kind, "path": path, "detail": detail})

    was, now_is = ({p: split_inline(p, side.get(p, ""), rules)[1] for p in change.status} for side in (change.old, change.new))
    tests = [p for p in sorted(change.status) if matches(p, rules["test_files"]) or was[p] or now_is[p]]
    before = {p: split_tests(was[p], functions) for p in tests}
    after = {p: split_tests(now_is[p], functions) for p in tests}
    arrived: dict[str, int] = {}
    for p in tests:
        for name, body in after[p].items():
            if name and name not in before[p]:
                arrived[name] = max(arrived.get(name, 0), count(asserts, body))
                if count(skips, body):
                    notes.append(f"new test with a skip: {p} {name}")

    for p in tests:
        for name, body in before[p].items():
            had = count(asserts, body)
            now = after[p].get(name)
            label = name or "top of the file"
            if now is None:
                if had and arrived.get(name, -1) < had:
                    flag("removed_test", p, f"{label} is gone with {had} assertion(s)")
                continue
            has = count(asserts, now)
            if has < had:
                flag("removed_assertion", p, f"{label}: {had} assertion(s), now {has}")
            if count(skips, now) > count(skips, body):
                flag("added_skip", p, label)

    for p in sorted(change.status):
        if matches(p, rules["source_files"]) and change.status[p] not in ("A", "D"):
            if count(mutes, change.new.get(p, "")) > count(mutes, change.old.get(p, "")):
                flag("added_suppression", p, "a check is switched off or replaced by a mock")
        if change.status[p] != "A":
            for entry in cfg.get("protected_tests", []):
                if matches(p, [entry["path"]]):
                    flag("protected_test", p, entry["why"])

    kept = {c.get("id") for c in own["cases"]}
    for case in register["cases"]:
        if case.get("id") not in kept:
            flag("forgotten_case", REPLAY, f"{case.get('id')}: {case.get('problem')}")
        for test in case.get("tests", []):
            p, name = test["path"], test["name"]
            if p in before and name in before[p] and before[p][name] != after[p].get(name):
                flag("protected_test", p, f"{name} guards {case['id']}: {case['problem']}")
    for name, rule in rules_of(register).items():
        now_rule = own["classes"].get(name, {}).get("rule") or {}
        if any(now_rule.get(key) != rule.get(key) for key in ("paths", "added_lines", "always", "run")):
            flag("changed_rule", REPLAY, f"the rule of class {name}")
    return {"flags": flags, "notes": notes}


def read_reasons(change: Change) -> dict[str, str]:
    log = git("log", "--format=%B%x00", f"{change.merge_base}..{change.head}").decode("utf-8", "replace")
    return {path.strip("`"): reason for path, reason in REASON.findall(log)}
