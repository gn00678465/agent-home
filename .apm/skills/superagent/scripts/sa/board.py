"""The board: posts, push notices and the worker instructions that point at them."""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .adaptors import ADAPTORS
from .ade import notify
from .constants import ROUTER, WATCHER
from .store import SCRIPT, Repo, home_env_argv, iso_str, runner_argv, stage_phase, utc_now


# Budget for all of one `board` call's Orca queries together.
ORCA_QUERY_SEC = 10.0
LIVENESS = {"online": "在線", "disconnected": "斷線", "unknown": "狀態不明"}
NOT_CHECKED = ["hc 管理的終端機", "直接開的終端機或 IDE", "其他機器"]


class EscalationRequiredError(Exception):
    """Raised when the Coordinator attempts to self-close an escalated objection without Owner acknowledgement."""

    def __init__(self, seq: int, reason: str, message: str):
        super().__init__(message)
        self.seq = seq
        self.reason = reason


def member_endpoint(members: dict[str, Any], name: str) -> tuple[str | None, str | None]:
    if name == ROUTER:
        r = members.get("router") or {}
        return r.get("ade"), r.get("ref")
    w = (members.get("workers") or {}).get(name) or {}
    return w.get("ade"), w.get("backend_ref")


def mark_notified(rec: dict[str, Any], pushed_to: dict[str, Any], seq: int) -> None:
    """Advance the Coordinator's notice cursor, unless another one took over while the push was under way: that one was not told."""
    if all(rec.get(k) == pushed_to.get(k) for k in ("ade", "ref", "session")):
        rec["last_notified_seq"] = max(int(rec.get("last_notified_seq", 0)), seq)


def follow_new_refs(members: dict[str, Any], results: dict[str, dict[str, Any]]) -> None:
    """Repoint a worker whose ADE answered a push with a new backend ref (Orca reopens a settled worker)."""
    for name, res in results.items():
        w = (members.get("workers") or {}).get(name)
        if w is not None and res.get("new_ref"):
            w["backend_ref"] = res["new_ref"]


def cli_cmd(sub: str, repo: Repo, *rest: str) -> str:
    """The exact command line a worker or the Coordinator runs; absolute paths so any cwd works."""
    parts = [*home_env_argv(), *runner_argv(), str(SCRIPT), sub, "--project", str(repo.project), *rest]
    return " ".join(_shq(p) for p in parts)


def _shq(s: str) -> str:
    return s if re.fullmatch(r"[A-Za-z0-9_./:=@%+,-]+", s) else "'" + s.replace("'", "'\"'\"'") + "'"


def notice_text(repo: Repo, post: dict[str, Any], reader: str) -> str:
    first = (post.get("text") or "").strip().splitlines()[0:1]
    head = (first[0] if first else "")[:140]
    to_label = ",".join(post["to"]) if post.get("to") else "(stage)"
    more = ""
    if reader == ROUTER:
        # watch reconciles on this: a delivered notice must cover every earlier post the Coordinator has not read.
        last_read = int((repo.load_members().get("router") or {}).get("last_read_seq", 0))
        n = sum(1 for p in repo.read_board() if p["seq"] > last_read and p["from"] != ROUTER and p["seq"] != post["seq"])
        more = f"（另有 {n} 則未讀）" if n else ""
    return (f"[superagent {repo.key}] #{post['seq']} {post['from']} → {to_label} ({post['kind']}): {head}{more} "
            f"— 讀全文：{cli_cmd('read', repo, '--as', reader)}")


def _same_scope(post: dict[str, Any], stage: str | None, attempt: int) -> bool:
    if stage is None:
        return True
    return post.get("stage") == stage and int(post.get("attempt", 1)) == attempt


