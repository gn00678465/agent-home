"""python3 -m unittest dashboard/test_server.py"""

from __future__ import annotations

import http.client
import itertools
import json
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
        self.assertIn("收尾", self.check("standby", ready, term("working")))
        self.check("error", worker("a", alert_count=1), term("working"))
        self.assertEqual(self.check("working", w, term("working", title="✳ 跑測試")), "跑測試")
        self.check("stopped", w, term("idle"))
        self.check("unknown", w, term())
        self.check("working", worker("a", started_at=server.time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())), term())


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
        self.assertEqual([(x["seq"], x["from"]) for x in board], [(1, "coordinator"), (2, "a")])

        self.posts.append(post(4, "router", "answer", "選 A", to=["a"], reply_to=2))
        self.write()
        p = self.project()
        self.assertEqual((p["asks"], p["stages"][0]["s"]), ([], "working"))

        self.terms = None
        self.assertEqual(self.project()["stages"][0]["s"], "unknown")

    def test_stage_without_members(self) -> None:
        self.workers = {"a": worker("a", status="closed", closed_at=AT)}
        self.posts.append(post(4, "a", "done", "VERDICT: FAIL\n修正後\nVERDICT: PASS"))
        gate = {"pass": True, "commit": "abc", "round": 1, "attempt": 1}
        for want, extra in (("idle", {}), ("tomerge", {"last_gate": gate}), ("human", {"last_gate": gate, "status": "halted:x"})):
            self.stages["s1"] = {"goal": "g", "round": 1, "attempt": 1, **extra}
            self.write()
            s = self.project()["stages"][0]
            self.assertEqual((s["s"], s["live"], s["closed"][0]["result"]), (want, [], "PASS"))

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
