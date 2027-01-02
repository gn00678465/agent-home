#!/usr/bin/env python3
"""superagent 監看網頁的伺服器。唯讀，只綁 127.0.0.1，提供 dist/ 和 .superagent/ 的狀態。

python3 dashboard/server.py [--port 7420]
"""

from __future__ import annotations

import argparse
import bisect
import functools
import hashlib
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".apm/skills/superagent/scripts"))
from sa.adaptors.orca_adaptor import OrcaAdaptor  # noqa: E402
from sa.constants import DEFAULT_WATCHDOG, ROUTER, WATCHER  # noqa: E402
from sa.overview import repo_index, unresolved_asks  # noqa: E402
from sa.stage import SCOPE_BLOCK_RE, gate_closable, stopped_status  # noqa: E402
from sa.store import parse_iso, superagent_home  # noqa: E402

DIST = Path(__file__).resolve().parent / "dist"
TYPES = {".js": "text/javascript", ".css": "text/css", ".txt": "text/plain"}
HEADERS = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
}
SNAPSHOT_SEC = 1.5
PAGE_POSTS = 10  # 一次給的留言數；再多，第一次畫面就會卡超過 50 毫秒
CONTEXT_POSTS = 3  # 直達某則留言時，前面多給幾則
CLIP_CHARS = 1000  # 畫面收合後只看得到約 6 行，超過的部分按「看全文」再給
SHELLS = ("bash", "zsh", "fish", "sh")
RANK = ["human", "error", "stopped", "working", "standby", "unknown"]
PROMPTS = {"permission": "權限框", "question": "提問框", "auth": "登入畫面"}
# Coordinator 的 terminal 狀態 → (畫面狀態, 說明)
LEAD = {
    "working": ("working", ""),
    "blocked": ("human", "停在提示"),
    "error": ("error", "程式回報錯誤"),
    "idle": ("standby", ""),
    "done": ("standby", ""),
    "off": ("error", "不在線"),
    "shell": ("error", "不在線：terminal 裡沒有 agent"),
    "live": ("unknown", "在線，Orca 不提供忙閒"),
    "unknown": ("unknown", "查不到狀態"),
    None: ("unknown", "沒有登記 terminal，看不到狀態"),
}


def ms(iso: str | None) -> int | None:
    at = parse_iso(iso)
    return int(at.timestamp() * 1000) if at else None


# ---- 資料來源 ----

def hc_socket() -> str:
    # shortcut: 只認 Linux 和 macOS 的預設位置，其他系統一律顯示「查不到 hc」；要在那裡用時再加路徑
    if sys.platform == "darwin":
        return os.path.expanduser("~/.local/state/herdr-core/default/default.sock")
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "herdr-core", "default.sock")


def terminals() -> dict[str, dict[str, Any]] | None:
    """全部 hc terminal，連不上回 None。直接連 socket：`hc` 指令會在核心沒開時啟動核心，唯讀網頁不能有這個副作用。"""
    request = {"jsonrpc": "2.0", "id": 1, "method": "terminal.list", "params": {"all": True}}
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(3)
            conn.connect(hc_socket())
            conn.sendall(json.dumps(request).encode() + b"\n")
            reply = conn.makefile("rb").readline()
        return {t["address"]: t for t in json.loads(reply)["result"]["terminals"]}
    except (OSError, ValueError, KeyError, AttributeError):  # Windows 的 socket 沒有 AF_UNIX
        return None


class Cache:
    """檔案沒變就不重讀；慢的查詢在背景執行，先回上一次的結果。"""

    def __init__(self) -> None:
        self.files: dict[Path, tuple[Any, Any]] = {}
        self.slow_values: dict[Any, tuple[float, Any, bool]] = {}
        self.pool = ThreadPoolExecutor(2)

    def file(self, path: Path, parse: Callable[[str], Any], default: Any) -> Any:
        try:
            st = path.stat()
        except OSError:
            return default
        sig = (st.st_mtime_ns, st.st_size, st.st_ino)
        if self.files.get(path, (None,))[0] != sig:
            self.files[path] = (sig, parse(path.read_text(encoding="utf-8")))
        return self.files[path][1]

    def slow(self, key: Any, ttl: float, query: Callable[[], Any], default: Any) -> Any:
        at, value, busy = self.slow_values.get(key, (float("-inf"), default, False))
        if not busy and time.monotonic() - at > ttl:
            self.slow_values[key] = (at, value, True)

            def run() -> None:
                new = value
                try:
                    new = query()
                finally:
                    self.slow_values[key] = (time.monotonic(), new, False)
            self.pool.submit(run)
        return value


