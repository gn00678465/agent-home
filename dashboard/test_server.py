"""python3 -m unittest dashboard/test_server.py"""

from __future__ import annotations

import http.client
import itertools
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402
from sa.stage import glob_regex  # noqa: E402

AT = "2026-01-01T00:00:00Z"


def worker(wid: str, **over) -> dict:
    return {"id": wid, "stage": "s1", "round": 1, "attempt": 1, "kind": "write", "ade": "hc", "cli": "claude",
            "model": "opus", "effort": "high", "backend_ref": f"ref-{wid}", "status": "active", "started_at": AT, **over}


def post(seq: int, sender: str, kind: str, text: str, **over) -> dict:
    return {"seq": seq, "from": sender, "to": ["router"], "kind": kind, "text": text, "time": AT,
            "stage": "s1", "round": 1, "attempt": 1, **over}


def term(state: str | None = None, life: str = "live", **over) -> dict:
    return {"state": life, "status": {"state": state} if state else None, **over}


class Overlap(unittest.TestCase):
    def test_agrees_with_the_verify_gate_globs(self) -> None:
        """任何同時符合兩個 glob 的路徑存在時，一定要回報重疊；短路徑窮舉不到時，一定不重疊。"""
        globs = ["a", "a/", "a/**", "a/*", "**/a", "**", "*", "a*", "*b", "?", "a?", "a/b", "a/**/b", "**/b", "*/b", "ab", "**b"]
        paths = ["".join(p) for n in range(1, 7) for p in itertools.product("ab/", repeat=n)]
        paths = [p for p in paths if "//" not in p and not p.startswith("/") and not p.endswith("/")]
        hits = {g: {p for p in paths if glob_regex(g).fullmatch(p)} for g in globs}
        for a, b in itertools.product(globs, repeat=2):
            self.assertEqual(server.overlap(a, b), bool(hits[a] & hits[b]), (a, b))


class HcSocket(unittest.TestCase):
    def test_path_follows_the_platform(self) -> None:
        env = {"HOME": "/home/u", "XDG_RUNTIME_DIR": "/run/user/1"}
        for platform, want in (("linux", "/run/user/1/herdr-core/default.sock"),
                               ("darwin", "/home/u/.local/state/herdr-core/default/default.sock")):
            with self.subTest(platform), mock.patch.dict(os.environ, env), mock.patch.object(sys, "platform", platform):
                self.assertEqual(server.hc_socket(), want)


class MemberState(unittest.TestCase):
    def check(self, want: str, w: dict, t: dict | None, *, hc: bool = True, ask: dict | None = None) -> str:
        s, doing = server.member_state(w, t, hc, ask)
        self.assertEqual(s, want, doing)
        return doing

    def test_priority(self) -> None:
        w, ready, ask = worker("a"), worker("a", status="ready"), {"seq": 7}
        self.assertIn("#7", self.check("human", w, None, hc=False, ask=ask))
        self.check("unknown", w, None, hc=False)
        self.check("unknown", worker("a", ade="orca"), term("working"))
        self.check("human", w, term("blocked"))
        self.assertIn("#7", self.check("error", w, None, ask=ask))
        self.assertIn("exit 2", self.check("error", w, term(life="finished", exit_code=2), ask=ask))
        self.check("error", w, term("error"))
        self.check("human", w, term("idle"), ask=ask)
        self.check("standby", ready, None)
        self.check("standby", ready, term("done"))
        self.assertIn("還在執行", self.check("working", ready, term("working")))
        self.assertEqual(server.member_state(ready, term("working", title="✳ 量測"), True, None, True), ("working", "量測"))
        self.check("error", worker("a", alert_count=1), term("working"))
        self.assertEqual(self.check("working", w, term("working", title="✳ 跑測試")), "跑測試")
        self.check("stopped", w, term("idle"))
        self.check("unknown", w, term())
        self.check("working", worker("a", started_at=server.time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())), term())


    def test_never_contradicts_hc(self) -> None:
        """登記狀態 × 平台 × hc 是否連得上 × terminal 狀態 × 待答 × 警報，全部組合。"""
        states = [None, "working", "blocked", "idle", "done", "error"]
        terms = [None] + [term(s, life) for s in states for life in ("live", "finished")]
        for status, ade, hc, t, ask, alert in itertools.product(
                ("active", "ready"), ("hc", "orca"), (True, False), terms, (None, {"seq": 7}), (0, 1)):
            s, doing = server.member_state(worker("a", status=status, ade=ade, alert_count=alert), t, hc, ask)
            with self.subTest(status=status, ade=ade, hc=hc, term=t, ask=ask, alert=alert, shown=s):
                self.assertIn(s, server.RANK)
                self.assertTrue(doing or s == "working")
                seen = ade == "hc" and hc
                live = (t["status"] or {}).get("state") if seen and t and t["state"] == "live" else None
                if live == "working":
                    self.assertNotIn(s, ("standby", "stopped", "unknown"))
                    if not ask and not alert:
                        self.assertEqual(s, "working")
                if live == "blocked":
                    self.assertEqual(s, "human")
                if status == "active" and ask:  # 沒答覆的提問一定看得到
                    self.assertIn(s, ("human", "error"))
                if seen and status == "active" and (t is None or t["state"] == "finished"):
                    self.assertIn(s, ("error", "human"))
                if not seen:
                    self.assertIn(s, ("unknown", "human"))
                if s == "working" and seen:
                    self.assertIn(live, ("working", None))


