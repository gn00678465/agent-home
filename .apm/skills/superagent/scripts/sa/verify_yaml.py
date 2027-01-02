"""A project's VERIFY.yaml on top of a language preset, turned into the settings the engine reads.

The parser takes only what references/verify-yaml.md writes: `key: value`, `key:` followed by `- item` lines, and in
`contract_e2e` and `removed_lines` also `- run:` or `- pattern:` with `paths:`. Anything else is an error with its line number.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .change import UsageError

CONFIG = "VERIFY.yaml"
PRESETS = Path(__file__).resolve().parents[2] / "references" / "presets"
# What a file in the root says about the language. A lock file of bun tells its two presets apart.
MARKERS = {"go.mod": "go", "Cargo.toml": "rust", "pyproject.toml": "python", "package.json": "ts-frontend"}
COMMANDS = ("fast_loop", "contract_e2e", "robust")
# Lists whose items can be limited to some paths, and the key such an item starts with.
CONDITIONAL = {"contract_e2e": "run", "removed_lines": "pattern"}
# Files of the project whose text is added to the shared templates.
EXTRAS = ("contract_extra", "probe_extra")
TAMPER = ("test_files", "source_files", "functions", "assertions", "expectations", "skips", "suppressions")
LISTS = {*COMMANDS, "protected_tests", "high_risk_paths", "removed_lines", "ci_jobs", *(f"tamper_{k}" for k in TAMPER)}
PATTERNS = ("ran_nothing", "ran_something", "did_not_build", "fix_commits", "tamper_inline_tests")
VALUES = {"preset", "max_probe_rounds", "timeout_sec", "target_sec", "run_test", "run_tests", *PATTERNS, *EXTRAS}
# Blocks of a brief that commands read; a project's own clauses may not bring a second one.
BLOCKS = ("proof-commands", "conditional-commands", "risk", "protected-tests", "high-risk-paths", "expected-test-changes", "recurring-mistakes", "scope", "states", "ci")


def scalar(text: str, where: str) -> str:
    text = text.strip()
    if text.startswith('"'):
        found = re.match(r'"(?:[^"\\]|\\.)*"', text)
        rest = text[found.end():] if found else "x"
        try:
            value = json.loads(found.group(0)) if found else ""
        except ValueError:
            raise UsageError(f"{where}: {text} is not a double-quoted value") from None
    elif text.startswith("'"):
        found = re.match(r"'(?:[^']|'')*'", text)
        rest = text[found.end():] if found else "x"
        value = found.group(0)[1:-1].replace("''", "'") if found else ""
    else:
        value, _, _ = text.partition(" #")
        value, rest = value.strip(), ""
        if re.match(r"[\[\]{}&*!|>%@`,?#-]", value) or ": " in value or value.endswith(":"):
            raise UsageError(f"{where}: put {value} in quotes; lists and maps inside a value are not supported")
    if rest.strip() and not rest.lstrip().startswith("#"):
        raise UsageError(f"{where}: {text} has text after its closing quote, or no closing quote")
    return value


def parse(text: str, source: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    key, column = None, None  # the list being filled, and the column of its dashes
    entry: dict[str, Any] | None = None  # the item with paths being filled

    def finish() -> None:
        if entry and not entry["paths"]:
            raise UsageError(f"{entry['where']}: an item with `{CONDITIONAL[key]}:` needs `paths:` and at least one `- path` under it")

    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        where = f"{source}:{number}"
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        item = re.match(r" *-\s+(.*)$", line)
        pair = re.match(r"([A-Za-z_]\w*):(?:\s+(.*))?$", line)
        inner = re.match(r" +([A-Za-z_]\w*):(?:\s+(.*))?$", line)
        if item and entry and entry["open"] and indent > column:
            entry["paths"].append(scalar(item.group(1), where))
        elif item and key:
            column = indent if column is None else column
            if indent != column:
                raise UsageError(f"{where}: this `-` is not under the one before it")
            finish()
            entry = None
            named = re.match(r"([A-Za-z_]\w*):(?:\s+(.*))?$", item.group(1))
            if named and key in CONDITIONAL:
                first = CONDITIONAL[key]
                if named.group(1) != first:
                    raise UsageError(f"{where}: unknown key {named.group(1)}; start an item with paths with `- {first}:`")
                entry = {first: scalar(named.group(2) or "", where), "paths": [], "open": False, "where": where}
                if not entry[first]:
                    raise UsageError(f"{where}: `{first}:` has no value")
                out[key].append(entry)
            else:
                out[key].append(scalar(item.group(1), where))
        elif inner and entry and indent == column + 2:
            if inner.group(1) != "paths":
                raise UsageError(f"{where}: unknown key {inner.group(1)}; an item with paths has `{CONDITIONAL[key]}:` and `paths:`")
            if entry["open"]:
                raise UsageError(f"{where}: paths is there twice")
            if inner.group(2) and not inner.group(2).startswith("#"):
                raise UsageError(f"{where}: paths is a list; write one `- path` per line")
            entry["open"] = True
        elif pair:
            finish()
            entry = column = None
            key, value = pair.group(1), (pair.group(2) or "").strip()
            if key in out:
                raise UsageError(f"{where}: {key} is there twice")
            if key not in LISTS | VALUES:
                raise UsageError(f"{where}: unknown key {key}")
            if key in LISTS:
                if value and not value.startswith("#") and value != "[]":
                    raise UsageError(f"{where}: {key} is a list; write one `- item` per line")
                out[key] = []
            else:
                out[key] = scalar(value, where)
                key = None
        else:
            raise UsageError(f"{where}: cannot read {line.strip()!r}; write `key: value`, or `- item` under a key")
    finish()
    for name in CONDITIONAL & out.keys():
        out[name] = [{CONDITIONAL[name]: e[CONDITIONAL[name]], "paths": e["paths"]} if isinstance(e, dict) else e for e in out[name]]
    return out


def detect(root_files: list[str]) -> str:
    names = set(root_files)
    found = sorted({preset for marker, preset in MARKERS.items() if marker in names})
    if len(found) != 1:
        what = f"fits {', '.join(found)}" if found else f"has none of {', '.join(MARKERS)} in its root"
        raise UsageError(f"the project has no {CONFIG} and {what}; add {CONFIG} with a `preset:` line")
    return "ts-bun" if found == ["ts-frontend"] and names & {"bun.lock", "bun.lockb"} else found[0]


def number(merged: dict[str, Any], key: str, default: int, source: str) -> int:
    value = merged.get(key) or str(default)
    if not re.fullmatch(r"[1-9]\d*", value):
        raise UsageError(f"{source}: {key} must be a whole number above 0, not {value}")
    return int(value)


def split_clauses(text: str, source: str) -> tuple[str, str]:
    """A project's own clauses: what stands before the first heading is locked with the contract, the sections after it are not."""
    lines = text.replace("\r\n", "\n").split("\n")
    fenced, at = False, len(lines)
    for i, line in enumerate(lines):
        fence = re.match(r"\s*(?:```|~~~)\s*([\w-]*)", line)
        if fence:
            if not fenced and fence.group(1) in BLOCKS:
                raise UsageError(f"{source}:{i + 1}: the block {fence.group(1)} is filled by superagent; leave it out here")
            fenced = not fenced
        elif not fenced and re.match(r"#{1,6}\s", line):
            if re.match(r"#{1,6}\s+Proof Contract\s*$", line):
                raise UsageError(f"{source}:{i + 1}: the heading Proof Contract is already in the shared template")
            at = min(at, i)
    return "\n".join(lines[:at]).strip(), "\n".join(lines[at:]).strip()