cache = Cache()


def parse_board(text: str) -> list[dict[str, Any]]:
    posts = []
    for line in text.split("\n"):  # 留言可能含 U+2028，splitlines 會切斷它
        try:
            posts.append(json.loads(line))
        except ValueError:  # 正在寫入的最後一行，下次更新再讀
            pass
    return posts


def parse_scope(text: str) -> list[str]:
    lines = (ln.strip() for block in SCOPE_BLOCK_RE.findall(text) for ln in block.splitlines())
    return [ln for ln in lines if ln and not ln.startswith("#")]


# ---- 判斷 ----

GLOB_TOKEN_RE = re.compile(r"\*\*/|\*\*|.", re.S)


@functools.lru_cache(maxsize=None)
def overlap(a: str, b: str) -> bool:
    """兩個 glob 有沒有可能指到同一個檔案。語法同 `sa.stage.glob_regex`。"""
    @functools.lru_cache(maxsize=None)
    def meet(x: tuple[str, ...], y: tuple[str, ...]) -> bool:
        if not x or not y:
            return all(t.startswith("**") or t == "*" for t in x or y)
        if y[0] == "**/" or y[0] in ("*", "**") and x[0] != "**/":
            x, y = y, x
        head, rest = x[0], x[1:]
        if head == "**/":  # 零層，或任意幾層後接 /
            return meet(rest, y) or meet(("**", "/", *rest), y)
        if head in ("*", "**"):
            return meet(rest, y) or (head == "**" or y[0] != "/") and meet(x, y[1:])
        return (head == y[0] or "?" in (head, y[0]) and "/" not in (head, y[0])) and meet(rest, y[1:])
    tokens = (tuple(GLOB_TOKEN_RE.findall(p + "**" if p.endswith("/") else p)) for p in (a, b))
    return meet(*tokens)


def member_state(w: dict[str, Any], term: dict[str, Any] | None, hc_up: bool,
                 ask: dict[str, Any] | None, again: bool = False) -> tuple[str, str]:
    """成員的狀態與說明。順序就是優先序，符合就停。again 是回報後又收到指派。"""
    active = w.get("status") == "active"
    waiting = f"提問 #{ask['seq']} 還沒有答覆" if ask else ""
    if w.get("ade") != "hc" or not hc_up:
        if ask:
            return "human", waiting
        if not active:
            return "unknown", "已回報，查不到即時狀態"
        return "unknown", f"最後巡檢時：{(w.get('last_probe') or {}).get('agent_status') or '沒有紀錄'}"
    status = (term or {}).get("status") or {}
    s, msg = status.get("state"), status.get("msg")
    now = msg or re.sub(r"^[\u2800-\u28ff✳✻✽·*\s]+", "", (term or {}).get("title") or "")
    finished = term is not None and term["state"] == "finished"
    if s == "blocked":
        return "human", f"停在{PROMPTS.get(status.get('kind'), '提示')}" + (f"：{msg}" if msg else "")
    if active and term is None:
        return "error", "terminal 不存在" + (f"。{waiting}" if ask else "")
    if active and finished:
        code = term.get("exit_code")
        why = f"exit {code}" if code is not None else term.get("reason") or "原因不明"
        return "error", f"terminal 已結束（{why}），沒有回報" + (f"。提問 #{ask['seq']} 也還沒有答覆" if ask else "")
    if s == "error":
        return "error", msg or "程式回報錯誤"
    if active and ask:
        return "human", waiting
    if not active:
        if term is None or finished:
            return "standby", "已回報。terminal 已關"
        if s == "working":  # watch 看到報告草稿的完成標記就會代發回報，成員可能還要做很久
            if again:
                return "working", now
            return "working", "已回報，但還在執行" + (f"：{msg}" if msg else "")
        return "standby", "已回報，等 Coordinator 下一步"
    if w.get("alert_count"):
        return "error", "watch 發過警報，之後沒有進展"
    if s == "working":
        return "working", now
    if s in ("idle", "done"):
        return "stopped", "回合已結束，board 沒有收到 done"
    if time.time() * 1000 - (ms(w.get("started_at")) or 0) < 60_000:
        return "working", "啟動中"
    return "unknown", "啟動後一直沒有回報狀態，可能停在信任視窗"


