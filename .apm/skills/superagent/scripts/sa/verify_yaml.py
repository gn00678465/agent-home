"""PROTOTYPE. A project's VERIFY.yaml on top of a language preset, turned into the settings the engine reads.

The parser takes only what the specification writes: `key: value`, and `key:` followed by `- item` lines.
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
TAMPER = ("test_files", "source_files", "functions", "assertions", "skips", "suppressions")
LISTS = {*COMMANDS, "protected_tests", "high_risk_paths", "ci_jobs", *(f"tamper_{k}" for k in TAMPER)}
VALUES = {"preset", "max_probe_rounds", "timeout_sec", "run_test", "ran_nothing", "ran_something", "did_not_build", "fix_commits"}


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
    key = None
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        where = f"{source}:{number}"
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.match(r"\s*-\s+(.*)$", line)
        pair = re.match(r"([A-Za-z_]\w*):(?:\s+(.*))?$", line)
        if item and key:
            out[key].append(scalar(item.group(1), where))
        elif pair:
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
    return out


def detect(root_files: list[str]) -> str:
    names = set(root_files)
    found = sorted({preset for marker, preset in MARKERS.items() if marker in names})
    if len(found) != 1:
        what = f"fits {', '.join(found)}" if found else f"has none of {', '.join(MARKERS)} in its root"
        raise UsageError(f"the project has no {CONFIG} and {what}; add {CONFIG} with a `preset:` line")
    return "ts-bun" if found == ["ts-frontend"] and names & {"bun.lock", "bun.lockb"} else found[0]


def settings(text: str | None, root_files: list[str], source: str) -> tuple[dict[str, Any], str]:
    """Commands and high-risk paths of the project replace the preset's; protected tests and patterns are added to it."""
    own = parse(text, source) if text is not None else {}
    preset = own.get("preset") or detect(root_files)
    path = PRESETS / f"{preset}.yaml"
    if not path.is_file():
        raise UsageError(f"{source}: there is no preset {preset}; use one of {', '.join(sorted(p.stem for p in PRESETS.glob('*.yaml')))}")
    base = parse(path.read_text(encoding="utf-8"), path.name)
    merged: dict[str, Any] = {**base, **own}
    for key in LISTS - set(COMMANDS) - {"high_risk_paths", "ci_jobs"}:
        merged[key] = list(dict.fromkeys([*base.get(key, []), *own.get(key, [])]))
    cfg = {
        "preset": preset, "timeout_sec": int(merged.get("timeout_sec") or 1800), "ci_jobs": merged.get("ci_jobs", []),
        "max_probe_rounds": int(merged.get("max_probe_rounds") or 1),
        "static_checks": [{"name": c, "run": c} for c in merged.get("fast_loop", [])],
        "contract_e2e": merged.get("contract_e2e", []), "robust": merged.get("robust", []),
        "protected_tests": [{"path": p, "why": "a protected test of this project"} for p in merged["protected_tests"]],
        "high_risk_paths": merged.get("high_risk_paths", []),
        "own_paths": [*own.get("protected_tests", []), *own.get("high_risk_paths", [])],
        "tamper": {k: merged[f"tamper_{k}"] for k in TAMPER},
        **{k: merged.get(k, "") for k in ("run_test", "ran_nothing", "ran_something", "did_not_build", "fix_commits")},
    }
    for pattern in [p for k in TAMPER[2:] for p in cfg["tamper"][k]] + [cfg[k] for k in ("ran_nothing", "ran_something", "did_not_build", "fix_commits")]:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise UsageError(f"{source}: {pattern!r} is not a regular expression: {exc}") from None
    return cfg, f"{source} on preset {preset}" if text is not None else f"preset {preset} (no {CONFIG})"
