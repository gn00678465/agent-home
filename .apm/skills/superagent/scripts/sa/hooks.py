"""Stop hook for workers: block ending a turn while the board expects something from the worker.

agy swarm does this inside the harness; here the worker's CLI calls `hook-stop` at turn end (claude via --settings).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .ade import detect_router
from .board import cli_cmd
from .constants import ROUTER
from .store import Repo, atomic_write_json, read_json, superagent_home

# Posts that hand the worker work or require confirmation; after one of these the worker owes a post before stopping.
NEEDS_REPLY = ("brief", "answer", "ruling")


def stop_decision(repo: Repo, wid: str) -> str | None:
    """The reason to block, or None to let the turn end. Caller holds the lock."""
    members = repo.load_members()
    w = (members.get("workers") or {}).get(wid)
    if not w or w.get("status") != "active":
        return None
    posts = repo.read_board()
    head = posts[-1]["seq"] if posts else 0
    last_read, last_post = int(w.get("last_read_seq", 0)), int(w.get("last_post_seq", 0))
    unread = [p["seq"] for p in posts if p["seq"] > last_read and wid in p.get("to", [])]
    owed_posts = [p for p in posts if wid in p.get("to", []) and p.get("kind") in NEEDS_REPLY and p["seq"] > last_post]
    if not unread and not owed_posts:
        return None
    # Block once per board state, like swarm's last_park_blocked_seq; a repeat stop falls through to watch.
    key = f"{head}:{last_post}:{last_read}"
    if w.get("last_stop_block_key") == key:
        return None
    w["last_stop_block_key"] = key
    repo.save_members(members)
    if unread:
        return f"[superagent] board 上有給你的新訊息 #{', #'.join(map(str, unread))}，先讀再決定：{cli_cmd('read', repo, '--as', wid)}"
    latest_owed = owed_posts[-1]
    if latest_owed.get("kind") == "ruling" and wid in (latest_owed.get("require_ack_from") or []):
        rseq = str(latest_owed["seq"])
        ack_cmd = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "note", "--reply-to", rseq, "--text", "同意裁定")
        obj_cmd = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "objection", "--reply-to", rseq, "--text", "<反駁理由>")
        return f"[superagent] 你尚未回應 ruling #{rseq}。同意請執行：{ack_cmd}；若反駁請執行：{obj_cmd}"
    report = w.get("report_path", "<報告>")
    return ("[superagent] 你還沒在 board 回報。完成了就執行："
            f"{cli_cmd('post', repo, '--as', wid, '--to', ROUTER, '--kind', 'done', '--file', report)}；"
            f"需要 Router 決定就用 --kind ask，要反駁裁定或設計就用 --kind objection，然後再結束。")


def cmd_hook_stop(args: argparse.Namespace) -> int:
    if not sys.stdin.isatty():
        sys.stdin.read()  # the CLI's hook payload; the decision only needs the board
    # A hook error must never trap the worker: fail open and leave it to watch.
    try:
        repo = Repo(args.project)
        with repo.lock():
            reason = stop_decision(repo, args.as_)
    except Exception as exc:  # noqa: BLE001
        print(f"superagent hook-stop: {exc}", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    return 0


def router_dialog_decision(endpoint: dict[str, Any]) -> str | None:
    """The reason to refuse a Router's dialog tool, or None. A dialog holds the terminal `blocked`, and hc refuses
    every push until someone answers: a Router once sat 12 hours in AskUserQuestion while its worker's posts bounced."""
    if not endpoint.get("ref"):
        return None
    busy = []
    for path in sorted((superagent_home() / ".superagent").glob("*/members.json")):
        members = read_json(path, {})
        router = members.get("router") or {}
        if (router.get("ade"), router.get("ref")) != (endpoint.get("ade"), endpoint["ref"]):
            continue
        active = sorted(w for w, rec in (members.get("workers") or {}).items() if rec.get("status") == "active")
        if active:
            busy.append(f"{path.parent.name}: {', '.join(active)}")
    if not busy:
        return None
    return (f"[superagent] 還有 active worker（{'；'.join(busy)}）。對話框開著時 hc 會拒收所有推送，worker 之後的 post 都進不來。"
            "改用一般文字向 Owner 提問，然後結束回合。")


def cmd_hook_router_dialog(args: argparse.Namespace) -> int:
    if not sys.stdin.isatty():
        sys.stdin.read()  # the CLI's hook payload; the decision only needs the stores
    try:  # fail open: a broken hook must not take the Router's tools away
        reason = router_dialog_decision(detect_router())
    except Exception as exc:  # noqa: BLE001
        print(f"superagent hook-router-dialog: {exc}", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}, ensure_ascii=False))
    return 0


def write_claude_settings(repo: Repo, wid: str, path: Path) -> Path:
    settings: dict[str, Any] = {"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": cli_cmd("hook-stop", repo, "--as", wid), "timeout": 30}]}]}}
    atomic_write_json(path, settings)
    return path