class BoardPages(unittest.TestCase):
    def setUp(self) -> None:
        self.posts = [post(n, "router" if n % 3 else "impl", "note", f"第 {n} 則 #{n - 1} #9999", stage=f"s{n % 2}")
                      for n in range(1, 101)]
        self.board = server.Board(self.posts, waiting=set())

    def walk(self, side: str, start: dict, **where) -> list[int]:
        seqs, page = [p["seq"] for p in start["posts"]], start
        while page[side]:
            page = self.board.page(**where, **{"before": seqs[0]} if side == "older" else {"after": seqs[-1]})
            more = [p["seq"] for p in page["posts"]]
            self.assertTrue(more)
            seqs = more + seqs if side == "older" else seqs + more
        return seqs

    def test_pages_join_without_gaps_or_repeats(self) -> None:
        for where in ({}, {"stage": "s1"}, {"author": "impl"}, {"stage": "s0", "author": "coordinator", "word": "則"}):
            want = [p["seq"] for p in self.posts if where.get("stage") in (None, p["stage"])
                    and where.get("author") in (None, server.byline(p))]
            self.assertEqual(self.walk("older", self.board.page(**where), **where), want)
            for at in (1, 50, 100):
                start = self.board.page(**where, at=at)
                seqs = [p["seq"] for p in start["posts"]]
                self.assertEqual(at in seqs, at in want)
                older = self.walk("older", start, **where)
                self.assertEqual(older[:-len(seqs)] + self.walk("newer", start, **where), want)

    def test_search_covers_the_full_text_and_the_given_kinds(self) -> None:
        self.posts[4]["text"] = "x" * 5000 + "藏在後面 VERIFY"
        self.posts[7]["kind"] = "ruling"
        found = lambda **q: [p["seq"] for p in self.board.page(**q)["posts"]]  # noqa: E731
        self.assertEqual(found(word="verify"), [5])
        self.assertEqual(found(word="裁定", kinds=("ruling",)), [8])
        self.assertEqual(found(word="沒有"), [])
        self.assertEqual(found(word="#42 "), [42, 43])

    def test_long_text_is_clipped_unless_it_must_be_read(self) -> None:
        self.posts[-1]["text"] = "x" * 5000
        clipped = lambda **q: self.board.page(**q)["posts"][-1]["clipped"]  # noqa: E731
        self.assertEqual((clipped(), clipped(at=100)), (True, False))
        self.board.waiting.add(100)
        self.assertFalse(clipped())
        self.assertEqual(self.board.page()["posts"][-2]["refs"], [98])  # 只連到存在的留言

    def test_a_page_stays_small_however_long_the_board_is(self) -> None:
        many = [post(n, "impl", "done", "回報" * 20_000) for n in range(1, 2461)]
        page = json.dumps(server.Board(many, set()).page(), ensure_ascii=False).encode()
        self.assertLess(len(page), 100 * 1024)


