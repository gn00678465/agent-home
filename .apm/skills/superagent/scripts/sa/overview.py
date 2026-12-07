"""One line per project across every store under <home>/.superagent/, read without any LLM context."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .board import evaluate_objections
from .stage import gate_closable, stopped_status
from .store import emit, iso_str, parse_iso, read_json, run_cmd, store_key, superagent_home, utc_now

# Highest priority first: a project with several open stages shows the one that most needs attention.
LIGHTS = {
    "owner": "🟣 待 Owner 拍板",
    "stuck": "🔴 卡住/ROUND_LIMIT",
    "merge": "🟢 已過 verify-gate 待合併",
    "review": "🟡 待驗收",
    "running": "🔵 執行中",
    "idle": "⚪ 閒置",
}
REMOTE_RE = re.compile(r"\[remote:\s*([^\]]+?)\s*\]")


def repo_index(home: Path) -> dict[str, dict[str, str]]:
    """store key -> name and path from repos.local.md (`- <name> (...) [...] [remote: <url>]: <path>`)."""
    listing = home / "repos.local.md"
    index: dict[str, dict[str, str]] = {}
    if not listing.is_file():
        return index
    for line in listing.read_text(encoding="utf-8").splitlines():
        if not line.startswith("- ") or "]: " not in line:
            continue
        name, path = line[2:].split()[0], line.rsplit("]: ", 1)[1].strip()
        remote = REMOTE_RE.search(line)
        index[store_key(remote.group(1) if remote else None, Path(path).name)] = {"name": name, "path": path}
    return index


def git_summary(path: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {"path": path, "branch": None, "worktrees": None}
    if not path or not Path(path).is_dir():
        return out
    status = run_cmd(["git", "-C", path, "status", "-sb"], timeout=10.0)
    if status["ok"] and status["stdout"].startswith("## "):
        head = status["stdout"].splitlines()[0][3:]
        out["branch"] = head.removeprefix("No commits yet on ").split("...")[0].split(" [")[0]
    trees = run_cmd(["git", "-C", path, "worktree", "list"], timeout=10.0)
    if trees["ok"]:
        out["worktrees"] = sum(1 for ln in trees["stdout"].splitlines() if ln.strip())
    return out


def stage_light(rec: dict[str, Any], workers: list[dict[str, Any]], posts: list[dict[str, Any]], stage: str) -> str:
    stopped = stopped_status(rec) or ""
    objections = evaluate_objections(posts, stage, int(rec.get("attempt", 1)))["unresolved"]
    if stopped.startswith("halted") or any(o["requires_owner_ack"] for o in objections):
        return "owner"
    active = [w for w in workers if w.get("status") == "active"]
    # watch clears alert_count as soon as the worker makes progress, so a non-zero count is a current stall.
    if stopped or any(int(w.get("alert_count") or 0) for w in active):
        return "stuck"
    if not active and gate_closable(rec):
        return "merge"
    if active:
        return "running"
    # A ready worker has reported; the next move (verify-gate, review, close-worker) is the Router's.
    return "review" if any(w.get("status") == "ready" for w in workers) else "idle"


def last_update(state: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> str | None:
    """The newest work event. File mtimes would only show the watcher's own ticks."""
    stamps = [p.get("time") for p in posts]
    for rec in (state.get("stages") or {}).values():
        stamps += [rec.get("created_at"), (rec.get("last_gate") or {}).get("at")]
    for w in (members.get("workers") or {}).values():
        stamps += [w.get(k) for k in ("started_at", "last_progress_at", "completed_at", "closed_at")]
    times: list[datetime] = [t for t in (parse_iso(s) for s in stamps) if t]
    return iso_str(max(times)) if times else None


def project_row(store: Path, index: dict[str, dict[str, str]]) -> dict[str, Any]:
    known = index.get(store.name) or {}
    row: dict[str, Any] = {"key": store.name, "name": known.get("name") or store.name}
    try:
        state = read_json(store / "state.json", {})
        members = read_json(store / "members.json", {})
        board = store / "board.jsonl"
        posts = [json.loads(ln) for ln in board.read_text(encoding="utf-8").splitlines() if ln.strip()] \
            if board.is_file() else []
        path = known.get("path") or read_json(store / "config.json", {}).get("project_root")
        workers = list((members.get("workers") or {}).values())
        stages = []
        for name, rec in (state.get("stages") or {}).items():
            if rec.get("closed"):
                continue
            mine = [w for w in workers if w.get("stage") == name]
            stages.append({"stage": name, "round": int(rec.get("round", 1)), "light": stage_light(rec, mine, posts, name),
                           "active_workers": sum(1 for w in mine if w.get("status") == "active")})
    except (OSError, ValueError, KeyError, AttributeError) as exc:
        # One unreadable store (a post being appended, a hand edit) must not hide the other projects.
        return {**row, "error": str(exc)}
    priority = list(LIGHTS)
    active_stage = state.get("active_stage")
    stages.sort(key=lambda s: (priority.index(s["light"]), s["stage"] != active_stage, s["stage"]))
    top = stages[0] if stages else None
    return {**row, **git_summary(path), "stage": top["stage"] if top else None, "round": top["round"] if top else None,
            "light": top["light"] if top else "idle", "active_workers": sum(s["active_workers"] for s in stages),
            "open_stages": stages, "updated_at": last_update(state, members, posts)}


def collect(home: Path) -> dict[str, Any]:
    root = home / ".superagent"
    index = repo_index(home)
    stores = sorted(d for d in root.iterdir() if (d / "state.json").is_file()) if root.is_dir() else []
    return {"generated_at": iso_str(utc_now()), "home": str(home), "projects": [project_row(s, index) for s in stores]}


def format_row(r: dict[str, Any]) -> str:
    if r.get("error"):
        return f"{r['name']} | 讀取失敗：{r['error']}"
    stage = f"{r['stage']} r{r['round']}" if r["stage"] else "-"
    if len(r["open_stages"]) > 1:
        stage += f" (+{len(r['open_stages']) - 1})"
    trees = "?" if r["worktrees"] is None else r["worktrees"]
    updated = parse_iso(r["updated_at"])
    when = updated.astimezone().strftime("%m-%d %H:%M") if updated else "-"
    return (f"{r['name']} | {r['branch'] or '?'} wt={trees} | {stage} | active={r['active_workers']} | "
            f"{LIGHTS[r['light']]} | {when}")


def cmd_overview(args: argparse.Namespace) -> int:
    home = superagent_home()
    while True:
        data = collect(home)
        if args.json:
            lines = [json.dumps(data, ensure_ascii=False)]
        else:
            lines = [format_row(r) for r in data["projects"]] or [f"{home / '.superagent'} 沒有任何專案紀錄。"]
        if args.watch is None:
            return emit(args, data, lines)
        if not args.json and sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print("\n".join(lines), flush=True)
        try:
            time.sleep(args.watch)
        except KeyboardInterrupt:
            return 0
