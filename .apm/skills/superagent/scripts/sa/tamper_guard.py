"""Was an existing test weakened? The patterns come from the language preset and the project.

It reads lines, not meaning: an error check that is gone from product code, or a real database replaced by a fake one, is for
the cross-model check (references/BLIND_SPOT_PROBE.template.md)."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

from .change import CASES, REPLAY, Change, any_regex, count, git, matches, rules_of, split_inline, split_tests
from .expectations import changed_expectations, read_test
from .loop_tables import changed_rows

REASON = re.compile(r"^Test-Change-Reason:\s*(\S.*?)\s+(?:—|--)\s+(\S.*?)\s*$", re.M)

# A model checks the design as a test checks the code. It is not in protected_tests, because a contract has to list all of those and
# one that is locked already would fail. A project adds its other checking tools to protected_tests itself.
MODELS = ["**/*.tla"]
# Lines that can end a test early, and functions a test runner calls by itself. Added to a protected file they can switch off what it had.
ENDS_EARLY = re.compile(r"\b(?:return|exit|goto|break|continue|panic|throw|raise|trap|exec)\b", re.I)
HOOKS = {"init", "TestMain"}


def check_tamper(change: Change, cfg: dict[str, Any], register: dict[str, Any], own: dict[str, Any]) -> dict[str, Any]:
    rules = cfg["tamper"]
    functions, asserts, skips, mutes, expects = (any_regex(rules[k]) for k in ("functions", "assertions", "skips", "suppressions", "expectations"))
    flags: list[dict[str, str]] = []
    notes: list[str] = []

    def flag(kind: str, path: str, detail: str, **more: str) -> None:
        if not any(f["kind"] == kind and f["path"] == path and f["detail"] == detail for f in flags):
            flags.append({"kind": kind, "path": path, "detail": detail, **more})

    old_parts, new_parts = ({p: split_inline(p, side.get(p, ""), rules) for p in change.status} for side in (change.old, change.new))
    was, now_is = ({p: parts[1] for p, parts in side.items()} for side in (old_parts, new_parts))
    tests = [p for p in sorted(change.status) if matches(p, rules["test_files"]) or was[p] or now_is[p]]
    before = {p: split_tests(was[p], functions) for p in tests}
    after = {p: split_tests(now_is[p], functions) for p in tests}
    arrived: dict[str, list[tuple[str, str]]] = {}
    for p in tests:
        for name, body in after[p].items():
            if name and name not in before[p]:
                arrived.setdefault(name, []).append((p, body))
    gone = {name for p in tests for name in before[p] if name not in after[p]}
    used_before, used_now = ({w for product, _ in side.values() for w in re.findall(r"[A-Za-z_]\w*", product)} for side in (old_parts, new_parts))
    retired = (used_before - used_now) | (gone - arrived.keys())

    had_code, has_code = ({n: text for product, _ in side.values() for n, text in split_tests(product, functions).items() if n}
                          for side in (old_parts, new_parts))

    def went_along(name: str, body: str) -> bool:
        """Whether the function this test is named after is gone too, and no untested copy of it is left under another name."""
        for function in had_code.keys() - has_code.keys():
            if function.lower() in name.lower() and re.search(rf"\b{re.escape(function)}\(", body):
                heirs = [n for n, text in has_code.items() if n not in had_code and same_code(had_code[function], text)]
                if all(any(re.search(rf"\b{re.escape(n)}\(", text) for side in after.values() for text in side.values()) for n in heirs):
                    return True
        return False

    def changed(p: str, body: str, q: str, now: str) -> list[str]:
        if body == now or any(matches(p, [entry["path"]]) for entry in cfg.get("protected_tests", [])):  # flagged below as a whole
            return []
        old, new = (read_test(path, text, functions, expects, asserts) for path, text in ((p, body), (q, now)))
        lines = changed_expectations([*old.expected.values()], [*new.expected.values()], body, now, retired)
        return lines + [row for row in changed_rows(old, new, body, now, retired) if not any(row in line or line in row for line in lines)]

    def flag_changed(path: str, label: str, lines: list[str]) -> None:
        more = f" and {len(lines) - 1} more" if len(lines) > 1 else ""
        flag("changed_expectation", path, f"{label} no longer expects {' '.join(lines[0].split())[:160]}{more}", announce=label)

    notes += [f"new test with a skip: {p} {name}" for name, places in arrived.items() if name not in gone for p, body in places if count(skips, body)]

    for p in tests:
        for name, body in before[p].items():
            had = count(asserts, body)
            now = after[p].get(name)
            label = name or "top of the file"
            if now is None:
                # A test with this name in another file is the same test that moved, when it checks as much.
                moved = [(q, count(skips, text) - count(skips, body), count(mutes, text) - count(mutes, body), changed(p, body, q, text))
                         for q, text in arrived.get(name, []) if count(asserts, text) >= had]
                on = [m for m in moved if m[1] <= 0 and m[2] <= 0]
                if had and not moved:
                    # With the function can go a check that was needed, so this is for the contract to say.
                    flag("removed_test", p, f"{label} is gone with {had} assertion(s)", **({"announce": name} if went_along(name, body) else {}))
                elif moved and not on:
                    flag("added_skip" if moved[0][1] > 0 else "added_suppression", moved[0][0], f"{label} came from {p} and is switched off here")
                elif on and all(m[3] for m in on):
                    flag_changed(on[0][0], label, on[0][3])
                continue
            has = count(asserts, now)
            if has < had:
                flag("removed_assertion", p, f"{label}: {had} assertion(s), now {has}")
            elif lines := changed(p, body, p, now):
                flag_changed(p, label, lines)
            if count(skips, now) > count(skips, body):
                flag("added_skip", p, label)

    for p in sorted(change.status):
        if matches(p, rules["source_files"]) and change.status[p] not in ("A", "D"):
            if count(mutes, change.new.get(p, "")) > count(mutes, change.old.get(p, "")):
                flag("added_suppression", p, "a check is switched off or replaced by a mock")
        if change.status[p] != "A":
            if matches(p, MODELS):
                flag("changed_model", p, "a model that checks the design", announce="")
            how = grown(change.old.get(p, ""), change.new.get(p, ""), before.get(p), after.get(p)) if change.status[p] == "M" else None
            for entry in cfg.get("protected_tests", []):
                if matches(p, [entry["path"]]) and how != "new tests":
                    flag("protected_test", p, entry["why"], **({"announce": ""} if how else {}))

    kept = {c.get("id") for c in own["cases"]}
    for case in register["cases"]:
        if case.get("id") not in kept:
            own_file = f"{CASES}/{case.get('id')}.json"
            flag("forgotten_case", own_file if own_file in change.status else REPLAY, f"{case.get('id')}: {case.get('problem')}")
        for test in case.get("tests", []):
            p, name = test["path"], test["name"]
            if p in before and name in before[p] and before[p][name] != after[p].get(name):
                flag("protected_test", p, f"{name} guards {case['id']}: {case['problem']}")
    for name, rule in rules_of(register).items():
        now_rule = own["classes"].get(name, {}).get("rule") or {}
        if any(now_rule.get(key) != rule.get(key) for key in ("paths", "added_lines", "always")):
            flag("changed_rule", REPLAY, f"the rule of class {name}")
    return {"flags": flags, "notes": notes}


def same_code(old: str, new: str) -> bool:
    """Whether two functions do the same under different names."""
    a, b = ([line.strip() for line in text.split("\n")[1:] if line.strip()] for text in (old, new))
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.5


def grown(old: str, new: str, before: dict[str, str] | None, after: dict[str, str] | None) -> str | None:
    """What was added to a file that lost nothing: `new tests` beside the ones it had, other `lines`, or None when a line of it
    is gone, moved, or can end a test early."""
    had, has = (Counter(side.keys() - {""}) for side in (before or {}, after or {}))
    if had and has - had and all((after or {}).get(name) == body for name, body in (before or {}).items()) and not (has - had).keys() & HOOKS:
        return "new tests"
    rest = iter(new.split("\n"))
    added: list[str] = []
    for line in old.rstrip("\n").split("\n"):
        for now in rest:
            if now == line:
                break
            added.append(now)
        else:
            return None
    return None if any(ENDS_EARLY.search(line) for line in [*added, *rest]) else "lines"


def read_reasons(change: Change) -> dict[str, str]:
    log = git("log", "--format=%B%x00", f"{change.merge_base}..{change.head}").decode("utf-8", "replace")
    return {path.strip("`"): reason for path, reason in REASON.findall(log)}