def is_escalated_objection(posts: list[dict[str, Any]], obj: dict[str, Any]) -> tuple[bool, str | None]:
    """An objection cannot be self-closed by the Coordinator if it is a re-objection or backed by 2+ distinct workers."""
    by_seq = {p["seq"]: p for p in posts}
    ref = obj.get("reply_to")
    if ref is not None:
        parent = by_seq.get(ref)
        if parent and parent.get("from") == ROUTER and parent.get("kind") in ("answer", "ruling"):
            gp_ref = parent.get("reply_to")
            gp = by_seq.get(gp_ref) if gp_ref is not None else None
            if gp and gp.get("kind") == "objection":
                return True, "re_objection"
        stage, attempt = obj.get("stage"), int(obj.get("attempt", 1))
        objectors = {
            p["from"] for p in posts
            if p.get("kind") == "objection" and p.get("reply_to") == ref and _same_scope(p, stage, attempt)
        }
        if len(objectors) >= 2:
            return True, "multi_worker_objection"
    return False, None


def evaluate_objections(posts: list[dict[str, Any]], stage: str, attempt: int) -> dict[str, Any]:
    """Check whether every objection in (stage, attempt) has a valid resolution."""
    scoped = [p for p in posts if _same_scope(p, stage, attempt)]
    objections = [p for p in scoped if p.get("kind") == "objection"]
    unresolved: list[dict[str, Any]] = []
    for obj in objections:
        escalated, reason = is_escalated_objection(scoped, obj)
        resolved = False
        for p in scoped:
            if p["seq"] <= obj["seq"] or p.get("from") != ROUTER:
                continue
            direct = p.get("reply_to") == obj["seq"]
            shared_owner_ruling = (
                p.get("kind") == "ruling" and bool(p.get("owner_ack"))
                and obj.get("reply_to") is not None and p.get("reply_to") == obj["reply_to"]
            )
            if not (direct or shared_owner_ruling):
                continue
            if escalated:
                if p.get("kind") == "ruling" and p.get("owner_ack"):
                    resolved = True
                    break
            elif p.get("kind") in ("answer", "ruling"):
                resolved = True
                break
        if not resolved:
            unresolved.append({
                "seq": obj["seq"],
                "from": obj["from"],
                "reply_to": obj.get("reply_to"),
                "escalated": escalated,
                "escalation_reason": reason,
                "requires_owner_ack": escalated,
                "text": (obj.get("text") or "").strip().splitlines()[0][:140] if (obj.get("text") or "").strip() else "",
            })
    return {"pass": not unresolved, "total": len(objections), "unresolved": unresolved}


def evaluate_ruling_acks(posts: list[dict[str, Any]], stage: str, attempt: int) -> dict[str, Any]:
    """Check whether targeted rulings sent to ready workers received a confirmation note or objection."""
    scoped = [p for p in posts if _same_scope(p, stage, attempt)]
    pending: list[dict[str, Any]] = []
    for rp in scoped:
        req = rp.get("require_ack_from") or []
        if rp.get("kind") != "ruling" or not req:
            continue
        overridden = any(
            p["seq"] > rp["seq"] and p.get("from") == ROUTER and p.get("kind") == "ruling"
            and p.get("reply_to") == rp["seq"] and p.get("owner_ack")
            for p in scoped
        )
        if overridden:
            continue
        for wid in req:
            acked = any(
                p["seq"] > rp["seq"] and p.get("from") == wid and p.get("reply_to") == rp["seq"]
                and p.get("kind") in ("note", "objection")
                for p in scoped
            )
            if not acked:
                pending.append({"ruling_seq": rp["seq"], "worker_id": wid})
    return {"pass": not pending, "pending": pending}


def stage_rulings(posts: list[dict[str, Any]], stage_rec: dict[str, Any], stage: str, attempt: int) -> list[dict[str, Any]]:
    """Collect prior rulings for (stage, attempt) from the board and round_history for dispatch prompt injection."""
    rulings: list[dict[str, Any]] = []
    seen_files: set[str] = set()
    for p in posts:
        if p.get("kind") == "ruling" and _same_scope(p, stage, attempt):
            f = p.get("file")
            if f:
                seen_files.add(str(f))
            first = (p.get("text") or "").strip().splitlines()[0:1]
            rulings.append({
                "seq": p["seq"],
                "round": p.get("round"),
                "file": f,
                "summary": (first[0] if first else "")[:140],
                "owner_ack": p.get("owner_ack"),
            })
    for h in stage_rec.get("round_history") or []:
        if int(h.get("attempt", 1)) != attempt:
            continue
        f = h.get("ruling")
        if f and str(f) not in seen_files:
            seen_files.add(str(f))
            rulings.append({"seq": None, "round": h.get("round"), "file": str(f), "summary": "", "owner_ack": None})
    return rulings