def lead_state(router: dict[str, Any], terms: dict[str, Any], hc_up: bool) -> str | None:
    ref = router.get("ref")
    if router.get("ade") == "orca":
        return cache.slow(("router", ref), 15, lambda: "live" if OrcaAdaptor().router_live(ref) else "off", "unknown")
    if router.get("ade") != "hc":
        return None
    if not hc_up:
        return "unknown"
    term = terms.get(ref)
    if not term or term["state"] != "live":
        return "off"
    state = (term.get("status") or {}).get("state")
    return state or ("shell" if (term.get("foreground") or {}).get("name") in SHELLS else "live")


def watch_state(watcher: dict[str, Any], root: str | None, terms: dict[str, Any], hc_up: bool) -> str:
    if any((t.get("name") or "").startswith("sa-watch-") and t.get("cwd") == root and t["state"] == "live"
           for t in terms.values()):
        return "on"
    if ref := watcher.get("ref"):
        return cache.slow(("watch", ref), 15, lambda: "on" if OrcaAdaptor().terminal_live(ref) else "off", "unknown")
    return "off" if hc_up else "unknown"


# ---- 組成畫面要的資料，欄位對應 web/src/data.ts ----

def shown_name(name: str) -> str:
    return "coordinator" if name == ROUTER else name


def excerpt(text: str, limit: int) -> str:
    return next((ln.strip("# ") for ln in text.splitlines() if ln.strip()), "")[:limit]


def assigned(w: dict[str, Any], posts: list[dict[str, Any]]) -> tuple[str, int, bool]:
    """成員現在屬於哪個 Stage、做到第幾輪、回報後有沒有又收到指派。

    同一位成員接著做下一輪或別的 Stage 時，成員紀錄不會更新，要看 Coordinator 最後把它指派到哪裡。"""
    mine = [p for p in posts if p["from"] == ROUTER and w["id"] in (p.get("to") or ())]
    home = where = (w.get("stage"), w.get("attempt", 1))
    if mine and mine[-1]["stage"] != home[0]:
        where = (mine[-1]["stage"], mine[-1].get("attempt", 1))
    rounds = [int(p.get("round") or 1) for p in mine if (p["stage"], p.get("attempt", 1)) == where]
    if where == home:
        rounds.append(int(w.get("round") or 1))
    done = max((p["seq"] for p in posts if p["from"] == w["id"] and p["kind"] == "done"), default=0)
    return where[0], max(rounds), bool(done and mine and mine[-1]["seq"] > done)


def member_view(w: dict[str, Any], posts: list[dict[str, Any]], s: str, doing: str = "",
                ask: dict[str, Any] | None = None) -> dict[str, Any]:
    stage, round_, _ = assigned(w, posts)
    done = next((p for p in reversed(posts) if p["from"] == w["id"] and p["kind"] == "done"
                 and p["stage"] == stage), None)
    verdicts = re.findall(r"VERDICT: (PASS|FAIL)", done["text"]) if done else []
    if "brief-ui-review" in (w.get("brief_path") or "") or w["id"].startswith("ui-"):
        kind = "ui"
    else:
        kind = "review" if w.get("kind") == "review" else "write"
    return {
        "id": w["id"], "cli": w.get("cli") or "", "kind": kind, "s": s, "doing": doing,
        "round": round_,
        "model": " ".join(filter(None, (w.get("cli"), w.get("model"), w.get("effort")))),
        "start": ms(w.get("started_at")),
        "end": ms(w.get("completed_at")) or ms(w.get("closed_at")) if s == "closed" else None,
        "done": done and done["seq"], "ask": ask and ask["seq"],
        "result": verdicts[-1] if verdicts else "DONE" if done else None,
    }