class Store(unittest.TestCase):
    """真的寫出紀錄檔，從 HTTP 讀回來。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.terms: dict | None = {"ref-a": term("working", title="改檔案")}
        patch = mock.patch("server.terminals", side_effect=lambda: self.terms)
        patch.start()
        self.addCleanup(patch.stop)
        self.stages = {"s1": {"goal": "目標", "round": 1, "attempt": 1}, "old": {"closed": True}}
        self.workers = {"a": worker("a")}
        self.posts = [post(1, "router", "brief", "# 交辦", to=["a"]), post(2, "a", "ask", "選 A？\n還是 B"),
                      post(3, "x", "note", "舊的", stage="old")]
        self.write()
        self.httpd = server.Server(self.home, 0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def write(self, key: str = "demo") -> Path:
        store = self.home / ".superagent" / key
        store.mkdir(parents=True, exist_ok=True)
        (store / "state.json").write_text(json.dumps({"stages": self.stages}))
        (store / "members.json").write_text(json.dumps({"router": None, "workers": self.workers}))
        (store / "config.json").write_text(json.dumps({"project_root": "/p"}))
        lines = [json.dumps(p, ensure_ascii=False) for p in self.posts]
        (store / "board.jsonl").write_text("\n".join(lines) + '\n{"seq": 9, "fr', encoding="utf-8")
        return store

    def get(self, path: str, **headers: str):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        res = conn.getresponse()
        return res.status, res.read(), res

    def project(self, key: str = "demo") -> dict:
        self.httpd.latest = None
        return next(p for p in json.loads(self.get("/api/state")[1])["projs"] if p["id"] == key)

    def test_open_stage_members_asks_and_board(self) -> None:
        p = self.project()
        self.assertEqual([s["id"] for s in p["stages"]], ["s1"])
        self.assertEqual(p["asks"], [{"seq": 2, "from": "a", "stage": "s1", "text": "選 A？"}])
        self.assertEqual((p["stages"][0]["s"], p["stages"][0]["live"][0]["ask"]), ("human", 2))
        board = json.loads(self.get("/api/board?p=demo")[1])
        self.assertEqual([(x["seq"], x["from"]) for x in board["posts"]], [(1, "coordinator"), (2, "a")])
        self.assertEqual((board["last"], board["stages"], board["authors"]), (2, {"s1": 2}, {"coordinator": 1, "a": 1}))
        self.assertEqual(json.loads(self.get("/api/post?p=demo&seq=2")[1])["text"], "選 A？\n還是 B")
        for bad in ("/api/post?p=demo&seq=3", "/api/post?p=demo&seq=x", "/api/post?p=demo", "/api/board?p=none", "/api/board"):
            self.assertEqual(self.get(bad)[0], 404, bad)
        self.assertEqual(self.get("/api/board?p=demo&before=x&at=-1&after=%C2%B2")[0], 200)

        self.posts.append(post(4, "router", "answer", "選 A", to=["a"], reply_to=2))
        self.write()
        p = self.project()
        self.assertEqual((p["asks"], p["stages"][0]["s"]), ([], "working"))

        self.terms = None
        self.assertEqual(self.project()["stages"][0]["s"], "unknown")

    def test_a_failed_dispatch_is_shown_with_its_reason(self) -> None:
        error = {"at": AT, "worker_id": "b", "reason": "名稱已被使用"}
        gate = {"pass": True, "commit": "abc", "round": 1, "attempt": 1}
        self.stages = {"s1": {"dispatch_error": error}, "s2": {"dispatch_error": error},
                       "s3": {"dispatch_error": error, "last_gate": gate}, "s4": {"dispatch_error": error, "status": "halted:x"}}
        self.write()
        got = {s["id"]: (s["s"], s["why"]) for s in self.project()["stages"]}
        text = "派工失敗：b 沒有啟動（名稱已被使用）"
        self.assertEqual((got["s1"], got["s2"]), (("human", text), ("error", text)))  # s1 的成員在提問
        self.assertIn("等 Owner 決定", got["s4"][1])
        self.assertEqual(got["s3"][0], "tomerge")

    def test_projects_of_one_coordinator_share_its_ref(self) -> None:
        for key, router in (("p1", {"ade": "hc", "ref": "t1"}), ("p2", {"ade": "hc", "ref": "t1"}), ("p3", {"ade": "none", "ref": None})):
            store = self.write(key)
            (store / "members.json").write_text(json.dumps({"router": router, "workers": {}}))
        self.assertEqual([self.project(k)["lead"]["ref"] for k in ("p1", "p2", "p3", "demo")], ["hc:t1", "hc:t1", None, None])

    def test_stage_without_members(self) -> None:
        self.workers = {"a": worker("a", status="closed", closed_at=AT)}
        self.posts.append(post(4, "a", "done", "VERDICT: FAIL\n修正後\nVERDICT: PASS"))
        gate = {"pass": True, "commit": "abc", "round": 1, "attempt": 1}
        for want, extra in (("idle", {}), ("tomerge", {"last_gate": gate}), ("human", {"last_gate": gate, "status": "halted:x"})):
            self.stages["s1"] = {"goal": "g", "round": 1, "attempt": 1, **extra}
            self.write()
            s = self.project()["stages"][0]
            self.assertEqual((s["s"], s["live"], s["closed"][0]["result"]), (want, [], "PASS"))

    def test_a_member_kept_for_the_next_round_is_shown_in_it(self) -> None:
        """Coordinator 讓同一位成員接著做下一輪時，成員紀錄的輪次不會更新。"""
        self.stages["s1"]["round"] = 2
        self.workers = {"a": worker("a", status="ready"), "b": worker("b", status="ready"),
                        "c": worker("c", status="closed"), "d": worker("d", attempt=2)}
        self.posts += [post(4, "router", "ruling", "接著做第 2 輪", to=["a", "c", "d"], round=2),
                       post(5, "router", "ruling", "給整個 Stage", to=[], round=2)]
        self.write()
        s = self.project()["stages"][0]
        self.assertEqual({m["id"]: m["round"] for m in s["live"] + s["closed"]}, {"a": 2, "b": 1, "c": 2, "d": 1})

    def test_a_member_sent_to_another_stage_moves_there(self) -> None:
        """Coordinator 讓同一位成員接著做別的 Stage 時，成員紀錄的 Stage 不會更新。"""
        self.stages["s2"] = {"goal": "g", "round": 2, "attempt": 1}
        self.workers = {"a": worker("a", status="ready", round=3)}
        self.terms = {"ref-a": {**term("working"), "status": {"state": "working", "msg": "跑測試"}}}
        self.posts = [post(1, "a", "done", "s1 好了"), post(2, "router", "ruling", "換做 s2", to=["a"], stage="s2", round=2)]

        def seen() -> list:
            self.write()
            return [(s["id"], s["s"], [(m["round"], m["done"], m["doing"]) for m in s["live"]])
                    for s in self.project()["stages"]]
        self.assertEqual(seen(), [("s1", "idle", []), ("s2", "working", [(2, None, "跑測試")])])
        self.posts.append(post(3, "a", "note", "看過 s1 的裁定"))  # 成員自己的留言不算指派
        self.posts.append(post(4, "a", "done", "s2 好了", stage="s2", round=1))
        self.assertEqual(seen(), [("s1", "idle", []), ("s2", "working", [(2, 4, "已回報，但還在執行：跑測試")])])
        self.stages["s2"]["closed"] = True
        self.assertEqual([(i, r[0][0]) for i, _, r in seen()], [("s1", 3)])

    def test_an_ask_follows_a_member_to_its_next_stage(self) -> None:
        self.stages["s2"] = {"goal": "g", "round": 1, "attempt": 1}
        self.posts.append(post(4, "router", "note", "先做 s2", to=["a"], stage="s2"))
        self.write()
        p = self.project()
        self.assertEqual([(s["id"], s["s"]) for s in p["stages"]], [("s1", "idle"), ("s2", "human")])
        self.assertEqual([(a["seq"], a["stage"]) for a in p["asks"]], [(2, "s1")])

    def test_workspaces_of_members_in_use(self) -> None:
        self.workers = {"a": worker("a", workdir="/w/impl"), "b": worker("b", workdir="/w/review"),
                        "c": worker("c", workdir="/w/impl"),
                        "d": worker("d", status="closed", workdir="/w/old", started_at="2099-01-01T00:00:00Z")}
        self.write()
        self.assertEqual(self.project()["stages"][0]["dirs"], ["/w/impl", "/w/review"])
        for w in self.workers.values():
            w["status"] = "closed"
        self.write()
        self.assertEqual(self.project()["stages"][0]["dirs"], ["/w/old"])

    def test_scope_clash_ignores_stages_waiting_to_merge(self) -> None:
        gate = {"pass": True, "commit": "abc", "round": 1, "attempt": 1}
        self.workers = {}
        self.stages = {"s1": {}, "s2": {}, "s3": {"last_gate": gate}}
        store = self.write()
        for sid, scope in (("s1", "src/**"), ("s2", "src/a.py"), ("s3", "src/**")):
            (store / "stages" / sid).mkdir(parents=True)
            (store / "stages" / sid / "brief.md").write_text(f"```scope\n# 註解\n{scope}\n```\n")
        self.assertEqual([s["clash"] for s in self.project()["stages"]], [["s2"], ["s1"], []])

    def test_a_broken_store_does_not_hide_the_others(self) -> None:
        (self.write("broken") / "state.json").write_text('{"stages": {')
        self.assertIn("error", self.project("broken"))
        self.assertNotIn("error", self.project())
        self.assertEqual(self.get("/api/board?p=broken")[0], 404)

    def test_requests_from_other_sites_are_refused(self) -> None:
        self.assertEqual(self.get("/api/state", Host="evil.test")[0], 403)
        self.assertEqual(self.get("/", Host="evil.test")[0], 403)
        self.assertEqual(self.get("/api/state", Sec_Fetch_Site="cross-site")[0], 403)
        self.assertEqual(self.get("/", Sec_Fetch_Site="cross-site")[0], 200)

    def test_static_files_and_routes(self) -> None:
        index = (server.DIST / "index.html").read_bytes()
        for path in ("/", "/p/demo/s1", "/../server.py", "/%2e%2e/server.py", "/assets/none.js"):
            self.assertEqual(self.get(path)[1], index, path)
        code, _, res = self.get("/app.js")
        self.assertEqual((code, res.headers["Content-Type"]), (200, "text/javascript; charset=utf-8"))
        self.assertEqual(self.get("/app.js", If_None_Match=res.headers["ETag"])[:2], (304, b""))


if __name__ == "__main__":
    unittest.main()