def post_message(repo: Repo, sender: str, to: list[str], kind: str, text: str, *,
                 extra: dict[str, Any] | None = None, stage: str | None = None, reply_to: int | None = None,
                 owner_ack: str | None = None, push: bool = True, dry_run: bool = False,
                 expected_worker_identity: tuple[Any, Any, Any, Any] | None = None) -> dict[str, Any]:
    """Append one post, enforce objection/ruling rules, then push a short notice to each recipient."""
    unpushable_ack_workers: list[str] = []
    with repo.lock():
        members = repo.load_members()
        state = repo.load_state()
        posts = repo.read_board()
        by_seq = {p["seq"]: p for p in posts}
        workers = members.get("workers") or {}
        known = {ROUTER, *workers}

        # Atomic identity guard (prevents watch -> post_message TOCTOU on same-name re-dispatch).
        if expected_worker_identity is not None:
            w = workers.get(sender)
            cur_ident = (
                (w.get("stage"), w.get("attempt"), w.get("round"), w.get("dispatch_seq"))
                if w is not None else None
            )
            if w is None or w.get("status") != "active" or cur_ident != expected_worker_identity:
                return {"post": None, "skipped_stale_worker": True, "notified": {}}

        if reply_to is not None and reply_to not in by_seq:
            raise ValueError(f"unknown reply_to post #{reply_to}")
        if owner_ack and not (sender == ROUTER and kind == "ruling"):
            raise ValueError("--owner-ack is only valid for router ruling posts")

        # Resolve stage / round / attempt for the post.
        resolved_stage = stage
        if not resolved_stage and reply_to is not None:
            resolved_stage = by_seq[reply_to].get("stage")
        if not resolved_stage and sender in workers:
            resolved_stage = workers[sender].get("stage")
        if not resolved_stage:
            rec_stages = {workers[n].get("stage") for n in to if n in workers and workers[n].get("stage")}
            if len(rec_stages) == 1:
                resolved_stage = next(iter(rec_stages))
        if not resolved_stage:
            resolved_stage = state.get("active_stage")
        # An explicit --stage must not let a closed stage's worker, or a reply to its old post, slip in.
        for s in (resolved_stage, workers.get(sender, {}).get("stage"),
                  by_seq[reply_to].get("stage") if reply_to is not None else None):
            if s and stage_phase(repo, state, s) in ("closed", "archived"):
                raise ValueError(f"stage '{s}' is closed; it takes no new posts")

        stage_rec = ((state.get("stages") or {}).get(resolved_stage) or {}) if resolved_stage else {}
        resolved_attempt = int(stage_rec.get("attempt", 1))
        if extra and "round" in extra:
            resolved_round = int(extra["round"])
        elif sender in workers and workers[sender].get("round") is not None:
            resolved_round = int(workers[sender]["round"])
        else:
            resolved_round = int(stage_rec.get("round", 1))

        broadcast_all = "all" in to
        if broadcast_all:
            allowed_statuses = ("active",) if kind == "ruling" else ("active", "ready")
            to = sorted(
                n for n, w in workers.items()
                if w.get("status") in allowed_statuses and n != sender
                and (stage is None or w.get("stage") == stage)
            )
        unknown = [n for n in to if n not in known]
        if unknown:
            raise ValueError(f"unknown recipient(s): {', '.join(unknown)}")
        if sender not in known and sender != WATCHER:
            raise ValueError(f"unknown sender: {sender}")

        # Prevent Coordinator from self-closing an escalated objection without Owner acknowledgement.
        if sender == ROUTER and kind in ("answer", "ruling") and reply_to is not None:
            target = by_seq[reply_to]
            if target.get("kind") == "objection" and not owner_ack:
                escalated, reason = is_escalated_objection(posts, target)
                if escalated:
                    raise EscalationRequiredError(
                        reply_to,
                        reason or "escalated",
                        f"ESCALATION_REQUIRED: objection #{reply_to} ({reason}) cannot be closed by Coordinator alone; "
                        f"ask the Owner and resolve via `post --as router --to {target['from']} --kind ruling "
                        f"--reply-to {reply_to} --owner-ack \"<裁定>\"`.",
                    )

        now_iso = iso_str(utc_now())
        # Targeted ruling sent to ready/closed worker(s) requires confirmation (or owner_ack) before verify-gate can pass.
        reactivated: list[str] = []
        require_ack_from: list[str] = []
        if sender == ROUTER and kind == "ruling" and not owner_ack and not broadcast_all:
            for name in to:
                if name not in workers:
                    continue
                w = workers[name]
                st = w.get("status")
                if st == "ready":
                    w["status"] = "active"
                    w["last_progress_at"] = now_iso
                    w["nudged_at"] = None
                    w["alert_count"] = 0
                    w["last_alert_sig"] = None
                    w["last_alert_at"] = None
                    reactivated.append(name)
                    require_ack_from.append(name)
                    adaptor = ADAPTORS.get(w.get("ade") or "")
                    if not adaptor or not adaptor.can_push or not w.get("backend_ref"):
                        unpushable_ack_workers.append(name)
                elif st == "closed":
                    require_ack_from.append(name)
                    unpushable_ack_workers.append(name)

        entry: dict[str, Any] = {"from": sender, "to": to, "kind": kind, "text": text, "time": now_iso}
        if resolved_stage:
            entry["stage"] = resolved_stage
            entry["round"] = resolved_round
            entry["attempt"] = resolved_attempt
        if reply_to is not None:
            entry["reply_to"] = reply_to
        if owner_ack:
            entry["owner_ack"] = owner_ack
        if require_ack_from:
            entry["require_ack_from"] = require_ack_from
        if extra:
            entry.update(extra)

        # Skip duplicate watcher-synthesized `done` if the worker already posted `done`.
        if kind == "done" and (extra or {}).get("by") == WATCHER and sender in workers and workers[sender].get("done_seq"):
            return {"post": None, "skipped_duplicate": True, "notified": {}}

        post = repo.append_board(entry)
        if sender in workers:
            w = workers[sender]
            w["last_post_seq"] = post["seq"]
            if kind == "done" and w.get("status") == "active":
                w["status"] = "ready"
                w["done_seq"] = post["seq"]
                w["completed_at"] = post["time"]
            elif (kind == "note" and reply_to is not None and w.get("status") == "active" and w.get("done_seq")
                  and sender in (by_seq[reply_to].get("require_ack_from") or [])):
                # Worker completed earlier and was only reactivated to confirm a ruling; return it to ready.
                w["status"] = "ready"
        repo.save_members(members)

    results = {}
    if push:
        for name in to:
            ade, ref = member_endpoint(members, name)
            # Only the Coordinator defers: watch re-pushes its unnotified posts, while nothing re-pushes a worker's.
            results[name] = notify(ade, ref, notice_text(repo, post, name), dry_run=dry_run, defer_busy=name == ROUTER,
                                   repo=repo, to=name, seq=post["seq"])
        pushed_to = members.get("router") or {}
        with repo.lock():
            members = repo.load_members()
            for name, res in results.items():
                # A stage-close that ran during the push may have removed the recipient; the post already stands.
                rec = members["router"] if name == ROUTER else (members.get("workers") or {}).get(name)
                if not res.get("sent") or rec is None:
                    continue
                if name == ROUTER:
                    mark_notified(rec, pushed_to, post["seq"])
                else:
                    rec["last_notified_seq"] = max(int(rec.get("last_notified_seq", 0)), post["seq"])
            follow_new_refs(members, results)
            repo.save_members(members)
    payload: dict[str, Any] = {"post": post, "notified": results}
    if reactivated:
        payload["reactivated_workers"] = reactivated
    if unpushable_ack_workers:
        payload["unpushable_ack_workers"] = unpushable_ack_workers
    return payload


