"""Which version of the engine made a result: a hash of its files, so an installed copy and a checkout of one commit are equal.

A project's CI pins the engine by a full commit SHA in its workflow files. The merge gate compares that one with the local one.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from .change import decode, matches

SKILL = Path(__file__).resolve().parents[2]
SOURCE = ".apm/skills/superagent"  # where the skill is in its own repository
CHECKOUT = ".verify-engine"  # where a project's CI puts it
# What decides a result. The rest of superagent can change without changing what CI says.
FILES = ["scripts/verify_engine.py", *(f"scripts/sa/{n}.py" for n in ("change", "engine", "engine_version", "expectations", "loop_tables", "post_merge", "tamper_guard", "verify_yaml")),
         "references/presets/*.yaml"]


def git(repo: Path, *args: str, text: str | None = None) -> bytes | None:
    done = subprocess.run(["git", "-C", str(repo), *args], input=text.encode("utf-8") if text is not None else None,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return None if done.returncode else done.stdout


def digest(files: dict[str, str]) -> str:
    return hashlib.sha256("\0".join(f"{p}\0{files[p]}" for p in sorted(files)).encode("utf-8")).hexdigest()


def digest_at(commit: str, repo: Path = SKILL) -> str | None:
    """The version at `commit` of the repository this skill comes from; None when that commit is not on this machine."""
    top = git(repo, "rev-parse", "--show-toplevel")
    listing = git(Path(decode(top).strip()), "ls-tree", "-r", "-z", "--name-only", commit, "--", SOURCE) if top else None
    if not listing:
        return None
    root = Path(decode(top).strip())
    paths = [p for p in decode(listing).split("\0") if matches(p.removeprefix(f"{SOURCE}/"), FILES)]
    blobs = {p: git(root, "cat-file", "blob", f"{commit}:{p}") for p in paths}
    if not blobs or None in blobs.values():
        return None
    return digest({p.removeprefix(f"{SOURCE}/"): decode(raw) for p, raw in blobs.items()})


@lru_cache(maxsize=None)
def local_version() -> dict[str, Any]:
    """`commit` is given only when the files are the ones of that commit; an installed copy can be older than its repository."""
    here = digest({p.relative_to(SKILL).as_posix(): decode(p.read_bytes()) for pattern in FILES for p in SKILL.glob(pattern)})
    head = git(SKILL, "rev-parse", "HEAD")
    commit = decode(head).strip() if head else None
    return {"digest": here, "commit": commit if commit and digest_at(commit) == here else None}


def describe(version: dict[str, Any]) -> str:
    return version["digest"][:12] + (f" (commit {version['commit'][:12]})" if version.get("commit") else "")


def pins(workflows: dict[str, str]) -> dict[str, str]:
    """The `ref` of every step that checks the engine out, per workflow file and line."""
    found = {}
    for path, text in workflows.items():
        starts = [m.start() for m in re.finditer(r"^[ \t]*- ", text, re.M)] + [len(text)]
        for start, end in zip(starts, starts[1:]):
            step = text[start:end]
            if re.search(rf"^[ \t]*path:[ \t]*['\"]?{re.escape(CHECKOUT)}/?['\"]?[ \t]*(?:#.*)?$", step, re.M):
                ref = re.search(r"^[ \t]*ref:[ \t]*['\"]?([^\s'\"#]+)", step, re.M)
                found[f"{path}:{text.count(chr(10), 0, start) + 1}"] = ref.group(1) if ref else ""
    return found


def compare(workflows: dict[str, str], used: dict[str, Any], repo: Path = SKILL) -> list[str]:
    """What a person has to know before trusting that CI judged the change the way this machine did."""
    found = pins(workflows)
    notes = [f"{where} does not pin the engine to a full commit SHA" for where, ref in found.items() if not re.fullmatch(r"[0-9a-f]{40}", ref)]
    refs = list(dict.fromkeys(r for r in found.values() if re.fullmatch(r"[0-9a-f]{40}", r)))
    if len(refs) > 1:
        notes.append(f"the workflows pin {len(refs)} versions of the engine: {', '.join(r[:12] for r in refs)}")
    for ref in refs:
        there = digest_at(ref, repo)
        if there is None:
            notes.append(f"CI uses the engine of commit {ref[:12]}, which is not on this machine, so the versions are not compared; "
                         f"run `git -C {repo.as_posix()} fetch origin {ref}`")
        elif there != used.get("digest"):
            notes.append(f"CI uses another version of the engine ({ref[:12]}, files {there[:12]}) than this machine ({describe(used)}); "
                         "their results can differ")
    return notes