def settings(text: str | None, root_files: list[str], source: str) -> tuple[dict[str, Any], str]:
    """Commands and what counts as high risk replace the preset's; protected tests and the patterns of weakened tests are added to it."""
    own = parse(text, source) if text is not None else {}
    preset = own.get("preset") or detect(root_files)
    path = PRESETS / f"{preset}.yaml"
    if not path.is_file():
        raise UsageError(f"{source}: there is no preset {preset}; use one of {', '.join(sorted(p.stem for p in PRESETS.glob('*.yaml')))}")
    base = parse(path.read_text(encoding="utf-8"), path.name)
    merged: dict[str, Any] = {**base, **own}
    if "run_test" in own and "run_tests" not in own:  # the preset's command for several tests is not how this project runs one
        merged["run_tests"] = ""
    for key in LISTS - set(COMMANDS) - {"high_risk_paths", "removed_lines", "ci_jobs"}:
        merged[key] = list(dict.fromkeys([*base.get(key, []), *own.get(key, [])]))
    cfg = {
        "preset": preset, "timeout_sec": number(merged, "timeout_sec", 1800, source),
        "target_sec": number(merged, "target_sec", 120, source), "ci_jobs": merged.get("ci_jobs", []),
        "max_probe_rounds": number(merged, "max_probe_rounds", 1, source),
        "static_checks": [{"name": c, "run": c} for c in merged.get("fast_loop", [])],
        "contract_e2e": [e if isinstance(e, dict) else {"run": e, "paths": []} for e in merged.get("contract_e2e", [])],
        "robust": merged.get("robust", []),
        "protected_tests": [{"path": p, "why": "a protected test or check of this project"} for p in merged["protected_tests"]],
        "high_risk_paths": merged.get("high_risk_paths", []),
        "removed_lines": [e if isinstance(e, dict) else {"pattern": e, "paths": []} for e in merged.get("removed_lines", [])],
        "own_paths": [*own.get("protected_tests", []), *own.get("high_risk_paths", []), *(own[k] for k in EXTRAS if own.get(k)),
                      *(p for k in CONDITIONAL for e in own.get(k, []) if isinstance(e, dict) for p in e["paths"])],
        "tamper": {**{k: merged[f"tamper_{k}"] for k in TAMPER}, "inline_tests": merged.get("tamper_inline_tests", "")},
        **{k: merged.get(k, "") for k in ("run_test", "run_tests", *PATTERNS[:4], *EXTRAS)},
    }
    for pattern in [p for k in TAMPER[2:] for p in cfg["tamper"][k]] + [merged.get(k, "") for k in PATTERNS] + [e["pattern"] for e in cfg["removed_lines"]]:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise UsageError(f"{source}: {pattern!r} is not a regular expression: {exc}") from None
    return cfg, f"{source} on preset {preset}" if text is not None else f"preset {preset} (no {CONFIG})"