def worker_instructions(repo: Repo, wid: str, role: str, brief: Path, report: Path, *,
                        role_kind: str = "write", prior_rulings: list[dict[str, Any]] | None = None) -> str:
    post_done = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "done", "--file", str(report))
    post_ask = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "ask", "--text", "<問題>")
    post_obj = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "objection", "--reply-to", "<seq>", "--text", "<反駁理由與證據>")
    post_ack = cli_cmd("post", repo, "--as", wid, "--to", ROUTER, "--kind", "note", "--reply-to", "<seq>", "--text", "同意裁定")
    read = cli_cmd("read", repo, "--as", wid)
    rulings_section = ""
    if prior_rulings:
        items = []
        for r in prior_rulings:
            seq_tag = f"#{r['seq']} " if r.get("seq") is not None else ""
            rnd_tag = f"(R{r['round']}) " if r.get("round") is not None else ""
            loc = r.get("file") or r.get("summary") or ""
            items.append(f"- {seq_tag}{rnd_tag}`{loc}`")
        if role_kind != "review":
            items.append("若發現上述裁定或 brief 設計有矛盾或錯誤，用 `--kind objection --reply-to <seq>` 反駁。")
        rulings_section = "\n## 本階段既有裁定（Rulings）\n" + "\n".join(items) + "\n"
    review_note = (
        "P1／P2 須附觸發路徑、重現結果或契約依據，並說明影響。只有新證據足以推翻原裁定時，才重提已駁回的問題。\n"
        if role_kind == "review" else ""
    )

    return (
        f"# superagent worker「{wid}」\n\n"
        f"你是 superagent 的 member，角色 `{role}`（`{role_kind}`），專案 `{repo.project}`。\n"
        f"{rulings_section}{review_note}\n"
        f"1. 讀 `{brief}` 並照做。\n"
        f"2. 完成後把報告寫到 `{report}`，再執行下面這行回報，只執行一次（會先在本地檢查標記、佔位符與既有日誌 `exit=`）：\n\n"
        f"   ```\n   {post_done}\n   ```\n\n"
        f"3. 需要 Coordinator 決定才能繼續時，執行下面這行，然後結束回合等待；收到通知後再讀回覆：\n\n"
        f"   ```\n   {post_ask}\n   {read}\n   ```\n\n"
        f"4. 反駁 Coordinator 的裁定或 brief 設計時（針對特定 post 加 `--reply-to <seq>`，針對 brief 本身可省略 `--reply-to`）：\n\n"
        f"   ```\n   {post_obj}\n   ```\n\n"
        f"5. 若完成後又收到 Coordinator 的 `ruling` 通知，先 `read`，同意就回 `--kind note --reply-to <seq>`，不同意就回 `--kind objection --reply-to <seq>`：\n\n"
        f"   ```\n   {post_ack}\n   ```\n\n"
        f"6. 被通知有新訊息時，先執行 `read` 再繼續。不要直接對使用者說話；交接都經過這些指令。\n"
    )