def stage_view(store: Path, sid: str, rec: dict[str, Any], workers: list[dict[str, Any]], posts: list[dict[str, Any]],
               asks: list[dict[str, Any]], terms: dict[str, Any], hc_up: bool) -> dict[str, Any]:
    live, closed = [], []
    for w in sorted(workers, key=lambda w: w.get("started_at") or ""):
        if w.get("status") == "closed":
            closed.insert(0, member_view(w, posts, "closed"))
            continue
        ask = next((a for a in reversed(asks) if a["from"] == w["id"]), None)
        s, doing = member_state(w, terms.get(w.get("backend_ref")), hc_up, ask, assigned(w, posts)[2])
        live.append(member_view(w, posts, s, doing, ask))
    live.sort(key=lambda m: RANK.index(m["s"]))

    stopped, why = stopped_status(rec), ""
    if live:
        s = live[0]["s"]
    elif stopped:
        s = "human"
        why = ("已停止" if stopped.startswith("halted") else "修正輪數用完") + "，等 Owner 決定"
    else:
        s = "tomerge" if gate_closable(rec) else "idle"
        reason = "verify-gate 通過" if s == "tomerge" else "沒有使用中的成員"
        why = f"{reason}，已關閉成員 {len(closed)} 人" if workers else "還沒派工"

    # 最近一次派工沒有啟動成功。下一次派工成功就會清掉
    if (failed := rec.get("dispatch_error")) and s != "tomerge" and not stopped:
        why = f"派工失敗：{failed['worker_id']} 沒有啟動（{failed['reason']}）"
        s = min(s, "error", key=lambda x: RANK.index(x) if x in RANK else len(RANK))

    gate = rec.get("last_gate")
    placed = sorted((w for w in workers if w.get("workdir")), key=lambda w: w.get("started_at") or "")
    used = [w for w in placed if w.get("status") != "closed"] or placed[-1:]
    dirs = dict.fromkeys(w["workdir"].replace(str(Path.home()), "~", 1) for w in used)
    brief = Path(rec.get("brief_path") or store / "stages" / sid / "brief.md")
    return {
        "id": sid, "goal": rec.get("goal") or "",
        "round": int(rec.get("round", 1)), "attempt": int(rec.get("attempt", 1)),
        "live": live, "closed": closed, "s": s, "why": why,
        "scope": cache.file(brief, parse_scope, []), "clash": [],
        "gate": gate and {"pass": bool(gate.get("pass")), "commit": gate.get("commit")},
        "dirs": list(dirs),
    }


def byline(p: dict[str, Any]) -> str:
    return shown_name(p.get("by") or p["from"])


def matches(p: dict[str, Any], word: str) -> bool:
    return word.lower() in f"{shown_name(p['from'])} {p['stage']} #{p['seq']} {p['kind']} {p['text']}".lower()


