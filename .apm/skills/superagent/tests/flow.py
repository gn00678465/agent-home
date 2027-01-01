"""A project that has the verification flow, and the records a stage collects on its way through it."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

CONFIG = {
    "preset": "python", "max_probe_rounds": "2", "fast_loop": [], "ran_nothing": "", "ran_something": "", "fix_commits": "",
    "protected_tests": ["contract/**"], "high_risk_paths": ["auth/**"],
    "tamper_test_files": ["tests/**"], "tamper_functions": [r"^def (test_\w+)"], "tamper_assertions": [r"^\s*assert\b"], "tamper_skips": [r"\bskip\b"],
}


def yaml(config: dict[str, Any]) -> str:
    out = ""
    for key, value in config.items():
        if not isinstance(value, list):
            out += f"{key}: {json.dumps(str(value))}\n"
            continue
        out += f"{key}:\n"
        for item in value:
            if isinstance(item, dict):
                first = next(iter(item))
                out += f"  - {first}: {json.dumps(item[first])}\n    paths:\n" + "".join(f"      - {json.dumps(p)}\n" for p in item["paths"])
            else:
                out += f"  - {json.dumps(item)}\n"
    return out


SETTINGS_FILES = ("contract/keep.txt", "tests/keep.txt", "auth/keep.txt")


def git(project: Path, *argv: str) -> str:
    return subprocess.run(["git", "-C", str(project), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *argv],
                          check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def install(project: Path, **config: Any) -> str:
    """Commit the flow on the project's default branch and return that commit."""
    (project / "VERIFY.yaml").write_text(yaml({**CONFIG, **config}), encoding="utf-8")
    (project / "verification").mkdir(exist_ok=True)
    (project / "verification/replay.json").write_text('{"classes": {}, "cases": []}', encoding="utf-8")
    # Every path the settings name has to exist, or the gate says the settings are out of date.
    for name in SETTINGS_FILES:
        (project / name).parent.mkdir(exist_ok=True)
        (project / name).touch()
    git(project, "checkout", "-q", "-B", "main")
    git(project, "add", "-A", "VERIFY.yaml", "verification", *SETTINGS_FILES)
    git(project, "commit", "-q", "-m", "verification flow")
    return git(project, "rev-parse", "HEAD")


@lru_cache(maxsize=None)
def _demo() -> tempfile.TemporaryDirectory:
    folder = tempfile.TemporaryDirectory()
    git(Path(folder.name), "init", "-q")
    git(Path(folder.name), "remote", "add", "origin", "git@github.com:own/demo.git")
    install(Path(folder.name))
    return folder


def copy_demo(project: Path) -> None:
    """own/demo with the flow on main. Built once per run: a copy is much cheaper than six git commands per test."""
    shutil.copytree(_demo().name, project, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.sample"))


def fill_contract(brief: Path, risk: str = "low") -> None:
    """Fill what stage-new leaves for a person: the contract, and `none` for the CI this project does not have."""
    text = brief.read_text(encoding="utf-8")
    text = re.sub(r"^```proof-commands\n<填寫.*?^```", "```proof-commands\ntrue\n```", text, flags=re.M | re.S)
    text = re.sub(r"^```risk\n.*?^```", f"```risk\n{risk}\n```", text, flags=re.M | re.S)
    text = re.sub(r"<填寫[^>]*>", "輸入是數字，輸出是它的兩倍，例如 2 得到 4。", text)
    brief.write_text(text.replace("```ci\n```", "```ci\nnone: demo\n```"), encoding="utf-8")


def contract_hash(brief: Path) -> str:
    section = brief.read_text(encoding="utf-8").partition("## Proof Contract\n")[2]
    return hashlib.sha256(re.split(r"^#{1,6}\s", section, maxsplit=1, flags=re.M)[0].strip().encode()).hexdigest()


def lock_contract(repo: Any, stage: str) -> None:
    """What dispatching the writer does."""
    with repo.lock():
        state = repo.load_state()
        rec = state["stages"][stage]
        rec.setdefault("contract_sha256", contract_hash(Path(rec["brief_path"])))
        repo.save_state(state)


def give_proof(repo: Any, stage: str, commit: str, **fields: Any) -> Path:
    """What `verify-proof` leaves behind for a commit whose checks passed."""
    folder = repo.stage_dir(stage) / "proof"
    folder.mkdir(exist_ok=True)
    path = folder / f"proof-{len(list(folder.glob('proof-*.json'))) + 1:04d}.json"
    path.write_text(json.dumps({
        "commit": commit, "dirty": False, "pass": True, "finished_at": "2026-01-01T00:00:00Z",
        "contract": {"sha256": repo.load_state()["stages"][stage].get("contract_sha256"), "problems": []},
        "static_check": {"pass": True, "seconds": 10}, "contract_e2e": {"pass": True, "seconds": 20},
        "tamper_check": {"flags": []}, "risk": {"tier": "low", "reasons": []}, "probe": {"required": False, "reasons": []}, **fields}),
        encoding="utf-8")
    return path