def _orca_json(args: list[str], deadline: float) -> dict[str, Any]:
    """The `result` of one read-only Orca query. Raises RuntimeError with the reason when there is no usable answer."""
    exe = ADAPTORS["orca"].bin()
    if not exe:
        raise RuntimeError("找不到 orca 指令")
    # Even a query killed at once costs about a second on Windows, once per registered worker.
    if time.monotonic() >= deadline:
        raise RuntimeError("沒有查詢（逾時預算用完）")
    # Not run_cmd: after its timeout it still waits for the pipes to close, and orca's child process can hold them open.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen([exe, *args, "--json", "--environment", "local"], stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, start_new_session=True)
        except OSError as exc:
            raise RuntimeError(f"無法執行 {exe}：{exc}") from exc
        try:
            code = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            raise RuntimeError(f"`orca {' '.join(args[:2])}` 逾時，上限 {ORCA_QUERY_SEC:g} 秒") from None
        texts = []
        for fh in (out, err):
            fh.seek(0)
            texts.append(fh.read().decode("utf-8", errors="replace").strip())
    try:
        doc = json.loads(texts[0])
    except json.JSONDecodeError:
        doc = None
    if code or (isinstance(doc, dict) and doc.get("ok") is False):
        error = doc.get("error") if isinstance(doc, dict) else None
        why = (error.get("message") if isinstance(error, dict) else None) or texts[1] or texts[0]
        raise RuntimeError(f"結束碼 {code}：{' '.join(str(why).split())[:200] or '沒有錯誤訊息'}")
    if not isinstance(doc, dict) or not isinstance(doc.get("result"), dict):
        raise RuntimeError(f"`orca {' '.join(args[:2])}` 的輸出格式不符")
    return doc["result"]


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5.0)
        else:
            os.killpg(proc.pid, 9)
    proc.kill()