class Board:
    """一個專案未結 Stage 的留言，一次只給一段。"""

    def __init__(self, posts: list[dict[str, Any]], waiting: set[int]):
        self.posts, self.waiting = posts, waiting
        self.by_seq = {p["seq"]: p for p in posts}

    def view(self, p: dict[str, Any], full: bool) -> dict[str, Any]:
        text = p["text"] if full or p["seq"] in self.waiting else p["text"][:CLIP_CHARS]
        refs = {int(n) for n in re.findall(r"#(\d{1,9})", text)}
        return {
            "seq": p["seq"], "kind": p["kind"], "from": shown_name(p["from"]), "by": p.get("by") and shown_name(p["by"]),
            "to": [shown_name(t) for t in p["to"]], "at": ms(p["time"]), "stage": p["stage"],
            "round": int(p.get("round", 1)), "attempt": int(p.get("attempt", 1)),
            "text": text, "clipped": len(text) < len(p["text"]), "refs": sorted(n for n in refs if n in self.by_seq),
        }

    def page(self, stage: str | None = None, author: str | None = None, word: str = "", kinds: tuple[str, ...] = (),
             before: int | None = None, after: int | None = None, at: int | None = None) -> dict[str, Any]:
        """符合條件的一段：before／after 是某則之前／之後，at 是某則前後，都沒給就是最新的。"""
        in_stage = [p for p in self.posts if stage in (None, p["stage"])]
        found = [p for p in in_stage if author in (None, byline(p)) and (not word or p["kind"] in kinds or matches(p, word))]
        start, end = max(0, len(found) - PAGE_POSTS), len(found)
        if before is not None:
            end = bisect.bisect_left(found, before, key=lambda p: p["seq"])
            start = max(0, end - PAGE_POSTS)
        elif after is not None:
            start = bisect.bisect_right(found, after, key=lambda p: p["seq"])
            end = min(len(found), start + PAGE_POSTS)
        elif at is not None:
            hit = bisect.bisect_left(found, at, key=lambda p: p["seq"])
            start = min(start, max(0, hit - CONTEXT_POSTS))
            end = min(len(found), start + PAGE_POSTS)
        return {
            "posts": [self.view(p, full=p["seq"] == at) for p in found[start:end]],
            "older": start > 0, "newer": end < len(found),
            "last": self.posts[-1]["seq"] if self.posts else 0, "total": len(self.posts),
            "stages": Counter(p["stage"] for p in self.posts), "authors": Counter(map(byline, in_stage)),
        }


def project_view(store: Path, name: str, terms: dict[str, Any], hc_up: bool) -> tuple[dict[str, Any], Board]:
    state = cache.file(store / "state.json", json.loads, {})
    members = cache.file(store / "members.json", json.loads, {})
    config = cache.file(store / "config.json", json.loads, {})
    posts = cache.file(store / "board.jsonl", parse_board, [])
    recs = {sid: rec for sid, rec in (state.get("stages") or {}).items() if not rec.get("closed")}
    shown = [p for p in posts if p.get("stage") in recs]
    by_seq = {p["seq"]: p for p in shown}

    everyone = list((members.get("workers") or {}).values())
    asks = [{"seq": a["seq"], "from": a["from"], "stage": sid, "text": excerpt(by_seq[a["seq"]]["text"], 200)}
            for sid, rec in sorted(recs.items())
            for a in unresolved_asks(shown, sid, int(rec.get("attempt", 1)), everyone)]
    groups: dict[str, list[dict[str, Any]]] = {}
    for w in everyone:
        groups.setdefault(assigned(w, shown)[0], []).append(w)
    stages = [stage_view(store, sid, rec, groups.get(sid, []), shown, asks, terms, hc_up)
              for sid, rec in sorted(recs.items())]
    open_stages = [s for s in stages if s["s"] != "tomerge"]
    for s in open_stages:
        s["clash"] = [o["id"] for o in open_stages
                      if o is not s and any(overlap(p, q) for p in s["scope"] for q in o["scope"])]

    def last(author: str) -> dict[str, Any] | None:
        p = next((p for p in reversed(shown) if (p.get("by") or p["from"]) == author), None)
        return p and {"seq": p["seq"], "text": excerpt(p["text"], 160)}

    router = members.get("router") or {}
    lead, lead_doing = LEAD.get(lead_state(router, terms, hc_up), LEAD["unknown"])
    watchdog = {**DEFAULT_WATCHDOG, **(config.get("watchdog") or {})}
    view = {
        "id": store.name, "name": name, "stages": stages, "asks": asks, "posts": len(shown),
        "lead": {"s": lead, "doing": lead_doing, "last": last(ROUTER),
                 "ref": f"{router['ade']}:{router['ref']}" if router.get("ref") else None},
        "watch": {"s": watch_state(members.get("watcher") or {}, config.get("project_root"), terms, hc_up),
                  "every": watchdog["poll_interval_sec"], "last": last(WATCHER)},
    }
    return view, Board(shown, {a["seq"] for a in asks})


