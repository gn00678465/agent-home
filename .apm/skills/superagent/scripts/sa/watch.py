"""Watchdog tick, stall/hang classification and forensic snapshots."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .adaptors import ADAPTORS
from .ade import ensure_watcher, notify, probe_worker
from .board import cli_cmd, follow_new_refs, mark_notified, notice_text, post_message
from .constants import DEFAULT_WATCHDOG, ROUTER, WATCHER
from .store import Repo, atomic_write_json, emit, iso_str, parse_iso, utc_now

DEFAULT_FAST_POLL_SEC = 2.0
DEFAULT_RETRY_COOLDOWN_SEC = 10.0
DEFAULT_MAX_PROBE_WORKERS = 8


class FastLoopState:
    """Per-loop dedup, retry cooldown, and board-stat cache for lightweight fast-loop ticks."""

    def __init__(self) -> None:
        self.last_attempt_seqs: tuple[int, ...] = ()
        self.last_attempt_mono: float | None = None
        self.board_cache_valid: bool = False
        self.last_board_sig: tuple[int, int] | None = None
        self.last_router_cursors: tuple[int, int] | None = None
        self.had_backlog: bool = False

    def reset(self) -> None:
        self.last_attempt_seqs = ()
        self.last_attempt_mono = None
        self.had_backlog = False

    def board_unchanged_without_backlog(
        self, board_sig: tuple[int, int] | None, router_cursors: tuple[int, int],
    ) -> bool:
        return (
            not self.had_backlog
            and self.board_cache_valid
            and board_sig == self.last_board_sig
            and router_cursors == self.last_router_cursors
        )

    def update_board_cache(
        self, board_sig: tuple[int, int] | None, router_cursors: tuple[int, int], has_backlog: bool,
    ) -> None:
        self.board_cache_valid = True
        self.last_board_sig = board_sig
        self.last_router_cursors = router_cursors
        self.had_backlog = has_backlog

    def should_attempt(self, backlog_seqs: tuple[int, ...], now_mono: float, cooldown_sec: float) -> bool:
        if not backlog_seqs:
            return False
        if self.last_attempt_mono is None:
            return True
        # Any newly arrived unread seq bypasses the previous batch's cooldown.
        if any(seq not in self.last_attempt_seqs for seq in backlog_seqs):
            return True
        # Same pending seq batch: retry once cooldown elapses even with zero board.jsonl changes.
        return (now_mono - self.last_attempt_mono) >= cooldown_sec

    def record_attempt(self, backlog_seqs: tuple[int, ...], now_mono: float) -> None:
        self.last_attempt_seqs = backlog_seqs
        self.last_attempt_mono = now_mono


def _worker_identity(w: dict[str, Any]) -> tuple[Any, Any, Any, Any]:
    """Identity tuple that changes on stage/attempt/round change or same-second re-dispatch."""
    return (w.get("stage"), w.get("attempt"), w.get("round"), w.get("dispatch_seq"))


def _mid_turn(w: dict[str, Any], mock_probes: dict[str, Any] | None = None) -> bool:
    """A member may draft its report, marker included, while its checks still run; the marker counts once the turn ends."""
    if mock_probes and w["id"] in mock_probes:
        return mock_probes[w["id"]].get("agent_status") in ("working", "blocked")
    adaptor, ref = ADAPTORS.get(w.get("ade") or ""), w.get("backend_ref")
    return bool(adaptor and ref and adaptor.mid_turn(ref))


def _probe_snapshot(snap: dict[str, Any], stage_logs_dir: Path, mock_probes: dict[str, Any] | None) -> dict[str, Any]:
    """Run report-marker precheck, external backend probe, and log snapshot outside repo.lock()."""
    if not snap.get("done_seq"):
        found, line = check_report_marker(Path(snap["report_path"]), snap.get("expected_marker"))
        if found and not _mid_turn(snap, mock_probes):
            return {"finished_marker": line}
    if snap.get("ade") in ADAPTORS and not ADAPTORS[snap["ade"]].can_probe:
        return {"skipped_unprobeable": True}
    probe = probe_worker(snap, mock_probes)
    logs, log_sig = collect_logs_snapshot(snap.get("watch_logs", []), stage_logs_dir)
    return {"probe": probe, "logs": logs, "log_sig": log_sig}


def check_report_marker(report_path: Path, expected_marker: str | None) -> tuple[bool, str | None]:
    if not expected_marker or not report_path.is_file():
        return False, None
    text = report_path.read_text(encoding="utf-8", errors="replace")
    markers = [m.strip() for m in expected_marker.split("|") if m.strip()]
    for ln in reversed([ln.strip() for ln in text.splitlines() if ln.strip()][-20:]):
        if ln in markers:
            return True, ln
    return False, None



def collect_logs_snapshot(watch_logs: list[str], stage_logs_dir: Path | None) -> tuple[list[dict[str, Any]], str]:
    targets: list[Path] = []
    seen: set[str] = set()
    for p in watch_logs:
        if p not in seen:
            seen.add(p)
            targets.append(Path(p))
    if stage_logs_dir and stage_logs_dir.exists():
        for lf in sorted(stage_logs_dir.glob("*.log"), key=lambda x: x.stat().st_mtime, reverse=True)[:3]:
            if str(lf) not in seen:
                seen.add(str(lf))
                targets.append(lf)
    entries, sig_parts = [], []
    for path in targets:
        if path.is_file():
            st = path.stat()
            entries.append({"path": str(path), "exists": True, "size": st.st_size,
                            "mtime": iso_str(datetime.fromtimestamp(st.st_mtime, tz=timezone.utc))})
            sig_parts.append(f"{path}:{int(st.st_mtime)}:{st.st_size}")
        else:
            entries.append({"path": str(path), "exists": False, "size": 0, "mtime": None})
            sig_parts.append(f"{path}:missing")
    return entries, hashlib.sha256("|".join(sorted(sig_parts)).encode("utf-8")).hexdigest()[:16]



def tail_file(path: Path, n: int = 20) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:] if path.is_file() else []
    except OSError:
        return []



def _alert(w: dict[str, Any], sig: str, now: datetime, wd: dict[str, Any]) -> tuple[bool, bool, bool]:
    """Returns (should_notify, muted, suppressed) and updates the worker's alert counters."""
    if w.get("last_alert_sig") != sig:
        w["alert_count"], w["last_alert_at"] = 0, None
    last = parse_iso(w.get("last_alert_at"))
    since_last = int((now - last).total_seconds()) if last else int(wd["repeat_cooldown_sec"]) + 1
    muted = int(w.get("alert_count", 0)) >= int(wd["max_alerts"])
    suppressed = not muted and since_last < int(wd["repeat_cooldown_sec"])
    if not muted and not suppressed:
        w["alert_count"] = int(w.get("alert_count", 0)) + 1
        w["last_alert_sig"], w["last_alert_at"] = sig, iso_str(now)
        return True, muted, suppressed
    return False, muted, suppressed