def _path_key(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _orca_gaps(result: dict[str, Any]) -> list[str]:
    """What one Orca listing says it left out."""
    gaps = ["Orca 只回傳部分資料"] if result.get("truncated") else []
    scope = result.get("hostScope")
    omitted = scope.get("omittedHostIds") if isinstance(scope, dict) else None
    if not isinstance(omitted, list) or not all(map(_text, omitted)):
        gaps.append("Orca 的查詢範圍不明")
    elif omitted:
        gaps.append(f"Orca 沒有查這些主機：{', '.join(omitted)}")
    return gaps


def _orca_listing(kind: str, extra: list[str], missing: str, deadline: float) -> tuple[list[dict[str, Any]], list[str]]:
    """The rows of `orca <kind> list` and its gaps. A failure raises RuntimeError that says what is `missing`."""
    try:
        result = _orca_json([kind, "list", *extra], deadline)
        rows = result.get(f"{kind}s")
        if not isinstance(rows, list):
            raise RuntimeError(f"`orca {kind} list` 的輸出格式不符")
    except RuntimeError as exc:
        raise RuntimeError(f"{missing}：{exc}") from exc
    good = [r for r in rows if isinstance(r, dict)]
    lost = len(rows) - sum(bool(_text(r.get("worktreeId"))) for r in good)
    gaps = [f"`orca {kind} list` 有 {lost} 筆格式不符，看不出屬於哪個專案"] if lost else []
    return good, gaps + _orca_gaps(result)


def _pane(terminal: dict[str, Any]) -> str:
    return f"{terminal.get('tabId')}:{terminal.get('leafId')}"


def _orca_workspaces(project: Path, deadline: float) -> tuple[
        list[tuple[str, Any]] | None, list[tuple[str | None, dict[str, Any]]], list[str]]:
    """(path, agent) for the project and the other worktrees of its repo, (path, terminal) for all of Orca, and the gaps.

    The agents are None when Orca does not know the project path; a terminal's path is None outside the project.
    """
    result = _orca_json(["worktree", "ps", "--limit", "1000"], deadline)
    rows = result.get("worktrees")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and _text(r.get("path")) and isinstance(r.get("agents"), list)
                                             for r in rows):
        raise RuntimeError("`orca worktree ps` 的輸出格式不符")
    # `worktree ps` silently drops a worktree made outside Orca when the repo hides those; these two still list it.
    listed, agent_gaps = _orca_listing("agent", [], "查不到 Orca 隱藏的 worktree 裡有沒有 session", deadline)
    terminals, terminal_gaps = _orca_listing("terminal", ["--limit", "1000"], "查不到終端機是否還連著，也查不到還沒回報的 agent",
                                             deadline)
    key = _path_key(project)
    mine = [r for r in rows if _path_key(r["path"]) == key]
    # Folder workspaces of one Orca group share a repoId, so only a git repoId means "same project".
    repos = {_text(r.get("repoId")) for r in mine if r.get("workspaceKind") == "git"}
    places = [str(item.get("worktreeId")).partition("::") for item in (*listed, *terminals)]
    repos |= {repo for repo, _, path in places if path and _path_key(path) == key}
    repos.discard(None)
    rows = [r for r in rows if r in mine or _text(r.get("repoId")) in repos]
    paths = {r["worktreeId"]: r["path"] for r in rows if _text(r.get("worktreeId"))}

    def place(item: dict[str, Any]) -> str | None:
        wid = str(item.get("worktreeId"))
        repo, _, path = wid.partition("::")  # a folder workspace has no "::"
        return paths.get(wid) or (path if path and repo in repos else None)

    agents = [(r["path"], a) for r in rows for a in r["agents"]]
    seen = {_text(a.get(k)) for _, a in agents if isinstance(a, dict) for k in ("paneKey", "orcaSessionId")} - {None}
    # `agent list` gives no address; without one a chat Coordinator in a hidden worktree would not be recognised.
    agents += [(path, {"address": f"orca_session_id:{a['orcaSessionId']}" if a.get("orcaSessionId") else None,
                       **a, "agentType": a.get("agent"), "conversationName": a.get("title")}) for a in listed
               if (path := place(a)) and not seen & {_text(a.get("paneKey")), _text(a.get("orcaSessionId"))}]
    gaps = list(dict.fromkeys(_orca_gaps(result) + agent_gaps + terminal_gaps))
    return (agents if rows or repos else None), [(place(t), t) for t in terminals], gaps