def snapshot(home: Path) -> tuple[dict[str, Any], dict[str, Board]]:
    terms = terminals()
    index = cache.slow("index", 30, lambda: repo_index(home)[0], {})
    projects, boards = [], {}
    for store in sorted(p.parent for p in (home / ".superagent").glob("*/state.json")):
        name = (index.get(store.name) or {}).get("name") or store.name
        try:
            view, boards[store.name] = project_view(store, name, terms or {}, terms is not None)
        except Exception as exc:  # 一個專案的紀錄壞掉，不能讓其他專案跟著看不到
            view = {"id": store.name, "name": name, "error": f"{type(exc).__name__}: {exc}", "stages": []}
        projects.append(view)
    return {"hc": terms is not None, "projs": projects}, boards


# ---- HTTP ----

class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, home: Path, port: int):
        super().__init__(("127.0.0.1", port), Handler)
        self.home = home
        self.hosts = {f"{name}:{self.server_port}" for name in ("127.0.0.1", "localhost")}
        self.lock = threading.Lock()
        self.latest: tuple[float, Any, Any] | None = None

    def data(self) -> tuple[Any, Any]:
        # 別的請求正在更新時直接回上一份，只有第一次才等
        if self.lock.acquire(blocking=self.latest is None):
            try:
                if self.latest is None or time.monotonic() - self.latest[0] > SNAPSHOT_SEC:
                    view = snapshot(self.home)
                    self.latest = (time.monotonic(), *view)
            finally:
                self.lock.release()
        return self.latest[1:]


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        api = url.path.startswith("/api/")
        # Host 擋 DNS rebinding。頁面本身沒有資料，從別的網頁點連結進來要能開，所以跨站只擋 API
        cross = api and self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none")
        if self.headers.get("Host") not in self.server.hosts or cross:
            return self.reply(403, {"error": "forbidden"})
        if api:
            return self.api(url.path, parse_qs(url.query))
        file = DIST / url.path.lstrip("/")
        if file.parent != DIST or not file.is_file():
            file = DIST / "index.html"  # 其他路徑都是前端的路由
        self.reply(200, file.read_bytes(), TYPES.get(file.suffix, "text/html"))

    def api(self, path: str, query: dict[str, list[str]]) -> None:
        def text(key: str) -> str | None:
            return query.get(key, [None])[0]

        def number(key: str) -> int | None:
            value = text(key) or ""
            return int(value) if re.fullmatch(r"[0-9]{1,9}", value) else None

        if path == "/api/who":
            return self.reply(200, {"app": "superagent-dashboard", "home": str(self.server.home)})
        if path == "/api/state":
            return self.reply(200, self.server.data()[0])
        board = self.server.data()[1].get(text("p") or "") if path in ("/api/board", "/api/post") else None
        if board and path == "/api/board":
            return self.reply(200, board.page(text("stage"), text("from"), text("q") or "", tuple(query.get("kind", ())),
                                              number("before"), number("after"), number("at")))
        if board and (post := board.by_seq.get(number("seq"))):
            return self.reply(200, board.view(post, full=True))
        self.reply(404, {"error": "not found"})

    def reply(self, code: int, body: Any, mime: str = "application/json") -> None:
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        tag = f'"{hashlib.sha1(body).hexdigest()[:16]}"'
        if code == 200 and self.headers.get("If-None-Match") == tag:
            code, body = 304, b""
        self.send_response(code)
        for name, value in {**HEADERS, "Content-Type": f"{mime}; charset=utf-8", "ETag": tag,
                            "Content-Length": str(len(body))}.items():
            self.send_header(name, value)
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:  # 瀏覽器先關了連線
            pass

    def log_message(self, *_: Any) -> None:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="superagent 監看網頁（唯讀，只綁 127.0.0.1）")
    parser.add_argument("--port", type=int, default=7420)
    port = parser.parse_args().port
    home, url = superagent_home(), f"http://127.0.0.1:{port}"
    try:
        server = Server(home, port)
    except OSError as exc:
        try:
            with urllib.request.urlopen(f"{url}/api/who", timeout=2) as res:
                running = json.load(res).get("home")
        except (OSError, ValueError, AttributeError):
            running = None
        if running == str(home):
            print(f"已經在執行：{url}")
            return 0
        print(f"無法使用 port {port}（{exc.strerror}），請用 --port 指定別的", file=sys.stderr)
        return 1
    print(f"superagent 監看網頁：{url}（{home}）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
