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
from .constants import ROUTER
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
ENTRY_RE = re.compile(r"- ([^\s(]+) \(.+\)((?: \[[^\]]+\])+): (\S.*)")
TAG_KEYS = ("關鍵字", "remote", "docs", "reference")


def _first_line(text: str | None, limit: int = 48) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    head = lines[0] if lines else ""
    return head if len(head) <= limit else head[: limit - 1] + "…"


def format_age(updated_iso: str | None, now: datetime | None = None) -> str:
    dt = parse_iso(updated_iso)
    if not dt:
        return "-"
    secs = max(0, int(((now or utc_now()) - dt).total_seconds()))
    if secs < 3600:
        return f"{max(1, secs // 60)}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


def unresolved_asks(posts: list[dict[str, Any]], stage: str, attempt: int, workers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Worker `ask` posts still waiting: the Coordinator has not replied to the ask or to that worker's later posts, and
    the worker has neither reported `done` since nor been closed. A broadcast ruling answers nobody."""
    scoped = [p for p in posts if p.get("stage") == stage and int(p.get("attempt", 1)) == attempt]
    author = {p["seq"]: p.get("from") for p in scoped}
    closed = {w.get("id") for w in workers if w.get("status") == "closed"}

    def settles(p: dict[str, Any], ask: dict[str, Any]) -> bool:
        if p["seq"] <= ask["seq"]:
            return False
        if p.get("from") == ask["from"]:
            return p.get("kind") == "done"
        ref = p.get("reply_to") or 0
        return (p.get("from") == ROUTER and p.get("kind") in ("answer", "ruling")
                and ref >= ask["seq"] and author.get(ref) == ask["from"])

    return [{"seq": a["seq"], "from": a.get("from"), "text": _first_line(a.get("text"))} for a in scoped
            if a.get("kind") == "ask" and a.get("from") != ROUTER and a["from"] not in closed
            and not any(settles(p, a) for p in scoped)]


def recent_rulings(posts: list[dict[str, Any]], stage: str, attempt: int, limit: int = 3) -> list[dict[str, Any]]:
    scoped = [p for p in posts if p.get("stage") == stage and int(p.get("attempt", 1)) == attempt and p.get("kind") == "ruling"]
    return [
        {"seq": p["seq"], "text": _first_line(p.get("text"), 60), "owner_ack": p.get("owner_ack")}
        for p in scoped[-limit:]
    ]


def repo_index(home: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    """store key -> name and path from repos.local.md (`- <name> (...) [...] [remote: <url>]: <path>`), and the malformed lines."""
    listing = home / "repos.local.md"
    index: dict[str, dict[str, str]] = {}
    warnings: list[str] = []
    if not listing.is_file():
        return index, warnings
    lines = listing.read_text(encoding="utf-8").splitlines()
    references = {m[1] for m in map(ENTRY_RE.fullmatch, map(str.rstrip, lines)) if m and "[reference]" in m[2]}
    for no, line in enumerate(lines, 1):
        if not line.strip() or line.startswith(("#", "@")):
            continue
        entry = ENTRY_RE.fullmatch(line.rstrip())
        if not entry:
            warnings.append(f"⚠️ repos.local.md 第 {no} 行格式不符，已略過：{_first_line(line)}"
                            "（應為 `- <名稱> (<說明>) [<標籤>]: <路徑>`）")
            continue
        name, tags, path = entry.groups()
        for tag in re.findall(r"\[([^\]]+)\]", tags):
            key, _, value = (part.strip() for part in tag.partition(":"))
            if key not in TAG_KEYS:
                warnings.append(f"⚠️ repos.local.md 第 {no} 行有不認得的標籤：[{_first_line(tag)}]（可用：{'、'.join(TAG_KEYS)}）")
            elif key == "docs" and not value:
                warnings.append(f"⚠️ repos.local.md 第 {no} 行的 docs 沒有寫路徑")
            elif key == "reference" and value in references:
                continue
            elif key in ("docs", "reference") and not Path(value or path).expanduser().exists():
                hint = "，也沒有同名的 [reference] 條目" if key == "reference" and value else ""
                warnings.append(f"⚠️ repos.local.md 第 {no} 行的 {key} 路徑不存在{hint}：{value or path}")
        remote = REMOTE_RE.search(line)
        index[store_key(remote.group(1) if remote else None, Path(path).name)] = {"name": name, "path": path}
    return index, warnings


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
    attempt = int(rec.get("attempt", 1))
    objections = evaluate_objections(posts, stage, attempt)["unresolved"]
    asks = unresolved_asks(posts, stage, attempt, workers)
    if stopped.startswith("halted") or any(o["requires_owner_ack"] for o in objections) or asks:
        return "owner"
    active = [w for w in workers if w.get("status") == "active"]
    # watch clears alert_count as soon as the worker makes progress, so a non-zero count is a current stall.
    if stopped or any(int(w.get("alert_count") or 0) for w in active):
        return "stuck"
    if not active and gate_closable(rec):
        return "merge"
    if active:
        return "running"
    # A ready worker has reported; the next move (verify-gate, review, close-worker) is the Coordinator's.
    return "review" if any(w.get("status") == "ready" for w in workers) else "idle"


def stage_next_summary(rec: dict[str, Any], light: str, asks: list[dict[str, Any]],
                       objections: list[dict[str, Any]], workers: list[dict[str, Any]]) -> str:
    if objections:
        o = objections[-1]
        return f"異議#{o['seq']}: {_first_line(o.get('text'), 32)}"
    if asks:
        a = asks[-1]
        return f"問#{a['seq']}: {a['text']}"
    if light == "owner":
        return stopped_status(rec) or "待 Owner 拍板"
    if light == "stuck":
        return stopped_status(rec) or "member 卡住，需 diagnose"
    if light == "merge":
        commit = (rec.get("last_gate") or {}).get("commit") or ""
        return f"待合併 {commit}".strip()
    if light == "review":
        return "待跑 verify-gate / 審查"
    if light == "running":
        active_ids = [w.get("id") or w.get("role") or "worker" for w in workers if w.get("status") == "active"]
        return f"{active_ids[0]} 執行中" if active_ids else "執行中"
    return "閒置（可用 recall 查最後對話）"


def last_update(state: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> str | None:
    """The newest work event. File mtimes would only show the watcher's own ticks."""
    stamps = [p.get("time") for p in posts]
    for rec in (state.get("stages") or {}).values():
        stamps += [rec.get("created_at"), (rec.get("last_gate") or {}).get("at")]
    for w in (members.get("workers") or {}).values():
        stamps += [w.get(k) for k in ("started_at", "last_progress_at", "completed_at", "closed_at")]
    times: list[datetime] = [t for t in (parse_iso(s) for s in stamps) if t]
    return iso_str(max(times)) if times else None


def stage_last_update(rec: dict[str, Any], workers: list[dict[str, Any]], posts: list[dict[str, Any]], stage: str) -> str | None:
    stamps = [rec.get("created_at"), (rec.get("last_gate") or {}).get("at")]
    stamps += [p.get("time") for p in posts if p.get("stage") == stage]
    for w in workers:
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
        router_last_read = int((members.get("router") or {}).get("last_read_seq", 0))
        router_unread = sum(1 for p in posts if p["seq"] > router_last_read and ROUTER in (p.get("to") or []))
        now = utc_now()
        stages = []
        for name, rec in (state.get("stages") or {}).items():
            if rec.get("closed"):
                continue
            mine = [w for w in workers if w.get("stage") == name]
            attempt = int(rec.get("attempt", 1))
            light = stage_light(rec, mine, posts, name)
            asks = unresolved_asks(posts, name, attempt, mine)
            objs = evaluate_objections(posts, name, attempt)["unresolved"]
            s_updated = stage_last_update(rec, mine, posts, name)
            stages.append({
                "stage": name,
                "goal": rec.get("goal") or "",
                "round": int(rec.get("round", 1)),
                "light": light,
                "active_workers": sum(1 for w in mine if w.get("status") == "active"),
                "last_gate_commit": (rec.get("last_gate") or {}).get("commit") if (rec.get("last_gate") or {}).get("pass") else None,
                "unresolved_asks": asks,
                "unresolved_objections": [{"seq": o["seq"], "text": _first_line(o.get("text"))} for o in objs],
                "recent_rulings": recent_rulings(posts, name, attempt),
                "next": stage_next_summary(rec, light, asks, objs, mine),
                "updated_at": s_updated,
                "idle_age": format_age(s_updated, now),
            })
    except (OSError, ValueError, KeyError, AttributeError) as exc:
        # One unreadable store (a post being appended, a hand edit) must not hide the other projects.
        return {**row, "error": str(exc)}
    priority = list(LIGHTS)
    active_stage = state.get("active_stage")
    stages.sort(key=lambda s: (priority.index(s["light"]), s["stage"] != active_stage, s["stage"]))
    top = stages[0] if stages else None
    updated = last_update(state, members, posts)
    return {
        **row,
        **git_summary(path),
        "stage": top["stage"] if top else None,
        "goal": top["goal"] if top else None,
        "round": top["round"] if top else None,
        "light": top["light"] if top else "idle",
        "next": top["next"] if top else "閒置",
        "active_workers": sum(s["active_workers"] for s in stages),
        "router_unread": router_unread,
        "open_stages": stages,
        "updated_at": updated,
        "idle_age": format_age(updated, now),
    }


def collect(home: Path) -> dict[str, Any]:
    root = home / ".superagent"
    index, warnings = repo_index(home)
    stores = sorted(d for d in root.iterdir() if (d / "state.json").is_file()) if root.is_dir() else []
    return {"generated_at": iso_str(utc_now()), "home": str(home), "warnings": warnings, "projects": [project_row(s, index) for s in stores]}


def format_row(r: dict[str, Any]) -> str:
    if r.get("error"):
        return f"{r['name']} | 讀取失敗：{r['error']}"
    stage = f"{r['stage']} r{r['round']}" if r["stage"] else "-"
    if len(r["open_stages"]) > 1:
        stage += f" (+{len(r['open_stages']) - 1})"
    trees = "?" if r["worktrees"] is None else r["worktrees"]
    unread = f" unread={r['router_unread']}" if r.get("router_unread") else ""
    age = r.get("idle_age") or "-"
    nxt = r.get("next") or "-"
    return (f"{r['name']} | {r['branch'] or '?'} wt={trees} | {stage} | active={r['active_workers']}{unread} | "
            f"{LIGHTS[r['light']]} | {age} | {nxt}")


def format_detail(r: dict[str, Any]) -> list[str]:
    lines = [format_row(r)]
    if r.get("error"):
        return lines
    if r.get("path"):
        lines.append(f"  path: {r['path']}")
    for s in r.get("open_stages") or []:
        gate = f"gate={s['last_gate_commit']}" if s.get("last_gate_commit") else "gate=pending"
        lines.append(f"  - [{s['stage']} r{s['round']}] {LIGHTS[s['light']]} ({s['idle_age']}) | {gate} | {s['next']}")
        if s.get("goal"):
            lines.append(f"      goal: {s['goal']}")
        for a in s.get("unresolved_asks") or []:
            lines.append(f"      ask #{a['seq']}: {a['text']}")
        for o in s.get("unresolved_objections") or []:
            lines.append(f"      objection #{o['seq']}: {o['text']}")
        for ru in s.get("recent_rulings") or []:
            ack = f" [owner_ack: {ru['owner_ack']}]" if ru.get("owner_ack") else ""
            lines.append(f"      ruling #{ru['seq']}: {ru['text']}{ack}")
    return lines


def cmd_overview(args: argparse.Namespace) -> int:
    home = superagent_home()
    detail = getattr(args, "detail", False)
    while True:
        data = collect(home)
        if args.json:
            lines = [json.dumps(data, ensure_ascii=False)]
        elif detail:
            lines = [ln for r in data["projects"] for ln in format_detail(r)] or [f"{home / '.superagent'} 沒有任何專案紀錄。"]
        else:
            lines = [format_row(r) for r in data["projects"]] or [f"{home / '.superagent'} 沒有任何專案紀錄。"]
        if not args.json:
            lines += data["warnings"]
        if args.watch is None:
            return emit(args, data, lines)
        if not args.json and sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print("\n".join(lines), flush=True)
        try:
            time.sleep(args.watch)
        except KeyboardInterrupt:
            return 0