def _orca_time(ms: Any) -> str | None:
    try:
        return None if isinstance(ms, bool) else iso_str(datetime.fromtimestamp(ms / 1000, timezone.utc))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _orca_liveness(agent: dict[str, Any], verdict: Any) -> str:
    """The agent's LIVENESS key. Only Orca's own evidence counts, either way; the rest is unknown.

    `worktree ps` flags what is running: a connected terminal, or a chat whose process Orca holds. A missing flag or
    address does not prove the opposite, so a terminal is disconnected only when `terminal list` says it exited. When the
    two contradict each other, neither counts.
    """
    if agent.get("hasLivePty") is True or agent.get("structuredHostOwned") is True:
        return "unknown" if verdict == "exited" else "online"
    return {"live": "online", "exited": "disconnected"}.get(str(verdict), "unknown")


def _orca_worker_pane(ref: str, deadline: float) -> str | None:
    """The pane Orca gave the worker, or None when it names none. A malformed answer raises RuntimeError."""
    dispatch = _orca_json(["orchestration", "worker-show", "--dispatch", ref, "--full"], deadline).get("dispatch")
    if not isinstance(dispatch, dict) or not isinstance(dispatch.get("assigneePaneKey"), (str, type(None))):
        raise RuntimeError("`orca orchestration worker-show` 的輸出格式不符")
    return _text(dispatch.get("assigneePaneKey"))