def unnotified(members: dict[str, Any], posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Posts for the Coordinator it has neither read nor been told about by a delivered notice.

    Every notice to the Coordinator carries its unread count, so a delivered one covers all seqs up to its own:
    last_notified_seq (advanced only on success) is the reconciliation cursor, and nothing else needs recording.
    """
    r = members.get("router") or {}
    floor = max(int(r.get("last_read_seq", 0)), int(r.get("last_notified_seq", 0)))
    return [p for p in posts if ROUTER in p.get("to", []) and p["seq"] > floor]



def watch_tick(repo: Repo, args: argparse.Namespace, *, fast_state: FastLoopState | None = None) -> dict[str, Any]:
    cfg = repo.load_config()
    wd = {**DEFAULT_WATCHDOG, **(cfg.get("watchdog") or {})}
    now = utc_now(getattr(args, "now", None))
    now_iso = iso_str(now)
    mock = json.loads(Path(args.mock_probe).read_text(encoding="utf-8")) if getattr(args, "mock_probe", None) else None
    events: list[dict[str, Any]] = []
    marker_posts: list[tuple[str, str]] = []
    nudges: list[tuple[dict[str, Any], str]] = []

    # Phase 1: read-only snapshot of active workers under repo.lock(), then release immediately.
    with repo.lock():
        members = repo.load_members()
        workers = members.get("workers") or {}
        snapshots: dict[str, dict[str, Any]] = {}
        for wid, w in workers.items():
            if w.get("status") != "active":
                continue
            snap = dict(w)
            snap["watch_logs"] = list(w.get("watch_logs") or [])
            if isinstance(w.get("last_probe"), dict):
                snap["last_probe"] = dict(w["last_probe"])
            snapshots[wid] = snap

    # Phase 2: bounded parallel probing outside repo.lock() so concurrent posts/closes are never blocked.
    probe_results: dict[str, dict[str, Any]] = {}
    if snapshots:
        max_workers = min(max(1, len(snapshots)), max(1, int(wd.get("max_probe_workers", DEFAULT_MAX_PROBE_WORKERS))))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            future_to_wid = {
                pool.submit(_probe_snapshot, snap, repo.stage_dir(snap["stage"]) / "logs", mock): wid
                for wid, snap in snapshots.items()
            }
            for fut in concurrent.futures.as_completed(future_to_wid):
                wid = future_to_wid[fut]
                try:
                    probe_results[wid] = fut.result()
                except Exception as exc:
                    probe_results[wid] = {
                        "probe": {"backend_ok": False, "error": str(exc)},
                        "logs": [],
                        "log_sig": "",
                    }

    # Phase 3: re-acquire repo.lock(), re-read members.json fresh, and merge only non-stale probe results.
    with repo.lock():
        members = repo.load_members()
        workers = members.get("workers") or {}
        for w in [w for w in workers.values() if w.get("status") == "active"]:
            wid, stage = w["id"], w["stage"]
            snap = snapshots.get(wid)
            res = probe_results.get(wid)
            if snap is None or res is None:
                continue  # newly dispatched during probing; will be probed on next tick
            if res.get("skipped_unprobeable"):
                continue
            # Discard stale probe if worker was re-dispatched (including same-second via dispatch_seq) or received done mid-probe.
            if _worker_identity(w) != _worker_identity(snap) or w.get("done_seq") != snap.get("done_seq"):
                continue
            # Never set for a worker with done_seq: it was reactivated (e.g. for ruling ack) and its old report has the marker.
            if line := res.get("finished_marker"):
                # The worker finished but skipped `post`: report for it so the Coordinator's single inbox stays the board.
                marker_posts.append((
                    wid,
                    f"(watch) 報告已有完成標記 `{line}`，但 member 沒有 post。報告：{w['report_path']}",
                    _worker_identity(w),
                ))
                events.append({"worker_id": wid, "event": "MARKER_WITHOUT_POST", "tier": 0, "should_notify": True})
                continue
            probe = res["probe"]
            logs, log_sig = res["logs"], res["log_sig"]
            if not probe.get("backend_ok"):
                ok, muted, supp = _alert(w, f"{wid}:PROBE_ERROR", now, wd)
                events.append({"worker_id": wid, "event": "PROBE_ERROR", "tier": 2, "should_notify": ok, "error": probe.get("error")})
                continue
            prev = w.get("last_probe")
            cpu = float(probe["subtree_cpu_sec"])
            progressed = prev is None or probe["screen_hash"] != prev.get("screen_hash") or log_sig != prev.get("log_sig") \
                or cpu - float(prev.get("subtree_cpu_sec", 0.0)) >= float(wd["cpu_delta_epsilon_sec"])
            status = probe["agent_status"]
            idle = status in ("done", "idle", "waiting")
            # A dialog can redraw itself, so a screen that changes is no progress while the backend says the member waits.
            waits = status in ("blocked", "error")
            interactive = probe.get("interactive_match") or ({"pattern": f"status_{status}", "line": probe.get("status_msg") or ""} if waits else None)
            if progressed:
                w["last_progress_at"] = now_iso
            if progressed and not waits and not (idle and w.get("nudged_at")):  # the nudge itself changes the screen
                w.update(nudged_at=None, alert_count=0, last_alert_sig=None, last_alert_at=None)
            since = iso_str(datetime.fromtimestamp(probe["status_ms"] / 1000, timezone.utc)) if interactive and status != "working" and probe.get("status_ms") else None
            w["prompt_seen_since"] = (since or w.get("prompt_seen_since") or now_iso) if interactive else None
            w["last_probe"] = {"checked_at": now_iso, "backend_state": probe["backend_state"], "agent_status": status,
                               "screen_hash": probe["screen_hash"], "log_sig": log_sig, "subtree_cpu_sec": cpu, "pid": probe.get("pid")}
            stalled = max(0, int((now - (parse_iso(w.get("last_progress_at")) or now)).total_seconds()))
            prompt_sec = max(0, int((now - parse_iso(w["prompt_seen_since"])).total_seconds())) if w.get("prompt_seen_since") else 0
            event, tier, extra = "HEALTHY", 0, {}
            if probe["backend_state"] == "finished":
                event, tier, extra = "WORKER_EXITED_NO_POST", 2, {"exit_code": probe.get("exit_code")}
            elif interactive and prompt_sec >= int(wd["prompt_stall_sec"]):
                event, tier, extra = "INTERACTIVE_BLOCK", 2, {"interactive_match": interactive, "prompt_stalled_sec": prompt_sec}
            elif idle and max(stalled, int((now - (parse_iso(w.get("nudged_at")) or now)).total_seconds())) >= int(wd["state_stall_sec"]):
                if not w.get("nudged_at") and args.auto_nudge:
                    w["nudged_at"] = now_iso
                    nudges.append((dict(w), wid, w["report_path"]))
                    event, tier = "AUTO_NUDGED", 1
                else:
                    event, tier, extra = "STOPPED_NO_POST", 1, {"already_nudged": bool(w.get("nudged_at"))}
            elif not idle and not waits and stalled >= int(wd["silent_hang_sec"]):
                event, tier = "SILENT_HANG", 3
            if event in ("HEALTHY", "AUTO_NUDGED"):
                events.append({"worker_id": wid, "event": event, "tier": tier, "should_notify": False, "stalled_seconds": stalled})
                continue
            ok, muted, supp = _alert(w, f"{wid}:{event}:{w['prompt_seen_since'] if waits else probe['screen_hash'][:12]}", now, wd)
            incident = None
            if ok:
                incident = repo.stage_dir(stage) / "watchdog" / f"{wid}_incident_{now.strftime('%Y%m%dT%H%M%SZ')}.json"
                atomic_write_json(incident, {"timestamp": now_iso, "worker_id": wid, "stage": stage, "incident_type": event,
                                             "tier": tier, "alert_number": w["alert_count"], "stalled_seconds": stalled,
                                             "ade": w.get("ade"), "backend_ref": w.get("backend_ref"),
                                             "backend_status": {k: probe.get(k) for k in ("backend_state", "agent_status", "status_msg", "exit_code")},
                                             "screen_tail": probe["screen_lines"][-40:],
                                             "watched_logs": [{**le, "tail": tail_file(Path(le["path"]), 20)} for le in logs],
                                             "process_tree": probe["process_tree"], "extra": extra})
                w["last_incident_path"] = str(incident)
            events.append({"worker_id": wid, "event": event, "tier": tier, "should_notify": ok, "muted": muted,
                           "suppressed_by_cooldown": supp, "stalled_seconds": stalled,
                           "incident_path": str(incident) if incident else None, **extra})

        # A post for the Coordinator that it has not read: push again once per seq (swarm monitor's "went to nobody").
        router = members.get("router") or {}
        posts = repo.read_board()
        pending = [p for p in posts if ROUTER in p.get("to", []) and p["seq"] > int(router.get("last_read_seq", 0))]
        # watch's own alerts are excluded, or each reminder would become the next unread post to remind about.
        stale = [p for p in pending if p["from"] != WATCHER
                 and (now - (parse_iso(p["time"]) or now)).total_seconds() >= int(wd["state_stall_sec"])]
        if stale and stale[-1]["seq"] > int(router.get("last_alerted_seq", 0)):
            router["last_alerted_seq"] = stale[-1]["seq"]
            events.append({"worker_id": ROUTER, "event": "ROUTER_UNREAD", "tier": 1, "should_notify": True,
                           "unread_seqs": [p["seq"] for p in pending]})
        repo.save_members(members)

    nudge_results = {}
    for w, wid, rpath in nudges:
        msg = (
            f"[superagent watch] 你停下了，但還沒在 board 回報。完成了就執行：\n"
            f"{cli_cmd('post', repo, '--as', wid, '--to', ROUTER, '--kind', 'done', '--file', rpath)}\n"
            f"卡住就用 --kind ask 說明；有新訊息先執行 {cli_cmd('read', repo, '--as', wid)}"
        )
        res = nudge_results[w["id"]] = notify(w.get("ade"), w.get("backend_ref"), msg, dry_run=bool(mock),
                                             repo=repo, to=w["id"])
        for e in events:
            if e["worker_id"] == w["id"] and e["event"] == "AUTO_NUDGED":
                e["nudge_result"] = res
    if any(r.get("new_ref") for r in nudge_results.values()):
        with repo.lock():
            members = repo.load_members()
            follow_new_refs(members, nudge_results)
            repo.save_members(members)
    sent = [
        post_message(repo, wid, [ROUTER], "done", text, extra={"by": WATCHER},
                     expected_worker_identity=ident, dry_run=bool(mock))
        for wid, text, ident in marker_posts
    ]
    alerts = [e for e in events if e.get("should_notify") and e["event"] != "MARKER_WITHOUT_POST"]
    # One alert per stage, tagged with it: post_message would otherwise label a watch post with active_stage.
    by_stage: dict[str | None, list[dict[str, Any]]] = {}
    for e in alerts:
        by_stage.setdefault((workers.get(e["worker_id"]) or {}).get("stage"), []).append(e)
    for alert_stage, group in by_stage.items():
        body = "；".join(f"{e['worker_id']}:{e['event']}" + (f" {e['incident_path']}" if e.get("incident_path") else "") for e in group)
        sent.append(post_message(repo, WATCHER, [ROUTER], "alert", f"巡檢警報：{body}", stage=alert_stage, dry_run=bool(mock)))
    # Re-check under the lock: the Coordinator may have read during nudges or posts, and this tick's posts may have been refused.
    with repo.lock():
        router = repo.load_members()["router"]
        backlog = unnotified({"router": router}, repo.read_board())
    # A post this tick delivered to the Coordinator carried the unread count; only then is a reminder redundant.
    delivered = any((p.get("notified") or {}).get(ROUTER, {}).get("sent") for p in sent)
    # Claude Code also reports `working` while idle at its prompt with a background task (a Monitor), so a deferral
    # ends once the oldest post has waited state_stall_sec: a turn that long is rare, an idle Coordinator must not wait forever.
    overdue = bool(backlog) and (now - (parse_iso(backlog[0]["time"]) or now)).total_seconds() >= int(wd["state_stall_sec"])
    pushed = backlog and not delivered and notify(router.get("ade"), router.get("ref"), notice_text(repo, backlog[-1], ROUTER),
                                             dry_run=bool(mock), defer_busy=not overdue,
                                             dismiss_question_after=int(wd["state_stall_sec"]), repo=repo, to=ROUTER,
                                             seq=backlog[-1]["seq"]).get("sent")
    if fast_state is not None:
        if not backlog or delivered or pushed:
            fast_state.reset()
        else:
            fast_state.record_attempt(tuple(p["seq"] for p in backlog), time.monotonic())
    # Decide sleep from one locked read taken after every unlocked action: a post for the Coordinator comes from an active or
    # ready worker or from watch, and stays unnotified until a push succeeds, so this read sees either its sender or the post.
    with repo.lock():
        members = repo.load_members()
        pushed_to, router = router, members["router"]
        if pushed:
            mark_notified(router, pushed_to, backlog[-1]["seq"])
            repo.save_members(members)
        statuses = [w.get("status") for w in (members.get("workers") or {}).values()]
        active, ready = statuses.count("active"), statuses.count("ready")
        adaptor = ADAPTORS.get(router.get("ade") or "")
        # Without a push channel (same test as notify) staying awake reconciles nothing; init + dispatch's ensure_watcher resume it.
        waiting = bool(adaptor and adaptor.can_push and router.get("ref") and unnotified(members, repo.read_board()))
        state = repo.load_state()
        state["idle_ticks"] = 0 if active or ready else int(state.get("idle_ticks", 0)) + 1
        repo.save_state(state)
    return {"checked_at": now_iso, "active_workers": active, "idle_ticks": state["idle_ticks"],
            "should_sleep": not (active or ready or waiting) and state["idle_ticks"] >= int(wd["dormant_idle_ticks"]),
            "notify_count": len([e for e in events if e.get("should_notify")]), "events": events}


def watch_fast_tick(repo: Repo, args: argparse.Namespace, *,
                    fast_state: FastLoopState | None = None,
                    now_mono: float | None = None) -> dict[str, Any]:
    """Lightweight fast-loop pass: detect report completion markers without probing and retry undelivered posts.

    NEVER calls probe_worker() and NEVER modifies state['idle_ticks'] (dormant protection).
    """
    cfg = repo.load_config()
    wd = {**DEFAULT_WATCHDOG, **(cfg.get("watchdog") or {})}
    now = utc_now(getattr(args, "now", None))
    now_iso = iso_str(now)
    mono = time.monotonic() if now_mono is None else now_mono
    mock = json.loads(Path(args.mock_probe).read_text(encoding="utf-8")) if getattr(args, "mock_probe", None) else None
    retry_cooldown = max(0.0, float(wd.get("retry_cooldown_sec", DEFAULT_RETRY_COOLDOWN_SEC)))
    state_tracker = fast_state if fast_state is not None else FastLoopState()

    events: list[dict[str, Any]] = []
    marker_candidates: list[tuple[str, dict[str, Any], str]] = []

    with repo.lock():
        members = repo.load_members()
        workers = members.get("workers") or {}
        active_snaps = [
            dict(w) for w in workers.values()
            if w.get("status") == "active" and not w.get("done_seq")
        ]

    marker_grace = max(0.0, float(wd.get("marker_grace_sec", DEFAULT_WATCHDOG["marker_grace_sec"])))
    now_ts = now.timestamp()
    for snap in active_snaps:
        rpath = Path(snap["report_path"])
        found, line = check_report_marker(rpath, snap.get("expected_marker"))
        if found and line is not None:
            try:
                age = now_ts - rpath.stat().st_mtime
            except OSError:
                continue
            adaptor = ADAPTORS.get(snap.get("ade") or "")
            if adaptor and adaptor.can_probe and not adaptor.quick_status:
                continue  # asking whether the turn is over is slow here; the full tick does it
            if age >= marker_grace and not _mid_turn(snap, mock):
                marker_candidates.append((snap["id"], snap, line))

    marker_posts: list[tuple[str, str, tuple[Any, Any, Any, Any]]] = []
    if marker_candidates:
        with repo.lock():
            fresh_workers = repo.load_members().get("workers") or {}
            for wid, snap, line in marker_candidates:
                w = fresh_workers.get(wid)
                if (w is None or w.get("status") != "active" or w.get("done_seq")
                        or _worker_identity(w) != _worker_identity(snap)):
                    continue
                marker_posts.append((
                    wid,
                    f"(watch) 報告已有完成標記 `{line}`，但 member 沒有 post。報告：{w['report_path']}",
                    _worker_identity(w),
                ))
                events.append({"worker_id": wid, "event": "MARKER_WITHOUT_POST", "tier": 0, "should_notify": True})

    sent = [
        post_message(repo, wid, [ROUTER], "done", text, extra={"by": WATCHER},
                     expected_worker_identity=ident, dry_run=bool(mock))
        for wid, text, ident in marker_posts
    ]
    posted_count = sum(1 for p in sent if p.get("post") is not None)

    board_sig: tuple[int, int] | None = None
    try:
        st = repo.board.stat()
        board_sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        board_sig = None

    with repo.lock():
        router = repo.load_members().get("router") or {}
        router_cursors = (int(router.get("last_read_seq", 0)), int(router.get("last_notified_seq", 0)))
        if not posted_count and state_tracker.board_unchanged_without_backlog(board_sig, router_cursors):
            backlog = []
        else:
            backlog = unnotified({"router": router}, repo.read_board())
            state_tracker.update_board_cache(board_sig, router_cursors, bool(backlog))

    backlog_seqs = tuple(p["seq"] for p in backlog)
    delivered = any((p.get("notified") or {}).get(ROUTER, {}).get("sent") for p in sent)
    attempted_by_post = any(ROUTER in (p.get("notified") or {}) for p in sent)
    attempted_push = False
    pushed = False

    if not backlog or delivered:
        state_tracker.reset()
    else:
        adaptor = ADAPTORS.get(router.get("ade") or "")
        can_push = bool(adaptor and adaptor.can_push and router.get("ref"))
        overdue = (now - (parse_iso(backlog[0]["time"]) or now)).total_seconds() >= int(wd["state_stall_sec"])
        if attempted_by_post and not overdue:
            # post_message just tried to push to the Coordinator and was deferred; start retry cooldown.
            state_tracker.record_attempt(backlog_seqs, mono)
        elif can_push and state_tracker.should_attempt(backlog_seqs, mono, retry_cooldown):
            attempted_push = True
            res = notify(
                router.get("ade"), router.get("ref"), notice_text(repo, backlog[-1], ROUTER),
                dry_run=bool(mock), defer_busy=not overdue,
                dismiss_question_after=int(wd["state_stall_sec"]), repo=repo, to=ROUTER,
                seq=backlog[-1]["seq"],
            )
            pushed = bool(res.get("sent"))
            if pushed:
                with repo.lock():
                    members = repo.load_members()
                    mark_notified(members["router"], router, backlog[-1]["seq"])
                    repo.save_members(members)
                state_tracker.reset()
            else:
                state_tracker.record_attempt(backlog_seqs, mono)

    return {
        "checked_at": now_iso,
        "marker_posts": posted_count,
        "backlog_seqs": list(backlog_seqs),
        "attempted_push": attempted_push,
        "pushed": pushed,
        "events": events,
    }


def cmd_watch(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    fast_state = FastLoopState()
    while True:
        result = watch_tick(repo, args, fast_state=fast_state)
        lines = [f"Watch tick @ {result['checked_at']}: active={result['active_workers']}, alerts={result['notify_count']}, "
                 f"should_sleep={result['should_sleep']}"]
        lines += [f"  - [{e['event']}] {e['worker_id']} tier={e['tier']}" for e in result["events"] if e.get("should_notify")]
        if not args.loop or result["should_sleep"]:
            return emit(args, result, lines)
        print("\n".join(lines), flush=True)
        cfg = repo.load_config()
        wd = {**DEFAULT_WATCHDOG, **(cfg.get("watchdog") or {})}
        poll_interval = max(0.0, float(wd["poll_interval_sec"]))
        fast_poll = float(wd.get("fast_poll_sec", DEFAULT_FAST_POLL_SEC))
        if fast_poll <= 0 or fast_poll >= poll_interval:
            time.sleep(poll_interval)
            continue
        next_heavy_at = time.monotonic() + poll_interval
        while True:
            remaining = next_heavy_at - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(fast_poll, remaining))
            if time.monotonic() >= next_heavy_at:
                break
            try:
                watch_fast_tick(repo, args, fast_state=fast_state)
            except Exception as exc:
                print(f"[superagent watch] fast tick error (continuing): {exc}", file=sys.stderr, flush=True)



def cmd_watch_start(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    res = ensure_watcher(repo, dry_run=args.dry_run)
    return emit(args, res, [f"Watcher: {res.get('reason') or ('started ' + str(res.get('name')))}"], exit_code=0)



def cmd_diagnose(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    w = (repo.load_members().get("workers") or {}).get(args.worker)
    if not w:
        print(f"Error: worker '{args.worker}' not found", file=sys.stderr)
        return 1
    probe = probe_worker(w)
    logs, log_sig = collect_logs_snapshot(w.get("watch_logs", []), repo.stage_dir(w["stage"]) / "logs")
    payload = {"timestamp": iso_str(utc_now()), "worker": w, "probe": probe, "log_sig": log_sig,
               "watched_logs": [{**le, "tail": tail_file(Path(le["path"]), 25)} for le in logs]}
    return emit(args, payload, [f"Diagnosed '{w['id']}' (ade={w.get('ade')}, ref={w.get('backend_ref')}, ok={probe.get('backend_ok')}).",
                                f"Process tree nodes: {len(probe.get('process_tree', []))}, CPU={probe.get('subtree_cpu_sec', 0.0)}s"])
