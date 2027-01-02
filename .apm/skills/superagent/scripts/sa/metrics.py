"""One measurement line per merged PR, in the same six fields as the baseline.

The file belongs to this machine (`<home>/.superagent/machine.json`: {"metrics_file": "<path>"}), not to a project.
Without it nothing is written. Measuring never stops a stage from closing.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Iterator

from .engine import register_at
from .proof import finished_probes, read_proofs, rules_ref
from .store import Repo, iso_str, parse_iso, read_json, run_cmd, utc_now

SLUG_RE = re.compile(r"(?:^|[@/])github\.com(?::\d+/|[:/])([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
FINDING_RE = re.compile(r"^(?:#{3,}\s|\d+[.、)]\s)", re.M)
REVERT_WINDOW = timedelta(days=7)
LOCK_WAIT_SEC = 10.0
UI_BRIEF = "brief-ui-review.md"  # looks at the screens, not at the change


def metrics_file(home: Path) -> Path | None:
    value = read_json(home / ".superagent" / "machine.json", {}).get("metrics_file")
    return Path(value).expanduser() if value else None


def _gh(path: str, jq: str) -> list[Any]:
    res = run_cmd(["gh", "api", "--paginate", path, "--jq", jq], timeout=60.0)
    if not res["ok"]:
        raise RuntimeError(res["stderr"].strip() or res["stdout"].strip() or "gh failed")
    return [json.loads(ln) for ln in res["stdout"].splitlines() if ln.strip()]


def _seconds(start: str | None, end: str | None) -> float | None:
    a, b = parse_iso(start), parse_iso(end)
    return round((b - a).total_seconds(), 1) if a and b else None


def merged_pr(slug: str, commit: str) -> dict[str, Any] | None:
    prs = _gh(f"repos/{slug}/commits/{commit}/pulls", ".[] | select(.merged_at != null) | {number, merged_at, merge_commit_sha} | @json")
    return prs[-1] if prs else None


def blocking_findings(report: str) -> int:
    text = Path(report).read_text(encoding="utf-8", errors="replace")
    section = re.search(r"^## 擋合併的問題[ \t]*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return max(1, len(FINDING_RE.findall(section.group(1)))) if section else 1


def build_row(rec: dict[str, Any], files: Path, posts: list[dict[str, Any]], slug: str, pr: dict[str, Any]) -> dict[str, Any]:
    gate = rec["last_gate"]
    # Older proofs ran one command after another and have no total.
    loops = [p.get("seconds") or p["static_check"]["seconds"] + p["contract_e2e"]["seconds"] for p in read_proofs(files / "proof")
             if p.get("static_check") and p.get("contract_e2e")]
    runs = _gh(f"repos/{slug}/commits/{gate['commit']}/check-runs?per_page=100&filter=latest",
               ".check_runs[] | select(.conclusion == \"success\") | {started_at, completed_at} | @json")
    ready = _gh(f"repos/{slug}/issues/{pr['number']}/timeline?per_page=100", ".[] | select(.event == \"ready_for_review\") | .created_at | @json")
    writers = {wid for wid, w in rec["closed"]["workers"].items() if w.get("kind") == "write" and w.get("role") != "brief"}
    done = next((p["time"] for p in posts if p.get("stage") == rec["stage"] and p.get("kind") == "done" and p.get("from") in writers), None)
    to_ready = _seconds(done, ready[-1] if ready else pr["merged_at"])
    # Reports moved into the archive together with the stage folder.
    # A check counts by its verdict, also when it was dispatched with a brief of its own and the gate knows nothing of it.
    asked = {p["worker_id"]: p for p in rec.get("probes") or []}
    others = [{"worker_id": wid, "report": w["report_path"]} for wid, w in rec["closed"]["workers"].items()
              if wid not in asked and w.get("kind") == "review" and w.get("report_path") and Path(str(w.get("brief_path"))).name != UI_BRIEF]
    moved = {(name := Path(p["report"]).name): {**p, "report": str(files / name)} for p in [*others, *asked.values()]}
    probes = finished_probes({**rec, "probes": list(moved.values())})
    dismissed = bool(gate.get("probe_unreproduced"))
    failed = [p for p in probes if p["verdict"] == "FAIL"]
    return {
        "pr_id": f"{slug}#{pr['number']}", "mode": "proof_driven", "risk_tier": "high" if probes else gate.get("risk_tier"),
        "timing": {"t_loop_sec": round(median(loops), 1) if loops else None,
                   "t_ci_sec": _seconds(min(r["started_at"] for r in runs), max(r["completed_at"] for r in runs)) if runs else None,
                   "t_merge_min": round(to_ready / 60, 1) if to_ready is not None else None},
        # Tokens are in the members' session logs, which no gate reads; the baseline's script fills them in.
        "cross_model": {"rounds": len(probes), "tokens": None, "tokens_detail": None,
                        "p0_found": sum(blocking_findings(p["report"]) for p in (failed[:-1] if dismissed else failed)),
                        "false_positive_nits": blocking_findings(failed[-1]["report"]) if dismissed and failed else 0},
        "quality_and_human": {"human_review_min": None, "human_bugfix_min": None, "tamper_flags": gate.get("tamper_flags"),
                              "reverted_within_7d": None, "escaped_bugs": None},
        "extra": {"stage": rec["stage"], "commit": gate["commit"], "merge_commit": pr["merge_commit_sha"], "merged": pr["merged_at"],
                  "first_done": done, "ready": ready[-1] if ready else None, "ready_basis": "ready_for_review" if ready else "merged",
                  "local_checks": len(loops), "owner_ack": gate.get("probe_owner_ack")},
    }


def reverted(project: Path, ref: str, merge_commit: str, merged: datetime) -> bool:
    res = run_cmd(["git", "-C", str(project), "log", ref, f"--since={iso_str(merged)}", f"--until={iso_str(merged + REVERT_WINDOW)}",
                   "--fixed-strings", f"--grep=This reverts commit {merge_commit}", "--format=%H"], timeout=30.0)
    if not res["ok"]:
        raise RuntimeError(res["stderr"].strip())
    return bool(res["stdout"].strip())


def escaped(project: Path, ref: str) -> Counter[str]:
    """Problems found after the merge, per PR that caused them, from the project's register."""
    return Counter(str(c.get("pull_request")) for c in register_at(ref, ref, project)["cases"] if c.get("found") != "review")