def orca_sessions(repo: Repo) -> tuple[dict[str, Any], list[str]]:
    """Sessions seen on Orca for this project that match no superagent registration, as (payload, printed lines).

    A session can also run outside Orca, so this only reports what was seen, never how many the project has.
    `unregistered` is None whenever any Orca query failed: unknown must never read as zero. A session that may be a
    registered one superagent cannot place goes to `unverified` instead.
    """
    deadline = time.monotonic() + ORCA_QUERY_SEC
    payload: dict[str, Any] = {"error": None, "unregistered": None, "unverified": None, "terminals": [], "notes": [],
                               "not_checked": NOT_CHECKED}
    not_checked = f"  沒查：{'、'.join(NOT_CHECKED)}。看不到不代表沒有。"

    def failed(why: str) -> tuple[dict[str, Any], list[str]]:
        payload["error"] = why
        return payload, [f"無法查詢 Orca（{why}）。這個專案在 Orca 上有沒有其他 session 不明，不能當成沒有。", not_checked]

    try:
        listed, terminals, notes = _orca_workspaces(repo.project, deadline)
    except RuntimeError as exc:
        return failed(str(exc))
    if listed is None:
        payload["error"] = "Orca 沒有登記這個專案路徑"
        return payload, [f"Orca 沒有登記這個專案路徑（{repo.project}），查不到它的 session，不能當成沒有。",
                         not_checked, *(f"  注意：{n}" for n in notes)]
    agents = [(path, a) for path, a in listed if isinstance(a, dict)]
    if len(agents) < len(listed):
        notes.append(f"略過 {len(listed) - len(agents)} 筆 session，Orca 給的格式不符")
    # Loaded after the query, so a worker dispatched in between is not mistaken for an unregistered session.
    members = repo.load_members()
    router, watcher = members.get("router") or {}, members.get("watcher") or {}
    known = {m.get("ref") for m in (router, watcher) if m.get("ade") == "orca"} - {None}
    by_pane = {_pane(t): t for _, t in terminals}
    panes = {_text(a.get("paneKey")) for _, a in agents}
    # An Orca worker chat's handle (structworker_…) appears in no listing.
    router_lost = router.get("ade") == "orca" and router.get("ref") not in {
        *(_text(a.get("address")) for _, a in agents), *(_text(t.get("handle")) for _, t in terminals)}
    if router_lost:
        notes.append("對不出 Coordinator 是哪個 session，它可能也列在這裡")
    worker_lost = False
    for w in (members.get("workers") or {}).values():
        if w.get("ade") != "orca" or w.get("status") == "closed":
            continue
        try:
            pane = _orca_worker_pane(str(w["backend_ref"]), deadline) if w.get("backend_ref") else None
        except RuntimeError as exc:
            return failed(f"查不到已登記的 member {w.get('id')} 是哪個 session：{exc}")
        if pane:
            known.add(pane)
        else:
            worker_lost = True
            notes.append(f"對不出已登記的 member {w.get('id')} 是哪個 session，它可能也列在這裡")
    loose = [{"title": " ".join(str(t.get("title") or "").split())[:80] or "（沒有標題）", "path": path,
              "session": _text(t.get("handle"))}
             for path, t in terminals
             if path and t.get("verdict") != "exited" and _pane(t) not in panes
             and not known & {_pane(t), _text(t.get("handle"))}]
    if loose:
        notes.append(f"還有 {len(loose)} 個終端機，Orca 沒有認出裡面是不是 agent。可能只是 shell，也可能是還沒回報的 agent")
    liveness = [_orca_liveness(a, by_pane.get(str(a.get("paneKey")), {}).get("verdict")) for _, a in agents]
    found, unverified = [], []
    for (path, a), live in zip(agents, liveness):
        pane, address = _text(a.get("paneKey")), _text(a.get("address"))
        handle = _text(by_pane.get(str(pane), {}).get("handle"))
        if known & {address, pane, handle}:
            continue
        # A session whose own terminal handle is known was compared with the Coordinator's; any other may be the Coordinator.
        unsure = worker_lost or (router_lost and not handle and not str(address).startswith("term_"))
        sid = f"orca_session_id:{a['orcaSessionId']}" if a.get("orcaSessionId") else None
        title = " ".join(str(a.get("conversationName") or a.get("taskTitle") or "").split())
        (unverified if unsure else found).append({
            "agent": a.get("agentType") or "?", "state": a.get("state") or "?", "liveness": live,
            "title": title[:80] or "（沒有標題）", "path": path, "session": address or sid,
            "updated_at": _orca_time(a.get("updatedAt"))})
    payload.update(unregistered=found, unverified=unverified, terminals=loose, notes=notes)
    counts = "、".join(f"{label} {liveness.count(key)}" for key, label in LIVENESS.items())
    lines = [f"這個專案：Orca 上看到 {len(agents)} 個 session（{counts}），其中 {len(found)} 個沒對上 superagent 的登記"
             + (f"，{len(unverified)} 個無法確認是否已登記" if unverified else "")
             + ("（working、done 是最後一次回報的進度，不代表在線）：" if found or unverified else "。"), not_checked]
    lines += [f"  {s['agent']} | {s['state']} | {LIVENESS[s['liveness']]} | 更新 {s['updated_at'] or '-'} | {s['title']} | "
              f"{s['path']} | {s['session'] or '還沒有 session ID'}{mark}"
              for group, mark in ((found, ""), (unverified, " | 無法確認是否已登記")) for s in group]
    if "unknown" in liveness:
        lines.append("  狀態不明：Orca 沒有明確說它在線或斷線，不能當成還在。")
    lines += [f"  注意：{n}" for n in notes]
    return payload, lines + [f"  終端機 | {t['title']} | {t['path']} | {t['session'] or '沒有 ID'}" for t in loose]