def backfill(rows: list[dict[str, Any]], project: Path, slug: str, now: datetime) -> int:
    """What only time tells: was the PR reverted within seven days, and how many of its problems were found later?"""
    n, ref = 0, rules_ref(project)
    found = escaped(project, ref)
    for row in rows:
        merged, quality = parse_iso((row.get("extra") or {}).get("merged")), row.get("quality_and_human") or {}
        if row.get("mode") != "proof_driven" or not row["pr_id"].startswith(f"{slug}#") or not merged:
            continue
        before = dict(quality)
        quality["escaped_bugs"] = found[row["pr_id"].rpartition("#")[2]]
        if quality.get("reverted_within_7d") is None and now - merged >= REVERT_WINDOW:
            quality["reverted_within_7d"] = reverted(project, ref, row["extra"]["merge_commit"], merged)
        n += quality != before
    return n


@contextlib.contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    """Projects have separate stores, so their own locks do not protect this shared file."""
    lock, deadline = path.with_name(path.name + ".lock"), time.monotonic() + LOCK_WAIT_SEC
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            if time.monotonic() > deadline:
                raise RuntimeError(f"{lock} is held; delete it when no stage-close is running") from None
            time.sleep(0.1)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def record_merge(repo: Repo, rec: dict[str, Any], adir: Path) -> str | None:
    """Write this stage's line once; a rerun finds it and only fills in what has become known."""
    target = metrics_file(repo.home)
    commit = (rec.get("last_gate") or {}).get("commit")
    if target is None or not commit:
        return None
    found = SLUG_RE.search(run_cmd(["git", "-C", str(repo.project), "remote", "get-url", "origin"], timeout=5.0)["stdout"].strip())
    if not found:
        return None
    slug = found.group(1)
    full = run_cmd(["git", "-C", str(repo.project), "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"], timeout=5.0)
    rec = {**rec, "last_gate": {**rec["last_gate"], "commit": full["stdout"].strip() or commit}}
    pr = merged_pr(slug, rec["last_gate"]["commit"])
    if pr is None:
        return f"metrics: no merged PR holds {commit}; nothing written"
    row = build_row(rec, adir / "files", repo.read_board(), slug, pr)
    target.parent.mkdir(parents=True, exist_ok=True)
    with _file_lock(target):
        rows = [json.loads(ln) for ln in target.read_text(encoding="utf-8").splitlines() if ln.strip()] if target.exists() else []
        known = any(r.get("pr_id") == row["pr_id"] and r.get("mode") == row["mode"] for r in rows)
        if not known:
            rows.append(row)
        filled = backfill(rows, repo.project, slug, utc_now())
        if not known or filled:
            partial = target.with_name(target.name + ".part")
            partial.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
            os.replace(partial, target)
    return f"metrics: {row['pr_id']} {'already written' if known else 'written'} to {target}" + (f"; {filled} older row(s) filled in" if filled else "")
