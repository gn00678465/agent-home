"""Run: uv run python -m unittest discover -s <skill>/tests"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from argparse import Namespace
from datetime import timedelta
from pathlib import Path
from typing import Iterator
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from sa.adaptors import ADAPTORS, LaunchRequest, get_adaptor  # noqa: E402
from sa.adaptors.hc_adaptor import HcAdaptor  # noqa: E402
from sa.ade import ensure_watcher, is_router_live, notify, watcher_name  # noqa: E402
from sa.board import cli_cmd, notice_text, post_message  # noqa: E402
from sa.hooks import stop_decision  # noqa: E402
from sa.overview import collect, format_row, repo_index, unresolved_asks  # noqa: E402
from sa.screen import detect_interactive_block  # noqa: E402
from sa.stage import check_scope, glob_regex  # noqa: E402
from sa.store import (SCRIPT, Repo, default_home, iso_str, parse_iso, parse_remote_key, repo_key,  # noqa: E402
                      stage_phase)
from sa.watch import watch_fast_tick, watch_tick  # noqa: E402
from superagent import main  # noqa: E402


REAL_HC_SEND = HcAdaptor.send  # Base patches it out; delivery tests put it back over a fake hc


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home, self.proj = root / "home", root / "proj"
        self.home.mkdir()
        self.proj.mkdir()
        for d in (self.home, self.proj):
            subprocess.run(["git", "-C", str(d), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.proj), "remote", "add", "origin", "git@github.com:own/demo.git"], check=True)
        self.env = {k: os.environ.pop(k, None) for k in ("SUPERAGENT_HOME", "HC_TERMINAL_ID", "ORCA_TERMINAL_HANDLE",
                                                             "ORCA_AGENT_SESSION_ID", "CLAUDE_CODE_SESSION_ID")}
        os.environ["SUPERAGENT_HOME"] = str(self.home)
        # A worker or router ref can name a live hc terminal on this machine (the Coordinator's own); tests never type into one.
        hc_send = mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.send", return_value={"sent": False, "stderr": "hc send disabled in tests"})
        hc_send.start()
        self.addCleanup(hc_send.stop)
        # `dispatch` starts a real `watch --loop` where hc is installed; it would outlive the test's temporary folder.
        watcher = mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "disabled in tests"})
        watcher.start()
        self.addCleanup(watcher.stop)
        # `board` asks Orca; tests never reach this machine's real one. BoardOrca puts the query back over a fake orca.
        self.orca_off = mock.patch("sa.board._orca_json", side_effect=RuntimeError("orca disabled in tests"))
        self.orca_off.start()
        self.addCleanup(self.orca_off.stop)
        self.run_cli("init", "--use-defaults")
        self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--base", "HEAD")
        self.repo = Repo(self.proj)

    def tearDown(self) -> None:
        for k, v in self.env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        self.tmp.cleanup()

    def run_cli(self, *argv: str) -> int:
        rc = main([argv[0], "--project", str(self.proj), *argv[1:]])
        if argv[0] == "stage-new" and rc == 0:
            # The demo project has no CI, and the gate rejects a brief that leaves the skeleton's `ci` block empty.
            brief = Repo(self.proj).stage_dir(argv[argv.index("--stage") + 1]) / "brief.md"
            brief.write_text(brief.read_text(encoding="utf-8").replace("```ci\n```", "```ci\nnone: demo\n```"), encoding="utf-8")
        return rc

    def head_sha(self) -> str:
        """The project's HEAD, committing an empty one first if the repo has none; s1's base is HEAD, so the diff is empty."""
        git = ["git", "-C", str(self.proj)]
        if subprocess.run([*git, "rev-parse", "--verify", "-q", "HEAD"], capture_output=True).returncode:
            subprocess.run([*git, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init"],
                           check=True)
        return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    def add_worker(self, wid: str, ade: str = "hc", marker: str | None = None, stage: str = "s1") -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"][wid] = {"id": wid, "stage": stage, "role": "impl", "ade": ade, "backend_ref": wid,
                                 "report_path": str(self.repo.stage_dir(stage) / f"{wid}.md"), "expected_marker": marker,
                                 "watch_logs": [], "status": "active", "last_progress_at": "2026-01-01T00:00:00Z",
                                 "last_read_seq": 0, "alert_count": 0}
            self.repo.save_members(m)

    def tick(self, now: str, probes: dict) -> dict:
        mock = Path(self.tmp.name) / "probe.json"
        mock.write_text(json.dumps(probes))
        return watch_tick(self.repo, Namespace(now=now, mock_probe=str(mock), auto_nudge=True))


class RemoteKey(unittest.TestCase):
    def test_forms(self) -> None:
        self.assertEqual(parse_remote_key("git@github.com:own/demo.git"), "own-demo")
        self.assertEqual(parse_remote_key("https://gitlab.x/grp/sub/demo"), "grp-sub-demo")
        self.assertEqual(parse_remote_key("ssh://git@host:22/own/demo.git"), "own-demo")
        self.assertIsNone(parse_remote_key("not a url"))


class Board(Base):
    def test_store_location_and_ignore(self) -> None:
        self.assertEqual(self.repo.dir, self.home / ".superagent" / "own-demo")
        self.assertIn(".superagent/", (self.home / ".gitignore").read_text(encoding="utf-8"))

    def test_post_read_cursor_and_done(self) -> None:
        self.add_worker("w1")
        self.add_worker("w2")
        post_message(self.repo, "w1", ["router"], "done", "ok")
        post_message(self.repo, "router", ["all"], "note", "hi")
        m = self.repo.load_members()
        self.assertEqual(m["workers"]["w1"]["status"], "ready")
        # `all` expands to live workers other than the sender; w1 is ready, so still included.
        self.assertEqual(self.repo.read_board()[-1]["to"], ["w1", "w2"])
        self.assertEqual(self.run_cli("read", "--as", "w2"), 0)
        self.assertEqual(self.repo.load_members()["workers"]["w2"]["last_read_seq"], 2)

    def test_unknown_recipient_rejected(self) -> None:
        with self.assertRaises(ValueError):
            post_message(self.repo, "router", ["ghost"], "note", "x")

    def test_home_override_travels_with_commands(self) -> None:
        cmd = cli_cmd("read", self.repo, "--as", "w1")
        self.assertEqual(cmd.split(" ", 1)[0], "env")
        self.assertIn(f"SUPERAGENT_HOME={self.home.resolve()}", cmd)

    def test_worker_commands_prefer_python3_over_uv_without_cache(self) -> None:
        # Prefer python3 (>= 3.10) over uv run --no-cache; fall back to uv run --no-cache when python3 is absent or < 3.10.
        with mock.patch("sa.store._python3_meets_min", return_value=True), \
                mock.patch("sa.store.shutil.which", return_value="/usr/bin/uv"):
            cmd = cli_cmd("post", self.repo, "--as", "w1")
            self.assertIn(" python3 ", cmd)
            self.assertNotIn("uv run", cmd)
        with mock.patch("sa.store._python3_meets_min", return_value=False), \
                mock.patch("sa.store.shutil.which", return_value="/usr/bin/uv"):
            self.assertIn(" uv run --no-cache ", cli_cmd("post", self.repo, "--as", "w1"))
            post = {"seq": 1, "from": "w1", "to": ["router"], "kind": "done", "text": "ok"}
            self.assertIn(" uv run --no-cache ", notice_text(self.repo, post, "router"))  # the pushed `read` command
            self.assertIn("--no-cache", ensure_watcher(self.repo, dry_run=True)["command"])


    def test_watcher_does_not_need_router_on_hc(self) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade="orca", ref="term_x")
            self.repo.save_members(m)
        res = ensure_watcher(self.repo, dry_run=True)
        self.assertTrue(res["started"])
        # Orca takes mail only from its own terminals, so the loop for an Orca Coordinator runs in one.
        self.assertEqual(res["command"][1:3], ["terminal", "create"])
        script = res["command"][res["command"].index("--command") + 1]
        self.assertIn("--loop", script)
        self.assertTrue(script.endswith("; exit"))

class Watch(Base):
    def test_stopped_worker_nudged_once_then_alerts(self) -> None:
        self.add_worker("w1")
        probe = {"w1": {"agent_status": "idle", "screen_text": "same"}}
        self.tick("2026-01-01T00:00:00Z", probe)  # first probe counts as progress
        r = self.tick("2026-01-01T00:04:00Z", probe)
        self.assertEqual(r["events"][0]["event"], "AUTO_NUDGED")
        self.assertTrue(r["events"][0]["nudge_result"]["dry_run"])
        r = self.tick("2026-01-01T00:08:00Z", probe)
        self.assertEqual(r["events"][0]["event"], "STOPPED_NO_POST")
        self.assertTrue(r["events"][0]["should_notify"])
        self.assertEqual(self.repo.read_board()[-1]["kind"], "alert")

    def test_marker_without_post_is_posted_for_worker(self) -> None:
        self.add_worker("w1", marker="IMPL DONE")
        Path(self.repo.load_members()["workers"]["w1"]["report_path"]).write_text("x\nIMPL DONE\n")
        self.tick("2026-01-01T00:00:00Z", {})
        last = self.repo.read_board()[-1]
        self.assertEqual((last["from"], last["kind"], last["by"]), ("w1", "done", "watch"))
        self.assertEqual(self.repo.load_members()["workers"]["w1"]["status"], "ready")

    def test_router_unread_alerts_once_per_seq(self) -> None:
        self.add_worker("w1", ade="native")
        post_message(self.repo, "w1", ["router"], "ask", "?")
        later = "2099-01-01T00:00:00Z"
        events = [e["event"] for e in self.tick(later, {})["events"]]
        self.assertIn("ROUTER_UNREAD", events)
        events = [e["event"] for e in self.tick(later, {})["events"]]
        self.assertNotIn("ROUTER_UNREAD", events)

    def test_silent_hang(self) -> None:
        self.add_worker("w1")
        probe = {"w1": {"agent_status": "working", "screen_text": "same"}}
        self.tick("2026-01-01T00:00:00Z", probe)
        r = self.tick("2026-01-01T00:11:00Z", probe)
        self.assertEqual(r["events"][0]["event"], "SILENT_HANG")
        self.assertTrue(Path(r["events"][0]["incident_path"]).is_file())

    def test_alerts_split_by_worker_stage(self) -> None:
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        self.assertEqual(self.repo.load_state()["active_stage"], "s2")
        self.add_worker("w1")
        self.add_worker("w2", stage="s2")
        probe = {w: {"agent_status": "working", "screen_text": "same"} for w in ("w1", "w2")}
        self.tick("2026-01-01T00:00:00Z", probe)
        self.tick("2026-01-01T00:11:00Z", probe)
        alerts = [p for p in self.repo.read_board() if p["kind"] == "alert"]
        self.assertEqual([(p["stage"], "w1:" in p["text"], "w2:" in p["text"]) for p in alerts],
                         [("s1", True, False), ("s2", False, True)])


BLOCKED = {"sent": False, "stderr": '{"error":{"kind":"blocked","message":"t16b is blocked (question)"}}'}


class NoticeReconcile(Base):
    HANG = {"w1": {"agent_status": "working", "screen_text": "same"}}

    def setUp(self) -> None:
        super().setUp()
        self.set_router("hc", "t-test-router")
        # These tests are about notices, so the commands they run come from whoever is recorded.
        caller = mock.patch("sa.ade.detect_router", side_effect=lambda: self.repo.load_members()["router"])
        caller.start()
        self.addCleanup(caller.stop)
        self.add_worker("w1")

    def set_router(self, ade: str, ref: str | None) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade=ade, ref=ref)
            self.repo.save_members(m)

    def notified(self) -> int:
        return int(self.repo.load_members()["router"].get("last_notified_seq", 0))

    def refused_alert(self) -> int:
        self.tick("2026-01-01T00:00:00Z", self.HANG)
        with mock.patch("sa.board.notify", return_value=BLOCKED), mock.patch("sa.watch.notify", return_value=BLOCKED):
            self.tick("2026-01-01T00:11:00Z", self.HANG)
        seq = self.repo.read_board()[-1]["seq"]
        self.assertLess(self.notified(), seq)
        return seq

    def test_refused_alert_is_pushed_by_a_fresh_tick(self) -> None:
        seq = self.refused_alert()
        head = len(self.repo.read_board())
        # A new watch_tick call carries no memory: a restarted watcher recovers from the board alone.
        with mock.patch("sa.watch.notify", return_value={"sent": True}) as m:
            self.tick("2026-01-01T00:12:00Z", self.HANG)  # inside the cooldown: no new alert
        self.assertEqual(m.call_count, 1)
        self.assertIn(f"#{seq} watch → router (alert)", m.call_args.args[2])
        self.assertEqual(len(self.repo.read_board()), head)
        self.assertEqual(self.notified(), seq)
        with mock.patch("sa.watch.notify", return_value={"sent": True}) as m:
            self.tick("2026-01-01T00:13:00Z", self.HANG)
        m.assert_not_called()

    def test_read_alert_is_not_pushed(self) -> None:
        self.refused_alert()
        self.run_cli("read", "--as", "router")
        with mock.patch("sa.watch.notify") as m:
            self.tick("2026-01-01T00:12:00Z", self.HANG)
        m.assert_not_called()

    def test_read_during_tick_cancels_push(self) -> None:
        idle = {"w1": {"agent_status": "idle", "screen_text": "same"}}
        self.tick("2026-01-01T00:00:00Z", idle)
        with mock.patch("sa.board.notify", return_value=BLOCKED):
            post_message(self.repo, "w1", ["router"], "ask", "?")
        refs = []

        def fake(ade, ref, text, dry_run=False, **_):
            refs.append(ref)
            if ref == "w1":  # the nudge runs outside the lock; the Coordinator reads meanwhile
                self.run_cli("read", "--as", "router")
            return {"sent": True}

        with mock.patch("sa.watch.notify", side_effect=fake):
            r = self.tick("2026-01-01T00:04:00Z", idle)
        self.assertEqual(r["events"][0]["event"], "AUTO_NUDGED")
        self.assertEqual(refs, ["w1"])

    def test_still_blocked_one_attempt_per_tick_without_new_posts(self) -> None:
        seq = self.refused_alert()
        head = len(self.repo.read_board())
        count = self.repo.load_members()["workers"]["w1"]["alert_count"]
        for t in ("2026-01-01T00:12:00Z", "2026-01-01T00:13:00Z", "2026-01-01T00:14:00Z"):
            with mock.patch("sa.watch.notify", return_value=BLOCKED) as m, mock.patch("sa.board.notify", return_value=BLOCKED):
                self.tick(t, self.HANG)
            self.assertEqual(m.call_count, 1)
        self.assertEqual(len(self.repo.read_board()), head)
        self.assertEqual(self.repo.load_members()["workers"]["w1"]["alert_count"], count)
        self.assertLess(self.notified(), seq)

    def test_watcher_stays_awake_until_last_done_is_delivered(self) -> None:
        self.add_worker("w1", marker="IMPL DONE")
        Path(self.repo.load_members()["workers"]["w1"]["report_path"]).write_text("IMPL DONE\n")
        with mock.patch("sa.board.notify", return_value=BLOCKED):
            self.tick("2026-01-01T00:00:00Z", {})
        done = self.repo.read_board()[-1]
        self.assertEqual((done["kind"], self.repo.load_members()["workers"]["w1"]["status"]), ("done", "ready"))
        self.close_w1()  # a ready worker alone keeps the watcher awake; isolate the undelivered done
        for i in range(7):  # dormant_idle_ticks is 5
            with mock.patch("sa.watch.notify", return_value=BLOCKED):
                r = self.tick(f"2026-01-01T00:{i + 1:02d}:00Z", {})
            self.assertFalse(r["should_sleep"])
        self.assertGreaterEqual(r["idle_ticks"], 5)
        with mock.patch("sa.watch.notify", return_value={"sent": True}) as m:
            r = self.tick("2026-01-01T00:09:00Z", {})
        self.assertIn(f"#{done['seq']} w1 → router (done)", m.call_args.args[2])
        self.assertTrue(r["should_sleep"])

    def test_push_resumes_when_router_gains_a_channel(self) -> None:
        self.set_router("none", None)
        self.tick("2026-01-01T00:00:00Z", self.HANG)
        self.tick("2026-01-01T00:11:00Z", self.HANG)  # no push channel: notify refuses, cursor stays
        seq = self.repo.read_board()[-1]["seq"]
        self.assertLess(self.notified(), seq)
        self.set_router("hc", "t-test-router")  # as `init` reconnecting the Coordinator would
        with mock.patch("sa.watch.notify", wraps=notify) as m:
            self.tick("2026-01-01T00:12:00Z", self.HANG)
        self.assertIn(f"#{seq} watch → router (alert)", m.call_args.args[2])
        self.assertEqual(self.notified(), seq)

    def test_watcher_sleeps_with_unread_when_router_has_no_channel(self) -> None:
        self.set_router("none", None)
        self.add_worker("w1", marker="IMPL DONE")
        Path(self.repo.load_members()["workers"]["w1"]["report_path"]).write_text("IMPL DONE\n")
        self.tick("2026-01-01T00:00:00Z", {})
        self.close_w1()
        rs = [self.tick(f"2026-01-01T00:{i:02d}:00Z", {}) for i in range(1, 7)]
        self.assertLess(self.notified(), self.repo.read_board()[-1]["seq"])  # the done is still unnotified
        self.assertTrue(rs[-1]["should_sleep"])

    def close_w1(self) -> None:
        self.assertEqual(self.run_cli("close-worker", "--worker", "w1", "--skip-backend"), 0)

    def post_during_reminder(self, close: bool) -> dict:
        with mock.patch("sa.board.notify", return_value=BLOCKED):
            post_message(self.repo, "w1", ["router"], "done", "d")  # w1 is ready; the refused done awaits a reminder
        with self.repo.lock():
            st = self.repo.load_state()
            st["idle_ticks"] = 5  # dormant_idle_ticks
            self.repo.save_state(st)

        def deliver(ade, ref, text, dry_run=False, **_):
            with mock.patch("sa.board.notify", return_value=BLOCKED):
                post_message(self.repo, "w1", ["router"], "note", "late")
            if close:  # the Coordinator closes w1 without reading: only the late post is left to keep the watcher up
                self.close_w1()
            return {"sent": True}

        with mock.patch("sa.watch.notify", side_effect=deliver) as m:
            r = self.tick("2026-01-01T00:00:00Z", {})
        m.assert_called_once()
        return r

    def test_post_during_reminder_keeps_ready_worker_watch_awake(self) -> None:
        self.assertFalse(self.post_during_reminder(close=False)["should_sleep"])

    def test_post_during_reminder_keeps_watch_awake_after_close(self) -> None:
        r = self.post_during_reminder(close=True)
        self.assertGreaterEqual(r["idle_ticks"], 5)
        self.assertFalse(r["should_sleep"])

    def test_ready_worker_keeps_watch_awake_until_closed(self) -> None:
        with mock.patch("sa.board.notify", return_value={"sent": True}):
            post_message(self.repo, "w1", ["router"], "done", "d")  # delivered: nothing to reconcile
        rs = [self.tick(f"2026-01-01T00:{i:02d}:00Z", {}) for i in range(7)]
        self.assertEqual({(r["should_sleep"], r["idle_ticks"]) for r in rs}, {(False, 0)})
        self.close_w1()
        rs = [self.tick(f"2026-01-01T00:{i:02d}:00Z", {}) for i in range(10, 15)]
        self.assertEqual([r["should_sleep"] for r in rs], [False] * 4 + [True])

    def test_router_unread_and_reconcile_push_once(self) -> None:
        self.add_worker("w2", ade="native")
        with mock.patch("sa.board.notify", return_value=BLOCKED):
            post_message(self.repo, "w2", ["router"], "ask", "?")
        with mock.patch("sa.board.notify", return_value={"sent": True}) as posted, mock.patch("sa.watch.notify") as reminded:
            events = [e["event"] for e in self.tick("2099-01-01T00:00:00Z", self.HANG)["events"]]  # first probe: w1 healthy
        self.assertIn("ROUTER_UNREAD", events)
        self.assertEqual(posted.call_count, 1)
        reminded.assert_not_called()

    def fake_hc(self, state: str, sent: dict) -> tuple[list, contextlib.ExitStack]:
        calls: list = []

        def run(argv, cwd=None, timeout=15.0):
            calls.append(argv[1:])
            return ok(json.dumps({"state": "live", "status": {"app": "claude-code", "state": state}} if argv[1] == "get" else sent))
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(HcAdaptor, "send", REAL_HC_SEND))
        stack.enter_context(mock.patch.object(HcAdaptor, "bin", return_value="hc"))
        stack.enter_context(mock.patch("sa.adaptors.hc_adaptor.run_cmd", side_effect=run))
        return calls, stack

    def pushes(self) -> list[dict]:
        return [json.loads(ln) for ln in self.repo.pushes.read_text(encoding="utf-8").splitlines()]

    def test_hc_exit_zero_without_a_turn_is_not_delivered(self) -> None:
        # hc's answer to a paste into Claude Code's ctrl+o transcript view (logs/repro.log case 6): exit 0, text dropped.
        calls, stack = self.fake_hc("done", {"started": False, "status": "done", "turn": 6})
        with stack:
            seq = post_message(self.repo, "w1", ["router"], "ask", "?")["post"]["seq"]
        self.assertEqual(calls[-1][:3], ["send", "--json", "t-test-router"])
        self.assertLess(self.notified(), seq)
        self.assertEqual({k: self.pushes()[-1][k] for k in ("to", "seq", "sent", "started", "status")},
                         {"to": "router", "seq": seq, "sent": False, "started": False, "status": "done"})
        _, stack = self.fake_hc("done", {"started": True, "status": "done", "turn": 6})
        with stack:
            seq = post_message(self.repo, "w1", ["router"], "ask", "?")["post"]["seq"]
        self.assertEqual(self.notified(), seq)
        self.assertTrue(self.pushes()[-1]["sent"])

    def test_busy_router_is_left_for_watch(self) -> None:
        calls, stack = self.fake_hc("working", {"started": True, "status": "working", "turn": 1})
        with stack:
            seq = post_message(self.repo, "w1", ["router"], "ask", "?")["post"]["seq"]
            self.assertEqual([c[0] for c in calls], ["get"])  # nothing typed into the running turn
            self.assertLess(self.notified(), seq)
            post_message(self.repo, "router", ["w1"], "answer", "a")  # a worker's push is not deferred: nothing re-pushes it
        self.assertEqual(calls[-1][:3], ["send", "--json", "w1"])
        self.assertEqual([(p["to"], p["sent"]) for p in self.pushes()], [("router", False), ("w1", True)])

    def test_deferred_router_push_is_forced_once_overdue(self) -> None:
        # A Coordinator idle at its prompt with a Monitor running reports `working` (seen on the live Coordinator, t4n).
        with mock.patch("sa.board.notify", return_value={"sent": False, "reason": "target working; left for watch"}):
            t0 = parse_iso(post_message(self.repo, "w1", ["router"], "ask", "?")["post"]["time"])
            at = lambda sec: iso_str(t0 + timedelta(seconds=sec))  # noqa: E731
            healthy = {"w1": {"agent_status": "working", "screen_text": "same"}}
            with mock.patch("sa.watch.notify", return_value={"sent": False}) as m:
                self.tick(at(60), healthy)
            self.assertTrue(m.call_args.kwargs["defer_busy"])  # a fresh post may still be inside a running turn
            # ROUTER_UNREAD posts an alert this tick; its push is deferred too, so the reminder still goes, undeferred.
            with mock.patch("sa.watch.notify", return_value={"sent": True}) as m:
                self.assertIn("ROUTER_UNREAD", [e["event"] for e in self.tick(at(200), healthy)["events"]])
        self.assertFalse(m.call_args.kwargs["defer_busy"])
        self.assertEqual(m.call_args.kwargs["dismiss_question_after"], 180)
        self.assertEqual(self.notified(), self.repo.read_board()[-1]["seq"])

    def hc_dialog(self, kind: str, held_sec: int) -> tuple[list, dict]:
        """hc as seen while the Coordinator sits in a dialog; Esc moves it to working (the declined turn goes on)."""
        calls: list = []
        state = {"state": "blocked", "kind": kind}

        def run(argv, cwd=None, timeout=15.0):
            calls.append(argv[1])
            if argv[1] == "keys":
                state.clear()
                state["state"] = "working"
            if argv[1] == "get":
                return ok(json.dumps({"state": "live", "status": dict(state), "status_ms": (time.time() - held_sec) * 1000}))
            if argv[1] == "send" and state["state"] == "blocked":
                return {"ok": False, "returncode": 9, "stderr": "",
                        "stdout": json.dumps({"error": {"kind": "blocked", "message": "t is blocked (question)"}})}
            return ok(json.dumps({"started": True, "status": state["state"], "turn": 3}))
        with mock.patch.object(HcAdaptor, "bin", return_value="hc"), \
                mock.patch("sa.adaptors.hc_adaptor.run_cmd", side_effect=run), \
                mock.patch("sa.adaptors.hc_adaptor.time.sleep"):
            res = REAL_HC_SEND(HcAdaptor(), "t-test-router", "notice", defer_busy=True, dismiss_question_after=180)
        return calls, res

    def test_long_open_question_is_declined_before_the_push(self) -> None:
        calls, res = self.hc_dialog("question", 600)
        self.assertEqual(calls, ["get", "keys", "get", "send"])
        self.assertEqual((res["sent"], res.get("dismissed")), (True, "question"))
        calls, res = self.hc_dialog("question", 30)  # just opened: the Owner may be answering it
        self.assertNotIn("keys", calls)
        self.assertFalse(res["sent"])
        calls, res = self.hc_dialog("permission", 600)  # never answer a permission dialog
        self.assertNotIn("keys", calls)
        self.assertFalse(res["sent"])

    def test_router_notice_counts_what_read_lists(self) -> None:
        self.add_worker("w2")
        first = post_message(self.repo, "w1", ["router"], "ask", "a")["post"]
        self.assertNotIn("未讀", notice_text(self.repo, first, "router"))
        post_message(self.repo, "router", ["w1"], "ruling", "r")  # the Coordinator's own post is not unread to it
        self.assertNotIn("未讀", notice_text(self.repo, first, "router"))
        note = post_message(self.repo, "w2", ["w1"], "note", "n")["post"]  # addressed to a worker, still listed by `read --as router`
        self.assertIn("另有 1 則未讀", notice_text(self.repo, first, "router"))
        self.assertNotIn("未讀", notice_text(self.repo, note, "w1"))
        self.run_cli("read", "--as", "router")
        self.assertNotIn("未讀", notice_text(self.repo, first, "router"))


class Stage(Base):
    def test_reset_cap_halts_dispatch(self) -> None:
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm"), 0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "a"), 0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "b"), 0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "c"), 2)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run"), 1)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--owner-ack", "ok"), 0)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run"), 0)


class Rounds(Base):
    def gate(self, report: Path, *extra: str) -> dict:
        out = Path(self.tmp.name) / "gate.json"
        self.run_cli("verify-gate", "--stage", "s1", "--report", str(report), "--marker", "IMPL DONE",
                     "--output", str(out), *extra)
        return json.loads(out.read_text(encoding="utf-8"))

    def log(self, name: str, code: int) -> None:
        (self.repo.stage_dir("s1") / "logs" / name).write_text(f"...\nexit={code}\n")

    def ruling(self, n: int) -> str:
        path = self.repo.stage_dir("s1") / f"ruling_r{n}.md"
        path.write_text("FAIL")
        return str(path)

    def test_quoted_placeholder_is_not_a_hit(self) -> None:
        report = self.repo.stage_dir("s1") / "r.md"
        self.log("test.log", 0)
        report.write_text("每份 log 結尾都是 `exit=<結束碼>`。\nIMPL DONE\n")
        self.assertTrue(self.gate(report)["pass"])
        report.write_text("commit: `<SHA>`\nIMPL DONE\n")  # a span that is only a placeholder is unfilled
        self.assertEqual(self.gate(report)["checks"][1]["hits"], ["<SHA>"])
        report.write_text("commit: <SHA>\nIMPL DONE\n")
        self.assertFalse(self.gate(report)["pass"])

    def test_gate_checks_only_current_round_logs(self) -> None:
        report = self.repo.stage_dir("s1") / "r.md"
        report.write_text("IMPL DONE\n")
        self.log("install.log", 1)
        self.assertFalse(self.gate(report)["pass"])
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(1)), 0)
        res = self.gate(report)
        self.assertFalse(res["pass"])  # round 2 has no r2_ logs yet
        self.assertEqual(res["checks"][2]["expected"], "r2_*.log")
        self.log("r2_install.log", 0)
        res = self.gate(report)
        self.assertTrue(res["pass"])
        self.assertEqual(res["checks"][2]["other_rounds"], ["install.log"])
        self.assertFalse(self.gate(report, "--round", "1")["pass"])

    def test_round_cap_blocks_third_round_until_reset(self) -> None:
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "fix", "--kind", "write", "--confirm"), 0)
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", "/nonexistent.md"), 1)
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(1)), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["round"], 2)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g"), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["round"], 2)  # recreating keeps the round
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(2)), 2)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["status"], "round_limit")
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 1)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--force"), 1)  # no bypass
        self.log("test.log", 1)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap"), 0)
        st = self.repo.load_state()["stages"]["s1"]
        self.assertEqual((st["round"], st["status"]), (1, "briefing"))
        # The failed attempt's logs move aside so the redo's round 1 starts clean.
        self.assertEqual(list((self.repo.stage_dir("s1") / "logs").iterdir()), [])
        self.assertTrue((self.repo.stage_dir("s1") / "logs-attempt1" / "test.log").is_file())
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 0)

    def test_next_round_owner_ack_grants_single_round_exception(self) -> None:
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "fix", "--kind", "write", "--confirm"), 0)
        # --owner-ack is rejected before hitting max_review_rounds and when blank.
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(1), "--owner-ack", "too early"), 1)
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(1), "--owner-ack", "   "), 1)

        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(1)), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["round"], 2)

        # At round 2 without --owner-ack -> exit 2 ROUND_LIMIT and dispatch blocked.
        out = Path(self.tmp.name) / "nr.json"
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(2), "--output", str(out)), 2)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((res["ok"], res["error_code"], res["round"], res["cap"]), (False, "ROUND_LIMIT", 2, 2))
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["status"], "round_limit")
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 1)

        # At round 2 with --owner-ack -> exit 0, round 3, attempt unchanged, round_history recorded, dispatch allowed.
        out.unlink()
        self.assertEqual(
            self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(2),
                         "--owner-ack", "Owner allows r3", "--output", str(out)),
            0,
        )
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((res["ok"], res["round"], res["attempt"], res["owner_ack"]), (True, 3, 1, "Owner allows r3"))
        self.assertEqual(res["rule_exception"], {
            "stage": "s1", "attempt": 1, "from_round": 2, "target_round": 3, "owner_ack": "Owner allows r3",
        })
        st = self.repo.load_state()["stages"]["s1"]
        self.assertEqual((st["round"], st["attempt"], st["status"]), (3, 1, "round:3"))
        entry = st["round_history"][-1]
        self.assertEqual(
            (entry["event"], entry["stage"], entry["attempt"], entry["from_round"], entry["round"],
             entry["target_round"], entry["owner_ack"]),
            ("owner_ack_next_round", "s1", 1, 2, 3, 3, "Owner allows r3"),
        )
        self.assertEqual(self.repo.read_board()[-1]["owner_ack"], "Owner allows r3")
        # Status cleared from round_limit: dispatch is allowed, board shows idle (not round_limit), stage-close requires gate.
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 0)
        bout = Path(self.tmp.name) / "board.json"
        self.assertEqual(self.run_cli("board", "--output", str(bout)), 0)
        row = json.loads(bout.read_text(encoding="utf-8"))["stages"][0]
        self.assertEqual((row["status"], row["round"]), ("idle", 3))
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 1)

        # At round 3 without --owner-ack -> exit 2 ROUND_LIMIT (single-round exception does not permanently unlock).
        out.unlink()
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(3), "--output", str(out)), 2)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROUND_LIMIT")
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["status"], "round_limit")
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 1)

        # Reusing the previous --owner-ack in the same attempt also fails with exit 2 ROUND_LIMIT.
        out.unlink()
        self.assertEqual(
            self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(3),
                         "--owner-ack", "Owner allows r3", "--output", str(out)),
            2,
        )
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROUND_LIMIT")

        # A fresh --owner-ack opens round 4 without incrementing attempt.
        out.unlink()
        self.assertEqual(
            self.run_cli("next-round", "--stage", "s1", "--ruling", self.ruling(3),
                         "--owner-ack", "Owner allows r4", "--output", str(out)),
            0,
        )
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((res["ok"], res["round"], res["attempt"]), (True, 4, 1))
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "fix", "--dry-run"), 0)


class Redispatch(Base):
    def dispatch(self, *extra: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "d.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                            "--output", str(out), *extra)
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def test_same_role_gets_a_fresh_report(self) -> None:
        # Real (non-dry-run) dispatch on native: prompt, members and board are written as for any ADE.
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "native", "--confirm")
        sdir = self.repo.stage_dir("s1")
        code, d1 = self.dispatch()
        self.assertEqual(code, 0)
        r1 = Path(d1["worker"]["report_path"])
        self.assertEqual(r1, sdir / "report-impl.md")
        r1.write_text("old\nIMPL DONE\n")
        post_message(self.repo, "impl-s1", ["router"], "done", "ok", push=False)
        self.run_cli("close-worker", "--worker", "impl-s1")
        code, d2 = self.dispatch()
        self.assertEqual(code, 0)
        r2 = Path(d2["worker"]["report_path"])
        self.assertEqual(r2, sdir / "report-impl-r2.md")
        self.assertIn(str(r2), Path(d2["worker"]["prompt_path"]).read_text(encoding="utf-8"))
        self.assertEqual(r1.read_text(encoding="utf-8"), "old\nIMPL DONE\n")  # the old report is kept
        # The old report's marker no longer makes watch take the new worker as done.
        events = [e["event"] for e in self.tick("2026-01-01T00:00:00Z", {})["events"]]
        self.assertNotIn("MARKER_WITHOUT_POST", events)
        self.assertEqual(self.repo.load_members()["workers"]["impl-s1"]["status"], "active")
        # A parallel worker of the same role (--name) must not share a report that is not written yet.
        code, d3 = self.dispatch("--name", "impl-s1-b")
        self.assertEqual(Path(d3["worker"]["report_path"]), sdir / "report-impl-r3.md")
        code, _ = self.dispatch("--name", "impl-s1-c", "--report", str(r1))
        self.assertEqual(code, 1)  # an explicit report that already exists is refused


class Roles(Base):
    def roles(self, stage: str = "s1") -> dict:
        return self.repo.load_state()["stages"][stage].get("roles") or {}

    def test_roles_live_on_their_stage(self) -> None:
        self.assertNotIn("roles", self.repo.load_config())
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "migration", "--dry-run"), 1)
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "migration"), 1)  # a new role needs --kind
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "Bad Name", "--kind", "write", "--confirm"), 1)
        self.assertEqual(self.run_cli("set-role", "--stage", "nope", "--role", "impl", "--kind", "write", "--confirm"), 1)
        args = ["set-role", "--stage", "s1", "--role", "perf-review", "--kind", "review", "--cli", "agy", "--model", "gemini-3.8-pro",
                "--purpose", "效能審查"]
        self.assertEqual(self.run_cli(*args), 3)  # only a proposal until the Owner confirms
        self.assertNotIn("perf-review", self.roles())
        self.assertEqual(self.run_cli(*args, "--confirm"), 0)
        role = self.roles()["perf-review"]
        self.assertEqual((role["kind"], role["ade"], role["cli"], role["model"], role["effort"], role["purpose"]),
                         ("review", "hc", "agy", "gemini-3.8-pro", "high", "效能審查"))
        self.assertEqual(self.run_cli("set-role", "--stage", "s1", "--role", "perf-review", "--effort", "low"), 0)  # update keeps kind
        self.assertEqual(self.roles()["perf-review"]["cli"], "agy")
        self.assertNotIn("roles", self.repo.load_config())
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "perf-review", "--dry-run"), 0)
        # Another stage does not borrow s1's role: it has to be confirmed again there.
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        out = Path(self.tmp.name) / "d.json"
        self.assertEqual(self.run_cli("dispatch", "--stage", "s2", "--role", "perf-review", "--dry-run", "--output", str(out)), 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROLE_UNDEFINED")
        self.assertEqual(self.run_cli("set-role", "--stage", "s2", "--role", "perf-review", "--effort", "low"), 1)  # new here: needs --kind

    def test_kind_defaults_follow_config(self) -> None:
        cfg = self.repo.load_config()
        cfg["kinds"]["write"]["model"] = "sonnet"
        self.repo.config.write_text(json.dumps(cfg))
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm")
        self.assertEqual(self.roles()["impl"]["model"], "sonnet")

    def test_init_moves_legacy_roles_and_scans_stage_roles(self) -> None:
        legacy = self.repo.archive / "_legacy-roles.json"
        cfg = self.repo.load_config()
        cfg["roles"] = {"impl": {"kind": "write", "model": "a"}, "rev": {"kind": "review"}}
        self.repo.config.write_text(json.dumps(cfg))
        out = Path(self.tmp.name) / "init.json"
        self.assertEqual(self.run_cli("init", "--output", str(out)), 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["legacy_roles_moved"], ["impl", "rev"])
        self.assertNotIn("roles", self.repo.load_config())
        self.assertEqual(json.loads(legacy.read_text(encoding="utf-8"))["impl"]["model"], "a")
        # A rerun merges new legacy roles but never overwrites one already archived.
        cfg = self.repo.load_config()
        cfg["roles"] = {"impl": {"kind": "write", "model": "b"}, "new": {"kind": "write"}}
        self.repo.config.write_text(json.dumps(cfg))
        self.assertEqual(self.run_cli("init"), 0)
        self.assertEqual(sorted(json.loads(legacy.read_text(encoding="utf-8"))), ["impl", "new", "rev"])
        self.assertEqual(json.loads(legacy.read_text(encoding="utf-8"))["impl"]["model"], "a")
        # The archive is written before the config drops its roles: a failed archive write leaves the config whole.
        cfg = self.repo.load_config()
        cfg["roles"] = {"late": {"kind": "write"}}
        self.repo.config.write_text(json.dumps(cfg))
        from sa import commands
        real = commands.atomic_write_json

        def failing(path: Path, payload: object) -> None:
            if path.name == "_legacy-roles.json":
                raise OSError("disk full")
            real(path, payload)

        with mock.patch("sa.commands.atomic_write_json", side_effect=failing):
            self.assertEqual(self.run_cli("init"), 1)
        self.assertIn("late", self.repo.load_config()["roles"])
        # Unpinned roles are found on the stages now.
        self.run_cli("set-role", "--stage", "s1", "--role", "loose", "--kind", "write", "--clear-model", "--confirm")
        self.assertEqual(self.run_cli("init", "--output", str(out)), 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["unpinned_roles"], ["s1/loose"])


class StopHook(Base):
    def decide(self, wid: str = "w1") -> str | None:
        with self.repo.lock():
            return stop_decision(self.repo, wid)

    def test_blocks_until_worker_posts(self) -> None:
        self.add_worker("w1")
        post_message(self.repo, "router", ["w1"], "brief", "do it", push=False)
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w1"]["last_read_seq"] = 1  # dispatch starts the cursor past the brief
            self.repo.save_members(m)
        self.assertIn("--kind done", self.decide())
        self.assertIsNone(self.decide())  # same board state is blocked only once
        post_message(self.repo, "w1", ["router"], "ask", "A or B?", push=False)
        self.assertIsNone(self.decide())  # waiting on the Coordinator is a legal stop
        post_message(self.repo, "router", ["w1"], "answer", "A", push=False)
        self.assertIn("read", self.decide())  # unread answer comes first
        self.run_cli("read", "--as", "w1")
        self.assertIn("--kind done", self.decide())  # read but still owes a post
        post_message(self.repo, "w1", ["router"], "done", "ok", push=False)
        self.assertIsNone(self.decide())

    def test_claude_hc_worker_gets_settings(self) -> None:
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm")
        out = Path(self.tmp.name) / "d.json"
        self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run", "--output", str(out))
        self.assertIn("--settings", json.loads(out.read_text(encoding="utf-8"))["command"])


class Screen(unittest.TestCase):
    def test_add_dir_trust_prompt_is_interactive(self) -> None:
        from sa.screen import detect_interactive_block
        lines = [" Adding a new directory:", " /tmp/x", " This session hasn't worked here before. Is this a directory you created or one you trust?",
                 " ❯ No, exit", "   Yes, add it"]
        self.assertEqual(detect_interactive_block(lines)["pattern"], "trust_or_auth")


class Adaptors(unittest.TestCase):
    def req(self, **kw: object) -> LaunchRequest:
        base = dict(wid="w", role="impl", stage="s1", workdir=Path("/p"), prompt_file=Path("/s/w.prompt.md"),
                    instructions="do it", cli="claude", model="opus", effort="high")
        return LaunchRequest(**{**base, **kw})  # type: ignore[arg-type]

    def test_every_adaptor_launches(self) -> None:
        for name, adaptor in ADAPTORS.items():
            plan = adaptor.launch(self.req())
            self.assertTrue(plan.command or plan.native_spawn, name)

    def test_hc_label_only_with_space(self) -> None:
        self.assertNotIn("--label", get_adaptor("hc").launch(self.req()).command)
        cmd = get_adaptor("hc").launch(self.req(herdr_space="sp1")).command
        self.assertIn("herdr.space=sp1", cmd)
        self.assertIn("--outlive-parent", cmd)

    def test_orca_rules(self) -> None:
        orca = get_adaptor("orca")
        self.assertEqual(orca.validate(None, "high"), "ORCA_EFFORT_NEEDS_MODEL")
        cmd = orca.launch(self.req(cli="agy", branch="feat/x")).command
        self.assertIn("antigravity", cmd)
        # new-child nests under the Coordinator's workspace (another repo); the project must own the new worktree.
        self.assertNotIn("new-child", cmd)
        i = cmd.index("--worktree")
        self.assertEqual(cmd[i + 1:i + 6], ["new-top-level", "--repo", f"path:{Path('/p')}", "--name", "feat/x"])
        self.assertNotIn("--effort", orca.launch(self.req(effort="none")).command)
        self.assertNotIn("--effort", get_adaptor("hc").launch(self.req(effort="none")).command)

    def test_native_has_no_push_or_probe(self) -> None:
        native = get_adaptor("native")
        self.assertFalse(native.can_push or native.can_probe or native.needs_pinned_model)
        self.assertFalse(notify("native", "x", "hi")["sent"])
        with self.assertRaises(ValueError):
            get_adaptor("tmux")



# Captured from Orca 1.4.269 (`orchestration ... --json`) during the first live run.
ORCA_START = ('{"ok":true,"result":{"dispatchId":"ctx_3f7057003a90","taskId":"task_3fb42f59b399","runId":"run_822c558dc3f9",'
              '"state":"ready","agent":"claude","mode":"structured","terminal":"structworker_1cdd",'
              '"workspace":"5b0caeff-03e3::/home/u/orca/workspaces/demo/sa-wt-probe","keptOpen":true}}')
ORCA_REOPENED = ('{"ok":true,"result":{"delivery":"reopened","followUpOf":"ctx_3f7057003a90","dispatchId":"ctx_1ddae5c2bb1d",'
                 '"state":"ready","agent":"claude","terminal":"structworker_1cdd"}}')
ORCA_SENT = '{"ok":true,"result":{"messageId":"msg_a785f8025f94"}}'
# Captured from Orca 1.4.295: `orchestration send` run by a supervised worker to its Coordinator's terminal handle.
ORCA_TASK_NOTE = ('{"ok":true,"result":{"recordedOnTask":"task_b8e133c3b525","dispatchId":"ctx_04431bfe4af6",'
                  '"next":"Recorded as passive progress note on task task_b8e133c3b525; NOT delivered as mail"}}')


def ok(stdout: str = "") -> dict:
    return {"ok": True, "returncode": 0, "stdout": stdout, "stderr": ""}


def show(**fields: str) -> str:
    return json.dumps({"ok": True, "result": {"dispatchId": "ctx_1", **fields}})


class Orca(Base):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"ORCA_CLI_COMMAND": "orca-test"})  # started first so cleanup restores the real env
        env.start()
        self.addCleanup(env.stop)
        super().setUp()
        self.orca = get_adaptor("orca")

    def test_start_receipt(self) -> None:
        self.assertEqual(self.orca.parse_ref(ORCA_START, "w"), "ctx_3f7057003a90")
        self.assertEqual(self.orca.parse_workdir(ORCA_START), Path("/home/u/orca/workspaces/demo/sa-wt-probe"))
        self.assertIsNone(self.orca.parse_ref("not json", "w"))

    def test_send_addresses_router_handle_as_is(self) -> None:
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=ok(ORCA_SENT)) as run:
            for ref, to in (("structworker_bee1", "structworker_bee1"), ("term_x", "term_x"), ("ctx_1", "dispatch:ctx_1"),
                            ("orca_session_id:s1", "orca_session_id:s1")):
                res = self.orca.send(ref, "hi")
                argv = run.call_args.args[0]
                self.assertEqual(argv[argv.index("--to") + 1], to)
                # Orca refuses mail to a bot's chat that names no type.
                self.assertEqual(argv[argv.index("--type") + 1], "status")
                self.assertNotIn("new_ref", res)

    def test_two_chats_on_two_projects_each_get_their_own_posts(self) -> None:
        proj2 = Path(self.tmp.name) / "proj2"
        proj2.mkdir()
        repos = {"chat-1": self.repo, "chat-2": Repo(proj2)}
        for sid, repo in repos.items():
            with mock.patch.dict(os.environ, {"ORCA_AGENT_SESSION_ID": sid}):
                self.assertEqual(main(["init", "--project", str(repo.project), "--use-defaults", "--takeover"]), 0)
            with repo.lock():
                m = repo.load_members()
                m["workers"]["w1"] = {"id": "w1", "status": "active", "ade": "hc", "report_path": str(repo.dir / "none.md")}
                repo.save_members(m)
        for sid, repo in repos.items():
            to = f"orca_session_id:{sid}"
            with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=ok(ORCA_TASK_NOTE)):
                self.assertFalse(post_message(repo, "w1", ["router"], "ask", "q")["notified"]["router"]["sent"])
            with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=ok(ORCA_SENT)) as run:
                self.assertTrue(watch_fast_tick(repo, Namespace(now=None, mock_probe=None))["pushed"])
                post_message(repo, "w1", ["router"], "ask", "q2")
            sent = [c.args[0] for c in run.call_args_list]
            self.assertEqual([a[a.index("--to") + 1] for a in sent], [to, to])

    def test_terminal_handle_wins_over_chat_session(self) -> None:
        with mock.patch.dict(os.environ, {"ORCA_AGENT_SESSION_ID": "s1", "ORCA_TERMINAL_HANDLE": "structworker_1"}):
            self.assertEqual(self.orca.detect_router(), {"ade": "orca", "ref": "structworker_1"})

    def test_chat_router_is_live_while_orca_lists_it(self) -> None:
        listed = ok(json.dumps({"ok": True, "result": {"agents": [{"orcaSessionId": "s1", "state": "done"}]}}))
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=listed):
            self.assertTrue(is_router_live("orca", "orca_session_id:s1"))
            self.assertFalse(is_router_live("orca", "orca_session_id:s2"))

    def test_worker_send_filed_as_task_note_is_left_for_watch(self) -> None:
        self.add_worker("w1", ade="orca")
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade="orca", ref="term_router")
            self.repo.save_members(m)
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=ok(ORCA_TASK_NOTE)):
            res = self.orca.send("term_router", "hi")
            self.assertFalse(res["sent"])
            self.assertNotIn("new_ref", res)  # the dispatch id in the reply is the sender's own
            seq = post_message(self.repo, "w1", ["router"], "ask", "q")["post"]["seq"]
        self.assertLess(self.repo.load_members()["router"]["last_notified_seq"], seq)

    def test_reopened_worker_is_followed(self) -> None:
        self.add_worker("w1", ade="orca")
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=ok(ORCA_REOPENED)):
            self.assertEqual(self.orca.send("ctx_3f7057003a90", "hi")["new_ref"], "ctx_1ddae5c2bb1d")
            post_message(self.repo, "router", ["w1"], "note", "wake")
        self.assertEqual(self.repo.load_members()["workers"]["w1"]["backend_ref"], "ctx_1ddae5c2bb1d")

    def test_watch_nudge_follows_reopened_worker(self) -> None:
        self.add_worker("w1", ade="orca")
        probe = {"w1": {"agent_status": "done", "screen_text": "same"}}
        with mock.patch("sa.watch.notify", return_value={"sent": True, "new_ref": "ctx_new"}):
            self.tick("2026-01-01T00:00:00Z", probe)
            self.assertEqual(self.tick("2026-01-01T00:04:00Z", probe)["events"][0]["event"], "AUTO_NUDGED")
        self.assertEqual(self.repo.load_members()["workers"]["w1"]["backend_ref"], "ctx_new")

    def probe(self, show_out: str) -> dict:
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", side_effect=[ok(show_out), ok("[assistant] hi")]):
            return self.orca.probe({"backend_ref": "ctx_1"})

    def test_probe_states(self) -> None:
        working = self.probe(show(stage="input_accepted", liveness="live", activity="working", waitingOnHuman="unknown"))
        self.assertEqual((working["backend_state"], working["agent_status"]), ("live", "working"))
        self.assertIsNone(working["interactive_match"])
        idle = self.probe(show(stage="input_accepted", liveness="live", activity="idle"))
        self.assertEqual(idle["agent_status"], "idle")
        # After worker_done Orca still reports the last activity; the settled stage is what says the turn ended.
        settled = self.probe(show(state="succeeded", stage="settled", liveness="live", activity="working"))
        self.assertEqual((settled["backend_state"], settled["agent_status"]), ("live", "done"))
        released = self.probe(show(state="succeeded", stage="settled", liveness="exited", terminalState="released"))
        self.assertEqual(released["backend_state"], "finished")

    def test_stop_releases_a_settled_worker(self) -> None:
        settled = ok('{"ok":true,"result":{"state":"succeeded","alreadySettled":true,"processAction":"none"}}')
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", side_effect=[settled, ok("{}")]) as run:
            self.assertIn("release", self.orca.stop("ctx_1"))
        self.assertIn("worker-release", run.call_args.args[0])
        stopped = ok('{"ok":true,"result":{"state":"stopped","alreadySettled":false,"processAction":"closed_agent_terminal"}}')
        with mock.patch("sa.adaptors.orca_adaptor.run_cmd", return_value=stopped) as run:
            self.assertNotIn("release", self.orca.stop("ctx_1"))
        self.assertEqual(run.call_count, 1)

    def test_dispatch_records_orca_worktree(self) -> None:
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "orca", "--cli", "claude",
                     "--model", "m", "--effort", "none", "--confirm")
        out = Path(self.tmp.name) / "d.json"
        with mock.patch("sa.commands.run_cmd", return_value=ok(ORCA_START)) as run, \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "test"}):
            code = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--worktree", str(self.proj) + "-wt",
                                "--create-worktree-branch", "feat/x", "--output", str(out))
        self.assertEqual(code, 0)
        # Orca makes the worktree, so the start runs from the project and the path comes from the receipt.
        self.assertEqual(Path(run.call_args.kwargs["cwd"]), self.proj.resolve())
        w = json.loads(out.read_text(encoding="utf-8"))["worker"]
        self.assertEqual((w["backend_ref"], w["workdir"]), ("ctx_3f7057003a90", str(Path("/home/u/orca/workspaces/demo/sa-wt-probe"))))


class RulingsAndObjections(Base):
    def gate(self, report: Path, marker: str = "IMPL DONE", *extra: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "gate.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("verify-gate", "--stage", "s1", "--report", str(report), "--marker", marker,
                            "--output", str(out), *extra)
        return code, json.loads(out.read_text(encoding="utf-8"))

    def check_by_name(self, payload: dict, name: str) -> dict:
        return next(c for c in payload["checks"] if c["name"] == name)

    def make_commit(self) -> str:
        f = self.proj / "a.txt"
        f.write_text("hi\n")
        subprocess.run(["git", "-C", str(self.proj), "add", "a.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(self.proj), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"],
            check=True,
        )
        return subprocess.run(
            ["git", "-C", str(self.proj), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()

    def test_next_round_posts_ruling_and_dispatch_injects_into_review_prompt(self) -> None:
        self.add_worker("active-w")
        self.add_worker("ready-w")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["ready-w"]["status"] = "ready"
            self.repo.save_members(m)
        ruling_path = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling_path.write_text("# Ruling R1\n駁回 P2\n")
        out = Path(self.tmp.name) / "nr.json"
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling_path), "--output", str(out)), 0)
        nr = json.loads(out.read_text(encoding="utf-8"))
        post = self.repo.read_board()[-1]
        self.assertEqual(post["seq"], nr["ruling_post_seq"])
        self.assertEqual((post["kind"], post["stage"], post["round"], post["attempt"]), ("ruling", "s1", 1, 1))
        # Pushes only to active stage workers, not ready workers from the completed round.
        self.assertEqual(post["to"], ["active-w"])
        self.assertEqual(self.repo.load_members()["workers"]["ready-w"]["status"], "ready")

        self.run_cli("set-role", "--stage", "s1", "--role", "rev", "--kind", "review", "--ade", "hc", "--confirm")
        dout = Path(self.tmp.name) / "d.json"
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "rev", "--dry-run", "--output", str(dout)), 0)
        d = json.loads(dout.read_text(encoding="utf-8"))
        self.assertIn(str(ruling_path.resolve()), d["instructions"])
        self.assertIn("只有新證據足以推翻原裁定時", d["instructions"])
        self.assertNotIn("逐條核對", d["instructions"])
        self.assertIn("--kind objection", d["instructions"])

    def test_objection_blocks_gate_until_reply_to_and_escalation_requires_owner_ack(self) -> None:
        self.add_worker("w1")
        self.add_worker("w2")
        report = self.repo.stage_dir("s1") / "report.md"
        report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")

        # Coordinator posts a ruling (#1), w1 asks an unrelated question (#2), w1 objects to #1 (#3).
        r_res = post_message(self.repo, "router", ["w1"], "ruling", "駁回 P2", stage="s1", push=False)
        rseq = r_res["post"]["seq"]
        ask_res = post_message(self.repo, "w1", ["router"], "ask", "路徑?", push=False)
        obj_res = post_message(self.repo, "w1", ["router"], "objection", "P2 成立", reply_to=rseq, push=False)
        oseq = obj_res["post"]["seq"]

        # Answering the unrelated ask must NOT resolve the objection.
        post_message(self.repo, "router", ["w1"], "answer", "用絕對路徑", reply_to=ask_res["post"]["seq"], push=False)
        code, res = self.gate(report)
        self.assertEqual(code, 1)
        self.assertFalse(self.check_by_name(res, "unresolved_objections")["pass"])

        # Coordinator resolves first-level objection with --reply-to oseq.
        ans_out = Path(self.tmp.name) / "ans.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "answer", "--reply-to", str(oseq),
                         "--text", "維持原判：已核對", "--no-push", "--output", str(ans_out)),
            0,
        )
        ans_seq = json.loads(ans_out.read_text(encoding="utf-8"))["post"]["seq"]
        code, res = self.gate(report)
        self.assertEqual(code, 0)

        # Re-objection (replying to Coordinator's answer) escalates: Coordinator cannot self-close without --owner-ack.
        reobj_res = post_message(self.repo, "w1", ["router"], "objection", "再異議：仍會失效", reply_to=ans_seq, push=False)
        reseq = reobj_res["post"]["seq"]
        err_out = Path(self.tmp.name) / "err.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "answer", "--reply-to", str(reseq),
                         "--text", "我還是不同意", "--no-push", "--output", str(err_out)),
            2,
        )
        self.assertEqual(json.loads(err_out.read_text(encoding="utf-8"))["error_code"], "ESCALATION_REQUIRED")
        code, res = self.gate(report)
        self.assertEqual(code, 1)
        self.assertTrue(self.check_by_name(res, "unresolved_objections")["unresolved"][0]["requires_owner_ack"])

        # Owner ruling unlocks the re-objection.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "ruling", "--reply-to", str(reseq),
                         "--owner-ack", "Owner 裁定改用 monotonic clock", "--text", "依 Owner 裁定採納", "--no-push"),
            0,
        )
        code, _ = self.gate(report)
        self.assertEqual(code, 0)

        # Multi-worker objection on a new ruling (#R2): 2 distinct workers objecting requires --owner-ack.
        r2_seq = post_message(self.repo, "router", ["w1", "w2"], "ruling", "跳過驗證", stage="s1", push=False)["post"]["seq"]
        o1 = post_message(self.repo, "w1", ["router"], "objection", "不安全", reply_to=r2_seq, push=False)["post"]["seq"]
        post_message(self.repo, "w2", ["router"], "objection", "我也不贊成", reply_to=r2_seq, push=False)
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "answer", "--reply-to", str(o1),
                         "--text", "照做", "--no-push"),
            2,
        )
        # One Owner ruling targeting the shared ruling r2_seq resolves both workers' objections.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1,w2", "--kind", "ruling", "--reply-to", str(r2_seq),
                         "--owner-ack", "Owner 裁定保留驗證", "--text", "保留驗證", "--no-push"),
            0,
        )
        code, _ = self.gate(report)
        self.assertEqual(code, 0)

    def test_reset_stage_and_owner_ack_isolate_attempts(self) -> None:
        self.add_worker("w1")
        report = self.repo.stage_dir("s1") / "report.md"
        report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")
        post_message(self.repo, "w1", ["router"], "objection", "舊 attempt 的異議", push=False)
        self.assertEqual(self.gate(report)[0], 1)

        # Resetting increments attempt to 2; old attempt's objection must not block attempt 2.
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "brief gap"), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["attempt"], 2)
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.gate(report)[0], 0)

        # Exhaust reset cap and resume with --owner-ack: attempt must keep increasing (never reset back to 1).
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap2"), 0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap3"), 2)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--owner-ack", "redo"), 0)
        st = self.repo.load_state()["stages"]["s1"]
        self.assertEqual((st["reset_count"], st["attempt"]), (0, 4))
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.gate(report)[0], 0)

    def test_fail_to_pass_ruling_reactivates_reviewer_and_guards_merge(self) -> None:
        sha = self.make_commit()
        self.run_cli("set-role", "--stage", "s1", "--role", "rev", "--kind", "review", "--ade", "hc", "--confirm")
        self.add_worker("rev-s1", ade="hc", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-s1"].update(kind="review", round=1, attempt=1)
            self.repo.save_members(m)
        rev_report = Path(self.repo.load_members()["workers"]["rev-s1"]["report_path"])
        rev_report.write_text("P2 issue\nVERDICT: FAIL\n")
        self.assertEqual(
            self.run_cli("post", "--as", "rev-s1", "--to", "router", "--kind", "done", "--file", str(rev_report), "--no-push"),
            0,
        )
        self.assertEqual(self.repo.load_members()["workers"]["rev-s1"]["status"], "ready")

        impl_report = self.repo.stage_dir("s1") / "report-impl.md"
        impl_report.write_text("done\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")

        # Checking the review report itself without --commit must pass (not blocked by unaddressed_fail_reviews).
        code, _ = self.gate(rev_report, "VERDICT: PASS|VERDICT: FAIL", "--allow-empty-logs")
        self.assertEqual(code, 0)

        # Merge gate (--commit) fails when a current-round FAIL review has no ruling.
        code, res = self.gate(impl_report, "IMPL DONE", "--commit", sha)
        self.assertEqual(code, 1)
        self.assertFalse(self.check_by_name(res, "unaddressed_fail_reviews")["pass"])

        # Coordinator sends targeted ruling to ready reviewer -> reactivates it and blocks gate on pending_ruling_acks.
        rout = Path(self.tmp.name) / "r.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-s1", "--kind", "ruling",
                         "--text", "核對後 P2 不成立", "--no-push", "--output", str(rout)),
            0,
        )
        rseq = json.loads(rout.read_text(encoding="utf-8"))["post"]["seq"]
        self.assertEqual(self.repo.load_members()["workers"]["rev-s1"]["status"], "active")
        code, res = self.gate(impl_report, "IMPL DONE", "--commit", sha)
        self.assertEqual(code, 1)
        self.assertTrue(self.check_by_name(res, "unaddressed_fail_reviews")["pass"])
        self.assertFalse(self.check_by_name(res, "pending_ruling_acks")["pass"])

        # Stop hook blocks rev-s1 first to read, then to ack or object.
        with self.repo.lock():
            self.assertIn("read", stop_decision(self.repo, "rev-s1") or "")
        self.run_cli("read", "--as", "rev-s1")
        with self.repo.lock():
            reason = stop_decision(self.repo, "rev-s1") or ""
            self.assertIn(f"--reply-to {rseq}", reason)

        # Reviewer confirms ruling -> status returns to ready and merge verify-gate passes.
        self.assertEqual(
            self.run_cli("post", "--as", "rev-s1", "--to", "router", "--kind", "note",
                         "--reply-to", str(rseq), "--text", "同意裁定", "--no-push"),
            0,
        )
        self.assertEqual(self.repo.load_members()["workers"]["rev-s1"]["status"], "ready")
        code, _ = self.gate(impl_report, "IMPL DONE", "--commit", sha)
        self.assertEqual(code, 0)

    def test_unpushable_native_reviewer_ack_warns_and_unlocks_with_owner_ack(self) -> None:
        self.add_worker("rev-nat", ade="native", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-nat"].update(status="ready", kind="review", done_seq=1)
            self.repo.save_members(m)
        rout = Path(self.tmp.name) / "rn.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-nat", "--kind", "ruling",
                         "--text", "駁回 P2", "--no-push", "--output", str(rout)),
            0,
        )
        rpayload = json.loads(rout.read_text(encoding="utf-8"))
        self.assertEqual(rpayload["unpushable_ack_workers"], ["rev-nat"])
        rseq = rpayload["post"]["seq"]
        report = self.repo.stage_dir("s1") / "report.md"
        report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.gate(report)[0], 1)
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-nat", "--kind", "ruling",
                         "--reply-to", str(rseq), "--owner-ack", "Owner 確認可合併", "--no-push"),
            0,
        )
        self.assertEqual(self.gate(report)[0], 0)

    def test_watch_skips_marker_on_reactivated_reviewer_and_all_ruling_skips_ready(self) -> None:
        self.add_worker("rev-s1", ade="hc", marker="VERDICT: PASS|VERDICT: FAIL")
        self.add_worker("impl-s1", ade="hc", marker="IMPL DONE")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-s1"].update(kind="review", round=1, attempt=1)
            m["workers"]["impl-s1"].update(status="ready", done_seq=1)
            self.repo.save_members(m)
        rev_report = Path(self.repo.load_members()["workers"]["rev-s1"]["report_path"])
        rev_report.write_text("P2\nVERDICT: FAIL\n")
        self.assertEqual(
            self.run_cli("post", "--as", "rev-s1", "--to", "router", "--kind", "done", "--file", str(rev_report), "--no-push"),
            0,
        )

        # Broadcast ruling (--to all) must not wake up already-ready workers or add require_ack_from.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "all", "--stage", "s1", "--kind", "ruling",
                         "--text", "設計補充", "--no-push"),
            0,
        )
        bcast = self.repo.read_board()[-1]
        self.assertEqual(bcast["to"], [])
        self.assertNotIn("require_ack_from", bcast)
        self.assertEqual(self.repo.load_members()["workers"]["impl-s1"]["status"], "ready")

        # Targeted ruling reactivates rev-s1; watch_tick must NOT misread the old report marker as MARKER_WITHOUT_POST.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-s1", "--kind", "ruling", "--text", "駁回 P2", "--no-push"),
            0,
        )
        events = self.tick("2026-01-01T00:00:00Z", {"rev-s1": {"agent_status": "working", "screen_text": "reading"}})["events"]
        self.assertNotIn("MARKER_WITHOUT_POST", [e["event"] for e in events])
        self.assertEqual(self.repo.load_members()["workers"]["rev-s1"]["status"], "active")

        # Closing a FAIL reviewer cannot bypass pending_ruling_acks.
        self.add_worker("rev-closed", ade="hc", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-closed"].update(kind="review", status="closed", done_seq=1)
            self.repo.save_members(m)
        cout = Path(self.tmp.name) / "rc.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-closed", "--kind", "ruling",
                         "--text", "駁回", "--no-push", "--output", str(cout)),
            0,
        )
        cp = json.loads(cout.read_text(encoding="utf-8"))
        self.assertEqual(cp["post"]["require_ack_from"], ["rev-closed"])
        self.assertEqual(cp["unpushable_ack_workers"], ["rev-closed"])

    def test_first_objection_to_ask_answer_is_not_re_objection(self) -> None:
        self.add_worker("w1")
        ask_seq = post_message(self.repo, "w1", ["router"], "ask", "要用 A 還是 B？", push=False)["post"]["seq"]
        ans_seq = post_message(self.repo, "router", ["w1"], "answer", "用 A", reply_to=ask_seq, push=False)["post"]["seq"]
        obj_seq = post_message(self.repo, "w1", ["router"], "objection", "A 會破壞既有契約", reply_to=ans_seq, push=False)["post"]["seq"]

        # First objection against a normal ask-answer must be resolvable by Coordinator without --owner-ack.
        ans2_out = Path(self.tmp.name) / "ans2.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "answer",
                         "--reply-to", str(obj_seq), "--text", "已核對，維持 A 並補遷移", "--no-push", "--output", str(ans2_out)),
            0,
        )
        ans2_seq = json.loads(ans2_out.read_text(encoding="utf-8"))["post"]["seq"]

        # Only objecting again to Coordinator's answer-to-objection escalates as re_objection.
        reobj_seq = post_message(self.repo, "w1", ["router"], "objection", "再異議", reply_to=ans2_seq, push=False)["post"]["seq"]
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "w1", "--kind", "answer",
                         "--reply-to", str(reobj_seq), "--text", "維持原判", "--no-push"),
            2,
        )

    def test_unrelated_owner_ack_ruling_does_not_clear_fail_review(self) -> None:
        sha = self.make_commit()
        self.add_worker("impl-s1", ade="hc", marker="IMPL DONE")
        self.add_worker("rev-s1", ade="hc", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-s1"].update(kind="review", round=1, attempt=1)
            self.repo.save_members(m)
        rev_report = Path(self.repo.load_members()["workers"]["rev-s1"]["report_path"])
        rev_report.write_text("P1 issue\nVERDICT: FAIL\n")
        self.assertEqual(
            self.run_cli("post", "--as", "rev-s1", "--to", "router", "--kind", "done", "--file", str(rev_report), "--no-push"),
            0,
        )
        rev_done_seq = self.repo.load_members()["workers"]["rev-s1"]["done_seq"]

        impl_report = self.repo.stage_dir("s1") / "report-impl.md"
        impl_report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")

        # An unrelated owner_ack ruling sent to impl-s1 must NOT clear rev-s1's FAIL review.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "impl-s1", "--kind", "ruling",
                         "--owner-ack", "Owner: 無關裁定", "--no-push"),
            0,
        )
        code, res = self.gate(impl_report, "IMPL DONE", "--commit", sha)
        self.assertEqual(code, 1)
        self.assertFalse(self.check_by_name(res, "unaddressed_fail_reviews")["pass"])

        # An owner_ack ruling explicitly replying to rev-s1's done (or targeting rev-s1) DOES address it.
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "rev-s1", "--kind", "ruling",
                         "--reply-to", str(rev_done_seq), "--owner-ack", "Owner: 接受已知限制可合併", "--no-push"),
            0,
        )
        code, res = self.gate(impl_report, "IMPL DONE", "--commit", sha)
        self.assertEqual(code, 0)
        self.assertTrue(self.check_by_name(res, "unaddressed_fail_reviews")["pass"])


class LocalDoneCheck(Base):
    def test_review_worker_can_post_fail_done_even_when_stage_logs_failed(self) -> None:
        self.add_worker("rev-s1", ade="native", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-s1"]["kind"] = "review"
            self.repo.save_members(m)
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("FAIL\nexit=1\n")
        rev_report = Path(self.repo.load_members()["workers"]["rev-s1"]["report_path"])
        rev_report.write_text("tests failed\nVERDICT: FAIL\n")
        self.assertEqual(
            self.run_cli("post", "--as", "rev-s1", "--to", "router", "--kind", "done", "--file", str(rev_report), "--no-push"),
            0,
        )
        self.assertEqual(self.repo.load_members()["workers"]["rev-s1"]["status"], "ready")

        # Review workers still get marker and placeholder checks locally.
        self.add_worker("rev-bad", ade="native", marker="VERDICT: PASS|VERDICT: FAIL")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-bad"]["kind"] = "review"
            self.repo.save_members(m)
        bad_report = Path(self.repo.load_members()["workers"]["rev-bad"]["report_path"])
        bad_report.write_text("commit <SHA>\nVERDICT: FAIL\n")
        self.assertEqual(
            self.run_cli("post", "--as", "rev-bad", "--to", "router", "--kind", "done", "--file", str(bad_report), "--no-push"),
            1,
        )

    def test_done_precheck_blocks_bad_marker_placeholders_and_logs_but_allows_empty_logs(self) -> None:
        self.add_worker("w1", marker="IMPL DONE")
        report = Path(self.repo.load_members()["workers"]["w1"]["report_path"])

        # Missing marker -> rejected locally, nothing posted, status stays active.
        report.write_text("finished without marker\n")
        out = Path(self.tmp.name) / "p.json"
        self.assertEqual(
            self.run_cli("post", "--as", "w1", "--to", "router", "--kind", "done", "--file", str(report),
                         "--no-push", "--output", str(out)),
            1,
        )
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "LOCAL_CHECK_FAILED")
        self.assertEqual(self.repo.read_board(), [])
        self.assertEqual(self.repo.load_members()["workers"]["w1"]["status"], "active")

        # Unfilled placeholder -> rejected locally.
        report.write_text("commit: <SHA>\nIMPL DONE\n")
        self.assertEqual(
            self.run_cli("post", "--as", "w1", "--to", "router", "--kind", "done", "--file", str(report), "--no-push"),
            1,
        )

        # Broken log in current round -> rejected locally.
        report.write_text("commit: abc123\nIMPL DONE\n")
        logf = self.repo.stage_dir("s1") / "logs" / "test.log"
        logf.write_text("ran tests without exit line\n")
        self.assertEqual(
            self.run_cli("post", "--as", "w1", "--to", "router", "--kind", "done", "--file", str(report), "--no-push"),
            1,
        )

        # --skip-check escape hatch still lets a worker post when needed.
        self.assertEqual(
            self.run_cli("post", "--as", "w1", "--to", "router", "--kind", "done", "--file", str(report),
                         "--skip-check", "--no-push"),
            0,
        )
        self.assertEqual(len(self.repo.read_board()), 1)

        # Empty logs directory (e.g. brief or static review worker) passes local check.
        logf.unlink()
        self.add_worker("brief-w", marker="BRIEF DONE")
        breport = Path(self.repo.load_members()["workers"]["brief-w"]["report_path"])
        breport.write_text("all set\nBRIEF DONE\n")
        self.assertEqual(
            self.run_cli("post", "--as", "brief-w", "--to", "router", "--kind", "done", "--file", str(breport), "--no-push"),
            0,
        )
        self.assertEqual(self.repo.load_members()["workers"]["brief-w"]["status"], "ready")


FAKE_ORCA = """
import json, pathlib, subprocess, sys
here = pathlib.Path(__file__).parent
with (here / "calls.log").open("a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
reply = json.loads((here / "reply.json").read_text(encoding="utf-8")).get(" ".join(sys.argv[1:3]), {"exit": 1, "out": ""})
if reply.get("hang"):
    subprocess.run([sys.executable, "-c", "import time; time.sleep(20)"])  # a grandchild that keeps the pipes open
print(reply["out"])
sys.exit(reply.get("exit", 0))
"""


def orca_agent(sid: str, agent: str = "claude", **fields: object) -> dict:
    return {"paneKey": f"pane-{sid}", "address": f"orca_session_id:{sid}", "orcaSessionId": sid, "agentType": agent,
            "state": "done", "conversationName": f"title {sid}", "updatedAt": 1797732579334, **fields}


class BoardOrca(Base):
    """`board` lists the sessions Orca holds for the project that superagent never registered."""

    def setUp(self) -> None:
        super().setUp()
        self.orca_off.stop()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        (self.bin / "fake.py").write_text(FAKE_ORCA, encoding="utf-8")
        exe = self.bin / ("orca.cmd" if os.name == "nt" else "orca")
        exe.write_text(f'@"{sys.executable}" "{self.bin / "fake.py"}" %*\n' if os.name == "nt"
                       else f'#!/bin/sh\nexec "{sys.executable}" "{self.bin / "fake.py"}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
        self.use_orca(str(exe))
        self.replies: dict[str, dict] = {}
        self.listing("agent")
        self.listing("terminal")

    def use_orca(self, command: str) -> None:
        env = mock.patch.dict(os.environ, {"ORCA_CLI_COMMAND": command})
        env.start()
        self.addCleanup(env.stop)

    def workspace(self, path: Path | str, *agents: dict, repo: str = "r1", kind: str = "git") -> dict:
        return {"workspaceKind": kind, "repoId": repo, "path": str(path), "agents": list(agents)}

    def ps(self, *rows: dict, **result: object) -> None:
        self.listing("worktree", *rows, verb="ps", **result)

    def listing(self, kind: str, *rows: object, verb: str = "list", **result: object) -> None:
        """`orca agent list` or `orca terminal list`; both name a workspace only by its worktreeId."""
        scope = {"hostIds": ["local"], "omittedHostIds": []}
        self.reply(f"{kind} {verb}", json.dumps({"ok": True, "result": {f"{kind}s": list(rows), "truncated": False,
                                                                         "hostScope": scope, **result}}))

    def reply(self, command: str, out: str = "", **how: object) -> None:
        self.replies[command] = {"out": out, **how}
        (self.bin / "reply.json").write_text(json.dumps(self.replies), encoding="utf-8")

    def board(self, code: int = 0) -> tuple[str, dict]:
        out = Path(self.tmp.name) / "board.json"
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            self.assertEqual(self.run_cli("board", "--output", str(out)), code)
        return text.getvalue(), json.loads(out.read_text(encoding="utf-8"))["orca"] if out.exists() else {}

    def test_unregistered_session_is_listed(self) -> None:
        self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi", conversationName="確認 ego lite\n使用方式")))
        text, orca = self.board()
        self.assertIn("1 個沒對上 superagent 的登記", text)
        self.assertRegex(text, r"pi \| done \| .*確認 ego lite 使用方式.*orca_session_id:s-pi")
        self.assertEqual([s["session"] for s in orca["unregistered"]], ["orca_session_id:s-pi"])

    def test_listed_even_when_the_project_was_never_initialized(self) -> None:
        self.repo.config.unlink()
        self.repo.members.unlink()
        self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi")))
        text, _ = self.board(code=1)
        self.assertIn("orca_session_id:s-pi", text)
        self.assertIn("Missing config", text)

    def test_session_without_an_id_yet_is_still_listed(self) -> None:
        # Orca gives a terminal agent no ID until it first reports.
        self.ps(self.workspace(self.proj, orca_agent("x", "pi", address=None, orcaSessionId=None)))
        self.assertRegex(self.board()[0], r"pi \| done \| .*還沒有 session ID")

    def test_scope_is_the_project_and_its_worktrees(self) -> None:
        other = Path(self.tmp.name) / "other"
        self.ps(self.workspace(self.proj, orca_agent("s-main")), self.workspace(other / "wt", orca_agent("s-wt")),
                self.workspace(other, orca_agent("s-other"), repo="r2"))
        self.assertEqual({s["session"] for s in self.board()[1]["unregistered"]},
                         {"orca_session_id:s-main", "orca_session_id:s-wt"})
        # Every folder workspace of one Orca group shares a repoId, so only the path ties it to the project.
        self.ps(self.workspace(self.proj, orca_agent("s-main"), kind="folder-workspace"),
                self.workspace(other, orca_agent("s-other"), kind="folder-workspace"))
        self.assertEqual([s["session"] for s in self.board()[1]["unregistered"]], ["orca_session_id:s-main"])

    def test_registered_router_and_worker_are_left_out(self) -> None:
        self.add_worker("w1", ade="orca")
        self.add_worker("w2", ade="orca")
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade="orca", ref="term_router")
            m["workers"]["w1"]["backend_ref"] = "ctx_1"
            m["workers"]["w2"]["status"] = "closed"
            self.repo.save_members(m)
        self.ps(self.workspace(self.proj, orca_agent("s-router", address="term_router"), orca_agent("s-w1")))
        self.reply("orchestration worker-show",
                   json.dumps({"ok": True, "result": {"dispatch": {"assigneePaneKey": "pane-s-w1"}}}))
        text, orca = self.board()
        self.assertEqual((orca["error"], orca["unregistered"], orca["notes"]), (None, [], []))
        self.assertIn("0 個沒對上", text)
        self.assertIn("看到 2 個", text)  # what Orca did list, so a zero can be told from an empty answer
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"]["ref"] = "structworker_1"
            self.repo.save_members(m)
        self.assertRegex(self.board()[0], r"Coordinator.*可能也列在")
        calls = {" ".join(ln.split()[:2]) for ln in (self.bin / "calls.log").read_text(encoding="utf-8").splitlines()}
        # read-only queries only
        self.assertEqual(calls, {"worktree ps", "agent list", "terminal list", "orchestration worker-show"})

    def assert_unknown(self, reason: str) -> None:
        text, orca = self.board()
        self.assertRegex(text, rf"無法查詢 Orca（.*{reason}.*）")
        self.assertNotRegex(text, r"看到 \d+ 個|\d+ 個沒對上")
        self.assertIsNone(orca["unregistered"])
        self.assertRegex(orca["error"], reason)
        self.assertIn("'own-demo' | board #0", text)  # the registry part still prints

    def test_failed_query_is_reported_as_unknown(self) -> None:
        self.reply("worktree ps", json.dumps({"ok": False, "error": {"message": "runtime is not reachable"}}), exit=1)
        self.assert_unknown("runtime is not reachable")
        self.reply("worktree ps", "", exit=3)
        self.assert_unknown("結束碼 3")
        for out in ("not json", "[]", '{"ok": true, "result": {}}', '{"ok": true, "result": {"worktrees": [{"path": "x"}]}}'):
            self.reply("worktree ps", out)
            self.assert_unknown("格式")

    def test_failed_follow_up_query_is_reported_as_unknown(self) -> None:
        self.add_worker("w1", ade="orca")
        self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi")))
        good = json.dumps({"ok": True, "result": {"dispatch": {"assigneePaneKey": "w1:leaf"}}})
        self.reply("orchestration worker-show", good)
        for command in ("agent list", "terminal list", "orchestration worker-show"):
            with self.subTest(command=command):
                before = dict(self.replies)
                self.reply(command, "", exit=4)
                self.assert_unknown("結束碼 4")
                self.reply(command, "not json")
                self.assert_unknown("格式不符")
                self.reply(command, '{"ok": true, "result": {}}')
                self.assert_unknown("格式不符")
                self.reply(command, hang=True)
                with mock.patch("sa.board.ORCA_QUERY_SEC", 3.0):
                    self.assert_unknown("逾時")
                self.reply(command, **before[command])
        self.assertIsNone(self.board()[1]["error"])

    def test_malformed_worker_show_is_reported_as_unknown(self) -> None:
        self.add_worker("w1", ade="orca")
        self.ps(self.workspace(self.proj, orca_agent("s-w1")))
        for result in ({}, {"dispatch": None}, {"dispatch": ["x"]}, {"dispatch": {"assigneePaneKey": ["x"]}}):
            with self.subTest(result=result):
                self.reply("orchestration worker-show", json.dumps({"ok": True, "result": result}))
                self.assert_unknown("w1.*worker-show.*格式不符")
                self.assertIsNone(self.board()[1]["unverified"])

    def test_missing_cli_is_reported_as_unknown(self) -> None:
        self.use_orca(str(self.bin / "no-such-orca"))
        self.assert_unknown("no-such-orca")
        os.environ.pop("ORCA_CLI_COMMAND")
        with mock.patch("sa.adaptors.orca_adaptor.shutil.which", return_value=None):
            self.assert_unknown("找不到 orca")

    def test_hung_query_times_out_and_is_reported_as_unknown(self) -> None:
        self.reply("worktree ps", hang=True)
        with mock.patch("sa.board.ORCA_QUERY_SEC", 1.5):
            t0 = time.monotonic()
            self.assert_unknown("逾時")
        self.assertLess(time.monotonic() - t0, 12)

    def test_disconnected_session_is_not_called_online(self) -> None:
        def terminal(tab: str, **fields: object) -> dict:
            return orca_agent(tab, address=None, paneKey=f"{tab}:leaf", **fields)

        self.ps(self.workspace(self.proj, orca_agent("pty", address="term_1", paneKey="pty:leaf", hasLivePty=True),
                               orca_agent("chat", structuredHostOwned=True), orca_agent("idle-chat"),
                               terminal("exited"), terminal("exited-mid-turn", state="working"), terminal("reattached"),
                               terminal("unverifiable"), terminal("unlisted"),
                               orca_agent("contradicted", paneKey="contradicted:leaf", hasLivePty=True)))
        self.listing("terminal", None, *(self.listed_terminal(tab, f"r1::{self.proj}", verdict) for tab, verdict in (
            ("exited", "exited"), ("exited-mid-turn", "exited"), ("reattached", "live"), ("unverifiable", "unverifiable"),
            ("contradicted", "exited"))))
        text, orca = self.board()
        self.assertEqual({s["session"].split(":")[1] if ":" in s["session"] else s["session"]: s["liveness"]
                          for s in orca["unregistered"]},
                         {"term_1": "online", "chat": "online", "reattached": "online", "exited": "disconnected",
                          "exited-mid-turn": "disconnected", "idle-chat": "unknown", "unverifiable": "unknown",
                          "unlisted": "unknown", "contradicted": "unknown"})
        self.assertRegex(text, r"看到 9 個.*在線 3、斷線 2、狀態不明 4")
        self.assertRegex(text, r"claude \| done \| 斷線 \| .*orca_session_id:exited\n")
        self.assertRegex(text, r"狀態不明：.*不能當成還在")

    def test_malformed_agent_does_not_stop_the_board(self) -> None:
        stamps = ["yesterday", float("nan"), 1e30, True]
        self.ps(self.workspace(self.proj, None, "x", orca_agent("s-pi", "pi"), orca_agent("s-odd", address=["a"], paneKey={}),
                               *(orca_agent(f"s-{i}", updatedAt=v) for i, v in enumerate(stamps))))
        text, orca = self.board()
        self.assertRegex(text, r"注意：.*2 筆.*格式不符")
        self.assertRegex(text, r"看到 6 個")
        at = {s["session"]: s["updated_at"] for s in orca["unregistered"]}
        self.assertTrue(at["orca_session_id:s-pi"])
        self.assertEqual([at[f"orca_session_id:s-{i}"] for i in range(len(stamps))], [None] * len(stamps))

    def test_workers_left_after_the_budget_are_not_queried(self) -> None:
        for wid in ("w1", "w2", "w3", "w4"):
            self.add_worker(wid, ade="orca")
        self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi")))
        self.reply("orchestration worker-show", hang=True)
        with mock.patch("sa.board.ORCA_QUERY_SEC", 3.0):
            self.assert_unknown("w1.*逾時，上限")
        calls = (self.bin / "calls.log").read_text(encoding="utf-8")
        self.assertEqual(calls.count("worker-show"), 1)

    def listed_agent(self, sid: str, worktree: str, **fields: object) -> dict:
        return {"orcaSessionId": sid, "agent": "claude", "state": "working", "worktreeId": worktree,
                "paneKey": f"{sid}:leaf", "title": f"title {sid}", "updatedAt": 1797732579334, **fields}

    def listed_terminal(self, tab: str, worktree: str, verdict: str = "live", **fields: object) -> dict:
        return {"tabId": tab, "leafId": "leaf", "handle": f"term_{tab}", "worktreeId": worktree, "verdict": verdict,
                "title": f"title {tab}", **fields}

    def test_session_in_a_worktree_orca_hides_is_listed(self) -> None:
        # Orca leaves a worktree made with plain git out of `worktree ps` when the repo hides those.
        self.ps(self.workspace(self.proj, orca_agent("s-main")))
        self.listing("agent", self.listed_agent("s-hidden", "r1::D:/wt/hidden"), self.listed_agent("s-gone", "r1::D:/wt/hidden"),
                     self.listed_agent("s-main", f"r1::{self.proj}", paneKey="pane-s-main"),
                     self.listed_agent("s-other", "r2::D:/other"), self.listed_agent("s-bot", "folder:x"))
        self.listing("terminal", self.listed_terminal("s-hidden", "r1::D:/wt/hidden"),
                     self.listed_terminal("s-gone", "r1::D:/wt/hidden", "exited"))
        text, orca = self.board()
        self.assertEqual({s["session"]: (s["liveness"], s["path"]) for s in orca["unregistered"]},
                         {"orca_session_id:s-main": ("unknown", str(self.proj)),
                          "orca_session_id:s-hidden": ("online", "D:/wt/hidden"),
                          "orca_session_id:s-gone": ("disconnected", "D:/wt/hidden")})
        self.assertRegex(text, r"看到 3 個 session（在線 1、斷線 1、狀態不明 1），其中 3 個沒對上")
        self.assertRegex(text, r"claude \| working \| 在線 \| .*title s-hidden.*D:/wt/hidden")
        # The Coordinator's own ref is a terminal handle, which `agent list` does not carry.
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade="orca", ref="term_s-hidden")
            self.repo.save_members(m)
        self.assertNotIn("orca_session_id:s-hidden", {s["session"] for s in self.board()[1]["unregistered"]})

    def test_router_that_cannot_be_matched_is_not_called_unregistered(self) -> None:
        def assert_split(unregistered: list[str], unverified: list[str]) -> None:
            text, orca = self.board()
            self.assertEqual([s["session"] for s in orca["unregistered"]], [f"orca_session_id:{s}" for s in unregistered])
            self.assertEqual([s["session"] for s in orca["unverified"]], [f"orca_session_id:{s}" for s in unverified])
            self.assertIn(f"{len(unregistered)} 個沒對上 superagent 的登記，{len(unverified)} 個無法確認是否已登記", text)
            for sid in unverified:
                self.assertRegex(text, rf"orca_session_id:{sid} \| 無法確認是否已登記")
            self.assertRegex(text, r"注意：對不出 Coordinator 是哪個 session")

        def set_router(ref: str) -> None:
            with self.repo.lock():
                m = self.repo.load_members()
                m["router"].update(ade="orca", ref=ref)
                self.repo.save_members(m)

        self.ps(self.workspace(self.proj))
        self.listing("agent", self.listed_agent("s-router", "r1::D:/wt/hidden"), self.listed_agent("s-other", "r1::D:/wt/hidden"))
        other = self.listed_terminal("s-other", "r1::D:/wt/hidden")
        # The Coordinator in a hidden worktree is matched only through `terminal list`: first it fails, then it leaves the Coordinator out.
        set_router("term_s-router")
        self.reply("terminal list", "", exit=1)
        self.assert_unknown("結束碼 1")
        self.assertNotIn("s-router", self.board()[0])
        self.listing("terminal", other)
        assert_split(["s-other"], ["s-router"])
        # A chat Coordinator is registered by its session id, which `agent list` does carry.
        set_router("orca_session_id:s-router")
        orca = self.board()[1]
        self.assertEqual(([s["session"] for s in orca["unregistered"]], orca["unverified"]), (["orca_session_id:s-other"], []))
        # An Orca chat has no terminal, so a session that has one is not the Coordinator.
        set_router("structworker_1")
        assert_split(["s-other"], ["s-router"])

    def test_project_that_is_itself_a_hidden_worktree(self) -> None:
        self.ps(self.workspace("D:/main"))
        self.listing("agent", self.listed_agent("s-here", f"r1::{self.proj}"))
        self.assertEqual([s["session"] for s in self.board()[1]["unregistered"]], ["orca_session_id:s-here"])

    def test_only_what_orca_showed_is_counted(self) -> None:
        def assert_seen(count: int | None) -> None:
            text, orca = self.board()
            self.assertEqual(re.findall(r"Orca 上看到 (\d+) 個 session", text), [] if count is None else [str(count)])
            self.assertNotRegex(text, r"專案(至少)?有 \d+ 個|至少有|總共|共 ?\d+ 個")
            self.assertIn("沒查：hc 管理的終端機、直接開的終端機或 IDE、其他機器。看不到不代表沒有。", text)
            self.assertEqual(orca["not_checked"], ["hc 管理的終端機", "直接開的終端機或 IDE", "其他機器"])

        self.ps(self.workspace(self.proj))
        assert_seen(0)
        self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi")))
        assert_seen(1)
        # Without a repoId the session in the other worktree cannot be tied to the project.
        self.ps({**self.workspace(self.proj), "repoId": None}, self.workspace("D:/wt", orca_agent("s-wt")))
        assert_seen(0)
        self.ps(self.workspace("D:/other"))
        assert_seen(None)
        self.reply("worktree ps", "", exit=1)
        assert_seen(None)

    def test_malformed_row_and_unrecognized_terminal_are_explained(self) -> None:
        def assert_noted(reason: str) -> None:
            text, _ = self.board()
            self.assertIn("看到 0 個 session", text)
            self.assertRegex(text, rf"注意：.*{reason}")

        self.ps(self.workspace(self.proj))
        self.assertNotIn("注意：", self.board()[0])
        for kind in ("agent", "terminal"):
            self.listing(kind, None, {"paneKey": "x"})
            assert_noted("2 筆.*格式不符")
            self.listing(kind)
        # An agent that never reported, such as one stopped at an update prompt, is only a terminal to Orca.
        self.listing("terminal", self.listed_terminal("codex", f"r1::{self.proj}", title="Codex - action required"),
                     self.listed_terminal("closed", f"r1::{self.proj}", "exited"), self.listed_terminal("far", "r2::D:/other"))
        assert_noted("1 個終端機.*沒有認出")
        text, orca = self.board()
        self.assertRegex(text, r"Codex - action required \| .*term_codex")
        self.assertEqual([t["session"] for t in orca["terminals"]], ["term_codex"])
        # superagent's own watcher is no agent.
        with self.repo.lock():
            m = self.repo.load_members()
            m["watcher"] = {"ade": "orca", "ref": "term_codex"}
            self.repo.save_members(m)
        self.assertNotIn("注意：", self.board()[0])

    def test_empty_or_malformed_host_scope_is_unknown(self) -> None:
        for scope in (None, "local", {}, {"omittedHostIds": "ssh:box"}, {"omittedHostIds": [None]}):
            with self.subTest(scope=scope):
                self.ps(self.workspace(self.proj, orca_agent("s-pi", "pi")), hostScope=scope)
                text, orca = self.board()
                self.assertEqual([s["session"] for s in orca["unregistered"]], ["orca_session_id:s-pi"])
                self.assertRegex(text, "注意：Orca 的查詢範圍不明")

    def test_registered_worker_orca_has_not_recognized_is_not_an_unrecognized_terminal(self) -> None:
        self.add_worker("w1", ade="orca")
        self.ps(self.workspace(self.proj))
        self.listing("terminal", self.listed_terminal("w1", f"r1::{self.proj}"), self.listed_terminal("sh", f"r1::{self.proj}"))
        self.reply("orchestration worker-show",
                   json.dumps({"ok": True, "result": {"dispatch": {"assigneePaneKey": "w1:leaf"}}}))
        text, orca = self.board()
        self.assertEqual([t["session"] for t in orca["terminals"]], ["term_sh"])
        self.assertRegex(text, "還有 1 個終端機")

    def test_worker_orca_cannot_place_is_marked(self) -> None:
        self.add_worker("w1", ade="orca")
        self.ps(self.workspace(self.proj, orca_agent("s-w1")))
        for ref, dispatch in (("ctx_1", {}), ("ctx_1", {"assigneePaneKey": None}), (None, {})):
            with self.subTest(ref=ref, dispatch=dispatch):
                with self.repo.lock():
                    m = self.repo.load_members()
                    m["workers"]["w1"]["backend_ref"] = ref
                    self.repo.save_members(m)
                self.reply("orchestration worker-show", json.dumps({"ok": True, "result": {"dispatch": dispatch}}))
                text, orca = self.board()
                self.assertEqual(orca["unregistered"], [])
                self.assertEqual([s["session"] for s in orca["unverified"]], ["orca_session_id:s-w1"])
                self.assertRegex(text, r"0 個沒對上.*1 個無法確認是否已登記")
                self.assertRegex(text, r"注意：對不出已登記的 member w1 是哪個 session.*可能也列在")

    def test_partial_answers_are_marked(self) -> None:
        self.ps(self.workspace(Path(self.tmp.name) / "other", orca_agent("s-other")))
        text, orca = self.board()
        self.assertRegex(text, r"Orca 沒有登記這個專案路徑")
        self.assertIsNone(orca["unregistered"])
        self.ps(self.workspace(self.proj), truncated=True, hostScope={"hostIds": ["local"], "omittedHostIds": ["ssh:box"]})
        text, orca = self.board()
        self.assertIn("只回傳部分資料", text)
        self.assertIn("ssh:box", text)


class BoardView(Base):
    def board(self, *extra: str) -> dict:
        out = Path(self.tmp.name) / "board.json"
        out.unlink(missing_ok=True)
        self.assertEqual(self.run_cli("board", "--output", str(out), *extra), 0)
        return json.loads(out.read_text(encoding="utf-8"))

    def row(self, stage: str = "s1", *extra: str) -> dict:
        return next(r for r in self.board(*extra)["stages"] if r["stage"] == stage)

    def pass_gate(self) -> None:
        report = self.repo.stage_dir("s1") / "r.md"
        report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(report), "--marker", "IMPL DONE",
                                      "--commit", self.head_sha()), 0)

    def test_status_subcommand_is_gone(self) -> None:
        with self.assertRaises(SystemExit):
            self.run_cli("status")

    def test_verify_gate_records_last_gate(self) -> None:
        report = self.repo.stage_dir("s1") / "r.md"
        report.write_text("no marker\n")
        sha = self.head_sha()
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(report), "--marker", "IMPL DONE",
                                      "--commit", sha), 1)
        g = self.repo.load_state()["stages"]["s1"]["last_gate"]
        self.assertEqual((g["pass"], g["round"], g["attempt"], g["report"], g["commit"]),
                         (False, 1, 1, str(report.resolve()), sha))
        self.pass_gate()
        self.assertTrue(self.repo.load_state()["stages"]["s1"]["last_gate"]["pass"])

    def test_display_states(self) -> None:
        self.assertEqual(self.row()["status"], "idle")
        self.add_worker("w1")
        self.assertEqual(self.row()["status"], "running")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w1"]["status"] = "ready"
            self.repo.save_members(m)
        self.pass_gate()
        self.assertEqual(self.row()["status"], "running")  # a ready worker keeps the stage running
        self.run_cli("close-worker", "--worker", "w1", "--skip-backend")
        r = self.row()
        self.assertEqual((r["status"], r["last_gate"]["pass"], r["worker_counts"]), ("closable", True, {"active": 0, "ready": 0, "closed": 1}))
        ruling = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling.write_text("FAIL")
        self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling))
        self.assertEqual(self.row()["status"], "idle")  # the pass belongs to round 1, the stage is on round 2
        for _ in range(3):
            self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap")
        self.assertEqual(self.row()["status"], "halted:owner_required")
        with self.repo.lock():
            st = self.repo.load_state()
            st["stages"]["s1"]["status"] = "round_limit"
            self.repo.save_state(st)
        self.assertEqual(self.row()["status"], "round_limit")

    def test_counts_detail_and_archive_listing(self) -> None:
        self.add_worker("w1")
        post_message(self.repo, "w1", ["router"], "objection", "不同意", push=False)
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm")
        b = self.board("--stage", "s1")
        r = b["stages"][0]
        self.assertEqual((b["board_head"], b["router_unread"], r["unresolved_objections"], r["pending_ruling_acks"]), (1, [1], 1, 0))
        self.assertEqual([w["id"] for w in b["stage_detail"]["workers"]], ["w1"])
        self.assertIn("impl", b["stage_detail"]["roles"])
        self.assertNotIn("archived", b)
        self.assertEqual(self.board("--all")["archived"], [])
        self.assertEqual(self.run_cli("board", "--stage", "nope"), 1)

    def test_board_all_output_json_fields_include_stages_archived_and_tidied(self) -> None:
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g2", "--base", "HEAD")
        self.pass_gate()
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        b = self.board("--all")
        self.assertEqual([r["stage"] for r in b["stages"]], ["s2"])
        self.assertEqual(len(b["archived"]), 1)
        arch = b["archived"][0]
        self.assertEqual((arch["stage"], arch["tidied"], arch["owner_ack"]), ("s1", True, None))
        self.assertTrue(arch["closed_at"])
        self.assertTrue(arch["last_gate"]["pass"])
        self.assertEqual(arch["archive"], str(self.repo.archive_dir("s1")))

    def test_reset_and_rerun_stage_new_void_the_pass(self) -> None:
        self.pass_gate()
        self.assertEqual(self.row()["status"], "closable")
        self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap")
        self.assertEqual(self.row()["status"], "idle")  # the pass belongs to attempt 1
        self.pass_gate()
        self.assertEqual(self.row()["status"], "closable")
        self.run_cli("stage-new", "--stage", "s1", "--goal", "g2", "--base", "HEAD", "--force")
        self.assertEqual(self.row()["status"], "idle")  # a rewritten brief needs a new gate


class GateChecks(Base):
    """verify-gate --commit: the brief's scope block and, for a user-visible stage, the acceptance record."""

    def setUp(self) -> None:
        super().setUp()
        self.base = self.commit({"README.md": "base\n"})
        self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--base", self.base, "--force")
        self.sdir = self.repo.stage_dir("s1")
        self.report = self.sdir / "r.md"
        self.report.write_text("ok\nIMPL DONE\n")
        (self.sdir / "logs" / "test.log").write_text("ok\nexit=0\n")

    def commit(self, files: dict[str, str]) -> str:
        for rel, body in files.items():
            (self.proj / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.proj / rel).write_text(body)
        git = ["git", "-C", str(self.proj)]
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c"], check=True)
        return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    def scope(self, *globs: str) -> None:
        brief = self.sdir / "brief.md"
        text = brief.read_text(encoding="utf-8")
        block = "```scope\n" + "".join(f"{g}\n" for g in globs) + "```"
        brief.write_text(re.sub(r"```scope\n.*?```", lambda _: block, text, flags=re.S), encoding="utf-8")

    def gate(self, sha: str, *extra: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "gate.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE",
                            "--commit", sha, "--output", str(out), *extra)
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def check(self, res: dict, name: str) -> dict | None:
        return next((c for c in res["checks"] if c["name"] == name), None)

    def accept(self, **fields: object) -> None:
        (self.sdir / "shots").mkdir(exist_ok=True)
        (self.sdir / "shots" / "home.png").write_bytes(b"png")
        rec = {"served_commit": None, "screenshots": ["shots/home.png"],
               "deploy_steps": [{"step": "install", "done": True}, {"step": "serve", "done": True}], **fields}
        (self.sdir / "acceptance.json").write_text(json.dumps(rec), encoding="utf-8")

    def test_glob_semantics(self) -> None:
        cases = [("src/a/**", "src/a/b/c.ts", True), ("src/a/**", "src/ab/c.ts", False), ("src/*.ts", "src/x.ts", True),
                 ("src/*.ts", "src/d/x.ts", False), ("**/*.md", "README.md", True), ("**/*.md", "d/e/f.md", True),
                 ("test/", "test/x/y.ts", True), ("test/", "tests/y.ts", False), ("a?.ts", "ab.ts", True)]
        for pattern, path, hit in cases:
            self.assertEqual(bool(glob_regex(pattern).fullmatch(path)), hit, (pattern, path))

    def test_files_outside_scope_are_named_and_fail(self) -> None:
        self.scope("src/features/agent/**", "test/**")
        sha = self.commit({"src/features/agent/chat.ts": "x", "test/chat.test.ts": "x",
                           "apps/web/tools/visual/scenes.ts": "x", "src/features/serve/context.ts": "x"})
        code, res = self.gate(sha)
        scope = self.check(res, "scope")
        self.assertEqual(code, 1)
        self.assertEqual(scope["outside"], ["apps/web/tools/visual/scenes.ts", "src/features/serve/context.ts"])
        self.assertEqual(scope["changed"], 4)

    def test_rename_into_scope_still_lists_the_old_path(self) -> None:
        self.scope("src/**", "README.md")
        sha = self.commit({"src/moved.md": "base\n"})
        (self.proj / "README.md").unlink()
        sha = self.commit({})
        self.assertEqual(self.check(self.gate(sha)[1], "scope")["outside"], [])
        self.scope("src/**")
        self.assertEqual(self.check(self.gate(sha)[1], "scope")["outside"], ["README.md"])

    def test_brief_without_scope_block_fails_with_how_to_add_it(self) -> None:
        brief = self.sdir / "brief.md"
        brief.write_text(brief.read_text(encoding="utf-8").replace("```scope\n```", ""), encoding="utf-8")
        code, res = self.gate(self.commit({"a.ts": "x"}))
        scope = self.check(res, "scope")
        self.assertEqual((code, scope["pass"], scope["error"]), (1, False, "no scope block"))
        self.assertIn("```scope", "\n".join(scope["hint"]))

    def test_empty_scope_block_allows_nothing(self) -> None:
        self.assertEqual(self.check(self.gate(self.commit({"a.ts": "x"}))[1], "scope")["outside"], ["a.ts"])

    def test_owner_ack_per_file_passes_and_is_recorded(self) -> None:
        self.scope("src/**")
        sha = self.commit({"src/a.ts": "x", "b.ts": "x", "c.ts": "x"})
        code, res = self.gate(sha, "--owner-ack", "b.ts=Owner 同意")
        self.assertEqual((code, self.check(res, "scope")["outside"]), (1, ["c.ts"]))
        code, res = self.gate(sha, "--owner-ack", "b.ts=Owner 同意", "--owner-ack", "c.ts=暫時例外")
        self.assertEqual(code, 0)
        self.assertEqual(self.check(res, "scope")["owner_acks"], {"b.ts": "Owner 同意", "c.ts": "暫時例外"})
        gate = self.repo.load_state()["stages"]["s1"]["last_gate"]
        self.assertEqual((gate["pass"], gate["commit"], gate["scope_owner_acks"]["c.ts"]), (True, sha, "暫時例外"))
        self.assertEqual(self.gate(sha, "--owner-ack", "c.ts")[0], 1)  # a reason is required

    def test_without_commit_neither_check_runs(self) -> None:
        self.run_cli("mark-user-visible", "--stage", "s1")
        out = Path(self.tmp.name) / "g.json"
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker",
                                      "IMPL DONE", "--output", str(out)), 0)
        names = [c["name"] for c in json.loads(out.read_text(encoding="utf-8"))["checks"]]
        self.assertNotIn("scope", names)
        self.assertNotIn("user_visible_acceptance", names)

    def test_user_visible_stage_needs_a_matching_acceptance_record(self) -> None:
        self.scope("**")
        self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--base", self.base, "--user-visible")
        sha = self.commit({"a.ts": "x"})
        code, res = self.gate(sha)
        acc = self.check(res, "user_visible_acceptance")
        self.assertEqual(code, 1)
        self.assertIn(str(self.sdir / "acceptance.json"), acc["missing"][0])
        self.assertIn("served_commit", acc["hint"][-1])  # the format travels with the failure
        self.accept(served_commit=sha[:7])
        self.assertEqual(self.gate(sha)[0], 0)  # a short SHA names the same commit
        fixed = self.commit({"a.ts": "y"})  # a fix round moved the commit: the old acceptance no longer counts
        acc = self.check(self.gate(fixed)[1], "user_visible_acceptance")
        self.assertFalse(acc["pass"])
        self.assertIn("redeploy", acc["missing"][0])
        self.accept(served_commit=fixed, screenshots=["shots/home.png", "shots/gone.png"])
        self.assertIn("gone.png", self.check(self.gate(fixed)[1], "user_visible_acceptance")["missing"][0])
        (self.sdir / "shots").mkdir(exist_ok=True)
        (self.sdir / "shots" / "empty.png").write_bytes(b"")
        self.accept(served_commit=fixed, screenshots=["shots/empty.png"])
        self.assertIn("empty", self.check(self.gate(fixed)[1], "user_visible_acceptance")["missing"][0])
        self.accept(served_commit=fixed, screenshots=[])
        self.assertEqual(self.check(self.gate(fixed)[1], "user_visible_acceptance")["missing"],
                         ["screenshots: at least one screenshot path"])
        self.accept(served_commit=fixed, deploy_steps=[{"step": "install", "done": True}, {"step": "migrate", "done": False}])
        self.assertEqual(self.check(self.gate(fixed)[1], "user_visible_acceptance")["missing"],
                         ["deploy_steps: unchecked step migrate"])
        self.accept(served_commit=fixed, deploy_steps=[])
        self.assertFalse(self.check(self.gate(fixed)[1], "user_visible_acceptance")["pass"])
        self.accept(served_commit=fixed)
        self.assertEqual(self.gate(fixed)[0], 0)

    def test_marking_an_existing_stage_voids_its_pass_and_survives_stage_new(self) -> None:
        self.scope("**")
        sha = self.commit({"a.ts": "x"})
        self.assertEqual(self.gate(sha)[0], 0)
        self.assertIsNone(self.check(self.gate(sha)[1], "user_visible_acceptance"))
        self.assertEqual(self.run_cli("mark-user-visible", "--stage", "s1"), 0)
        self.assertNotIn("last_gate", self.repo.load_state()["stages"]["s1"])
        self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--base", self.base, "--force")
        self.scope("**")
        self.assertEqual(self.gate(sha)[0], 1)  # recreating the stage keeps the mark
        self.assertEqual(self.run_cli("mark-user-visible", "--stage", "nope"), 1)

    def close(self) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "close.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("stage-close", "--stage", "s1", "--output", str(out))
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def test_only_a_passing_commit_gate_closes_the_stage(self) -> None:
        self.scope("src/**")
        sha = self.commit({"outside.txt": "x"})
        self.assertEqual(self.gate(sha)[0], 1)
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE"), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["last_gate"]["commit"], sha)  # the commit FAIL stands
        code, res = self.close()
        self.assertEqual(code, 1)
        self.assertIn("verify-gate --commit", res["reasons"][0])
        with self.repo.lock():  # a pass recorded without a commit does not count either
            st = self.repo.load_state()
            st["stages"]["s1"]["last_gate"] = {"pass": True, "round": 1, "attempt": 1}
            self.repo.save_state(st)
        self.assertEqual(self.close()[0], 1)
        self.scope("**")
        self.assertEqual(self.gate(sha)[0], 0)
        self.assertEqual(self.close()[0], 0)

    def test_a_reset_or_mark_while_the_gate_runs_is_not_recorded(self) -> None:
        self.scope("**")
        sha = self.commit({"a.ts": "x"})
        for argv in (("reset-stage", "--stage", "s1", "--reason", "gap"), ("mark-user-visible", "--stage", "s1")):
            (self.sdir / "logs" / "test.log").write_text("ok\nexit=0\n")

            def racing(*a: object, **kw: object) -> dict:
                self.assertEqual(self.run_cli(*argv), 0)
                return check_scope(*a, **kw)

            with mock.patch("sa.stage.check_scope", side_effect=racing):
                code, res = self.gate(sha)
            self.assertEqual((argv[0], code, self.check(res, "stage_unchanged")["pass"]), (argv[0], 1, False))
            self.assertNotIn("last_gate", self.repo.load_state()["stages"]["s1"])
            self.assertEqual(self.close()[0], 1)

    def test_a_stage_rebuild_while_the_gate_runs_is_not_recorded(self) -> None:
        self.scope("**")
        sha = self.commit({"outside.txt": "x"})

        def rebuild(*a: object, **kw: object) -> dict:
            result = check_scope(*a, **kw)
            self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g2", "--base", self.base, "--force"), 0)
            return result

        def move_base(*a: object, **kw: object) -> dict:
            result = check_scope(*a, **kw)
            with self.repo.lock():
                st = self.repo.load_state()
                st["stages"]["s1"]["base"] = sha
                self.repo.save_state(st)
            return result

        for race in (rebuild, move_base):
            self.scope("**")
            with mock.patch("sa.stage.check_scope", side_effect=race):
                code, res = self.gate(sha)
            self.assertEqual((race.__name__, code, self.check(res, "stage_unchanged")["pass"]), (race.__name__, 1, False))
            self.assertNotIn("last_gate", self.repo.load_state()["stages"]["s1"])
            self.assertEqual(self.close()[0], 1)

    def test_a_fix_round_scope_block_is_ignored_and_says_so(self) -> None:
        self.scope("src/**")
        sha = self.commit({"outside.txt": "x"})
        (self.sdir / "brief_r2.md").write_text("```scope\nsrc/**\noutside.txt\n```\n", encoding="utf-8")
        ruling = self.sdir / "ruling.md"
        ruling.write_text("fix scope", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling)), 0)
        self.assertIn("不生效", out.getvalue())
        (self.sdir / "logs" / "r2_test.log").write_text("ok\nexit=0\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code, res = self.gate(sha)
        scope = self.check(res, "scope")
        self.assertEqual((code, scope["outside"]), (1, ["outside.txt"]))
        self.assertEqual(scope["ignored_scope_blocks"], [str(self.sdir / "brief_r2.md")])
        self.assertIn("brief_r2.md：", out.getvalue())
        self.assertIn("不生效", out.getvalue())
        self.scope("**")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.gate(sha)[0], 0)
        self.assertIn("不生效", out.getvalue())

    def test_screenshots_must_stay_inside_the_stage_folder(self) -> None:
        self.scope("**")
        sha = self.commit({"a.ts": "x"})
        self.run_cli("mark-user-visible", "--stage", "s1")
        outside = Path(self.tmp.name) / "outside.png"
        outside.write_bytes(b"not a screenshot")
        (self.sdir / "link.png").symlink_to(outside)
        for shot in (str(outside), os.path.relpath(outside, self.sdir), "link.png",
                     str(self.sdir / "shots" / "home.png"), "shots/../shots/home.png"):
            self.accept(served_commit=sha, screenshots=[shot])
            code, res = self.gate(sha)
            self.assertEqual((shot, code), (shot, 1))
            self.assertIn("is not inside", self.check(res, "user_visible_acceptance")["missing"][0])
        self.accept(served_commit=sha)
        self.assertEqual(self.gate(sha)[0], 0)


class StageClose(Base):
    def setUp(self) -> None:
        super().setUp()
        self.report = self.repo.stage_dir("s1") / "r.md"
        self.report.write_text("ok\nIMPL DONE\n")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n")

    def gate(self) -> None:
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE",
                                      "--commit", self.head_sha()), 0)

    def close(self, *extra: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "close.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("stage-close", "--stage", "s1", "--output", str(out), *extra)
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def set_worker(self, wid: str, **fields: object) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"][wid].update(fields)
            self.repo.save_members(m)

    def snapshot(self) -> dict:
        return {p.name: p.read_bytes() for p in (self.repo.members, self.repo.state, self.repo.board) if p.exists()}

    def test_live_workers_block_and_nothing_is_written(self) -> None:
        self.add_worker("w1")
        self.add_worker("w2")
        self.set_worker("w2", status="ready")
        self.gate()
        before = self.snapshot()
        code, res = self.close("--owner-ack", "close anyway")
        self.assertEqual((code, res["error_code"], res["live_workers"]), (1, "STAGE_NOT_CLOSABLE", ["w1", "w2"]))
        self.assertFalse(self.repo.archive_dir("s1").exists())
        self.assertEqual(self.snapshot(), before)

    def test_objection_and_pending_ack_block_even_with_owner_ack(self) -> None:
        self.add_worker("w1")
        self.set_worker("w1", status="closed")
        oseq = post_message(self.repo, "w1", ["router"], "objection", "不同意", stage="s1", push=False)["post"]["seq"]
        before = self.snapshot()
        self.assertEqual(self.close("--owner-ack", "close")[0], 1)
        self.assertEqual(self.snapshot(), before)
        post_message(self.repo, "router", ["w1"], "answer", "已核對", reply_to=oseq, push=False)
        rseq = post_message(self.repo, "router", ["w1"], "ruling", "駁回", stage="s1", push=False)["post"]["seq"]
        code, res = self.close("--owner-ack", "close")
        self.assertEqual((code, res["pending_ruling_acks"]), (1, [{"ruling_seq": rseq, "worker_id": "w1"}]))
        self.assertFalse(self.repo.archive_dir("s1").exists())
        post_message(self.repo, "router", ["w1"], "ruling", "Owner 已裁定", reply_to=rseq, owner_ack="ok", push=False)
        self.assertEqual(self.close("--owner-ack", "close")[0], 0)

    def test_gate_must_pass_unless_owner_ack_or_stopped(self) -> None:
        self.assertEqual(self.close()[0], 1)  # no gate yet
        self.report.write_text("no marker\n")
        self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE",
                     "--commit", self.head_sha())
        self.assertEqual(self.close()[0], 1)  # failed gate
        self.assertFalse(self.repo.archive_dir("s1").exists())
        self.assertEqual(self.close("--owner-ack", "Owner 接受未過的 gate")[0], 0)
        self.assertEqual(json.loads((self.repo.archive_dir("s1") / "stage.json").read_text(encoding="utf-8"))["closed"]["owner_ack"], "Owner 接受未過的 gate")
        # A halted stage requires a non-empty --owner-ack to close (SPEC-01).
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        for _ in range(3):
            self.run_cli("reset-stage", "--stage", "s2", "--reason", "gap")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s2"), 1)
        self.assertEqual(self.run_cli("stage-close", "--stage", "s2", "--owner-ack", "   "), 1)
        self.assertEqual(self.run_cli("stage-close", "--stage", "s2", "--owner-ack", "Owner 裁定結束"), 0)

    def test_close_moves_only_this_stage_and_keeps_board(self) -> None:
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm")
        self.run_cli("set-role", "--stage", "s2", "--role", "impl", "--kind", "write", "--confirm")
        self.add_worker("w1")
        self.set_worker("w1", status="closed")
        self.add_worker("w2")
        self.set_worker("w2", stage="s2")
        post_message(self.repo, "w1", ["router"], "note", "hi", push=False)
        with self.repo.lock():
            st = self.repo.load_state()
            st["active_stage"] = "s1"
            self.repo.save_state(st)
        self.gate()
        board_bytes = self.repo.board.read_bytes()
        self.assertEqual(self.close()[0], 0)
        adir = self.repo.archive_dir("s1")
        rec = json.loads((adir / "stage.json").read_text(encoding="utf-8"))
        self.assertEqual((rec["stage"], rec["last_gate"]["pass"], sorted(rec["roles"])), ("s1", True, ["impl"]))
        self.assertEqual((list(rec["closed"]["workers"]), rec["closed"]["owner_ack"]), (["w1"], None))
        self.assertIn("at", rec["closed"])
        self.assertEqual(sorted(p.name for p in adir.iterdir()), ["files", "stage.json"])
        self.assertTrue((adir / "files" / "brief.md").is_file())
        self.assertFalse(self.repo.stage_dir("s1").exists())
        state, members = self.repo.load_state(), self.repo.load_members()
        self.assertEqual((list(state["stages"]), state["active_stage"]), (["s2"], None))
        self.assertIn("impl", state["stages"]["s2"]["roles"])
        self.assertEqual(list(members["workers"]), ["w2"])
        self.assertEqual(self.repo.board.read_bytes(), board_bytes)
        # board drops the stage and lists it under --all.
        out = Path(self.tmp.name) / "b.json"
        self.run_cli("board", "--all", "--output", str(out))
        b = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([r["stage"] for r in b["stages"]], ["s2"])
        self.assertEqual([a["stage"] for a in b["archived"]], ["s1"])
        # Closed for good: no new posts, no dispatch; a rerun just reports it.
        self.assertEqual(self.run_cli("post", "--as", "router", "--to", "w2", "--stage", "s1", "--text", "x", "--no-push"), 1)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run"), 1)
        code, res = self.close()
        self.assertEqual((code, res["already_archived"]), (0, True))
        self.assertEqual(self.repo.board.read_bytes(), board_bytes)

    def test_stage_new_refuses_archived_name(self) -> None:
        self.gate()
        self.assertEqual(self.close()[0], 0)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--force"), 1)
        self.assertNotIn("s1", self.repo.load_state()["stages"])
        self.assertFalse(self.repo.stage_dir("s1").exists())


class Crash(Exception):
    pass


class StageCloseInterrupted(Base):
    """Crash stage-close before each of its store writes; the decision is the first, so k=1 leaves s1 open."""

    def setUp(self) -> None:
        super().setUp()
        self.fixture()

    def fixture(self) -> None:
        """s1 ready to close (closed worker w1, an s1 post, report and logs, gate PASS); s2 open with active w2;
        active_stage = s1."""
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        for s in ("s1", "s2"):
            self.run_cli("set-role", "--stage", s, "--role", "impl", "--kind", "write", "--ade", "native", "--confirm")
        self.add_worker("w1")
        self.add_worker("w2")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w1"]["status"] = "closed"
            m["workers"]["w2"]["stage"] = "s2"
            self.repo.save_members(m)
        self.s1_post = post_message(self.repo, "w1", ["router"], "note", "hi", push=False)["post"]["seq"]
        sdir = self.repo.stage_dir("s1")
        self.report = sdir / "r.md"
        self.report.write_text("ok\nIMPL DONE\n")
        (sdir / "logs" / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.gate(), 0)
        with self.repo.lock():
            st = self.repo.load_state()
            st["active_stage"] = "s1"
            self.repo.save_state(st)
        self.files = sorted(p.relative_to(sdir).as_posix() for p in sdir.rglob("*") if p.is_file())
        self.board_bytes = self.repo.board.read_bytes()
        # What archive/s1/stage.json must hold, minus closed.at: the entry as it stood, plus the closed workers.
        self.expected = {**self.repo.load_state()["stages"]["s1"],
                         "closed": {"owner_ack": None, "workers": {"w1": self.repo.load_members()["workers"]["w1"]}}}

    def fresh(self) -> None:
        self.tearDown()
        self.setUp()

    def gate(self, *extra: str) -> int:
        return self.run_cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE",
                            "--commit", self.head_sha(), *extra)

    def cli(self, *argv: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "out.json"
        out.unlink(missing_ok=True)
        code = self.run_cli(*argv, "--output", str(out))
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    @contextlib.contextmanager
    def crash_at(self, k: int | None, ops: list[str] | None = None) -> Iterator[None]:
        """Raise before the k-th rename/replace inside the store; writes elsewhere (the --output file) do not count."""
        real_replace, real_rename, n = os.replace, os.rename, [0]
        store = self.repo.dir.resolve()

        def tick(op: str, dst: object) -> None:
            if not Path(dst).resolve().is_relative_to(store):
                return
            n[0] += 1
            if ops is not None:
                ops.append(f"{op} {Path(dst).resolve().relative_to(store).as_posix()}")
            if n[0] == k:
                raise Crash(f"before write #{k}")

        def replace(src: object, dst: object, *a: object, **kw: object) -> None:
            tick("replace", dst)
            real_replace(src, dst, *a, **kw)

        def rename(src: object, dst: object, *a: object, **kw: object) -> None:
            tick("rename", dst)
            real_rename(src, dst, *a, **kw)

        with mock.patch("os.replace", replace), mock.patch("os.rename", rename):
            yield

    def close(self, *extra: str, k: int | None = None) -> tuple[int, dict]:
        with self.crash_at(k):
            return self.cli("stage-close", "--stage", "s1", *extra)

    def snapshot(self) -> dict:
        return {p.name: p.read_bytes() for p in (self.repo.members, self.repo.state, self.repo.board) if p.exists()}

    def final(self) -> dict:
        st, adir = self.repo.load_state(), self.repo.archive_dir("s1")
        rec = json.loads((adir / "stage.json").read_text(encoding="utf-8")) if (adir / "stage.json").is_file() else None
        if rec:
            rec["closed"].pop("at")
        files = adir / "files"
        return {"stages": sorted(st["stages"]), "active_stage": st["active_stage"],
                "workers": sorted(self.repo.load_members()["workers"]), "archived_as_expected": rec == self.expected,
                "files": sorted(p.relative_to(files).as_posix() for p in files.rglob("*") if p.is_file()) if files.exists() else None,
                "stages/s1": self.repo.stage_dir("s1").exists()}

    def write_points(self) -> list[str]:
        ops: list[str] = []
        with self.crash_at(None, ops):
            self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        self.reference = self.final()
        return ops

    def test_write_points_are_the_decision_then_the_tidy_steps(self) -> None:
        self.assertEqual(self.write_points(), ["replace state.json", "replace members.json", "rename archive/s1/files",
                                               "replace archive/s1/stage.json", "replace state.json"])
        self.assertTrue(self.reference["archived_as_expected"])
        self.assertEqual((self.reference["stages"], self.reference["active_stage"], self.reference["workers"]),
                         (["s2"], None, ["w2"]))
        self.assertEqual((self.reference["files"], self.reference["stages/s1"]), (self.files, False))

    def test_each_crash_point_refuses_writers_after_the_decision_and_the_rerun_converges(self) -> None:
        for k in range(1, len(self.write_points()) + 1):
            self.fresh()
            with self.subTest(k=k):
                self.assertEqual(self.close(k=k)[0], 1)
                if k > 1:
                    self.assertDecidedAndSealed()
                board = self.repo.board.read_bytes()
                self.assertEqual(self.close()[0], 0)
                self.assertEqual(self.final(), self.reference)
                self.assertEqual(self.repo.board.read_bytes(), board)  # stage-close never writes the board

    def assertDecidedAndSealed(self) -> None:
        rec = self.repo.load_state()["stages"]["s1"]
        self.assertEqual(sorted(rec["closed"]["workers"]), ["w1"])
        # P6: the decision cleared active_stage in the same write.
        self.assertIsNone(self.repo.load_state()["active_stage"])
        ruling = Path(self.tmp.name) / "ruling.md"
        ruling.write_text("r")
        before = self.snapshot()
        for argv in (("set-role", "--stage", "s1", "--role", "late", "--kind", "write", "--confirm"),
                     ("dispatch", "--stage", "s1", "--role", "impl"),
                     ("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE"),
                     ("next-round", "--stage", "s1", "--ruling", str(ruling)),
                     ("reset-stage", "--stage", "s1", "--reason", "gap")):
            code, res = self.cli(*argv)
            self.assertEqual((argv[0], code, res.get("error_code")), (argv[0], 1, "STAGE_CLOSED"))
        # stage-new on the name, a post to the stage, a reply to its old post (P2), and its closed worker (P10).
        for argv in (("stage-new", "--stage", "s1", "--goal", "g", "--base", "HEAD", "--force"),
                     ("post", "--as", "router", "--to", "w2", "--stage", "s1", "--text", "x", "--no-push"),
                     ("post", "--as", "router", "--to", "w2", "--reply-to", str(self.s1_post), "--text", "x", "--no-push"),
                     ("post", "--as", "w1", "--to", "router", "--text", "late", "--no-push")):
            self.assertEqual((argv[0], self.run_cli(*argv)), (argv[0], 1))
        self.assertEqual(self.snapshot(), before)
        # P6: a watcher post carries no stage and now resolves to none instead of the closed stage.
        res = post_message(self.repo, "watch", ["router"], "alert", "巡檢警報：w2", push=False)
        self.assertIsNone(res["post"].get("stage"))

    def test_two_crashes_in_a_row_still_converge(self) -> None:
        points = self.write_points()
        for k1 in range(1, len(points) + 1):
            for k2 in range(1, len(points) + 1):
                self.fresh()
                with self.subTest(k1=k1, k2=k2):
                    self.close(k=k1)
                    self.close(k=k2)
                    self.assertEqual(self.close()[0], 0)
                    self.assertEqual(self.final(), self.reference)
                    self.assertEqual(self.repo.board.read_bytes(), self.board_bytes)

    def test_a_close_during_the_dispatch_launch_keeps_the_worker_off_the_stage(self) -> None:
        # Gap #9: dispatch reserves an in-flight slot and clears last_gate before launch,
        # so a normal stage-close during launch is rejected (STAGE_NOT_CLOSABLE).
        # If the stage is nevertheless closed mid-launch, dispatch still refuses with STAGE_CLOSED
        # and keeps the worker off the stage while releasing its reservation.
        cls = type(get_adaptor("native"))
        real = cls.launch
        close_rc: list[int] = []

        def launch(adaptor: object, req: LaunchRequest) -> object:
            close_rc.append(self.run_cli("stage-close", "--stage", "s1"))
            with self.repo.lock():
                st = self.repo.load_state()
                st["stages"]["s1"]["closed"] = {"at": "2026-01-01T00:00:00Z", "owner_ack": "forced", "workers": {}}
                self.repo.save_state(st)
            return real(adaptor, req)

        with mock.patch.object(cls, "launch", launch):
            code, res = self.cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "late")
        self.assertEqual(close_rc, [1])
        self.assertEqual((code, res.get("error_code")), (1, "STAGE_CLOSED"))
        self.assertNotIn("late", self.repo.load_members()["workers"])
        st = self.repo.load_state()["stages"]["s1"]
        self.assertNotIn("pending_dispatches", st)
        self.assertEqual(st.get("dispatch_seq"), 1)
        self.assertEqual(self.repo.board.read_bytes(), self.board_bytes)

    def test_stage_new_force_works_before_the_decision(self) -> None:
        # N2: k=1 crashed before the decision, so nothing was written and s1 is still open.
        self.assertEqual(self.close(k=1)[0], 1)
        self.assertFalse(self.repo.archive_dir("s1").exists())
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "again", "--base", "HEAD", "--force"), 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["goal"], "again")

    def test_rerun_keeps_the_first_owner_ack(self) -> None:
        # N3: the decision is final; a different --owner-ack on the rerun is ignored and said so.
        for k in (2, 5):
            self.fresh()
            with self.subTest(k=k):
                with self.repo.lock():
                    st = self.repo.load_state()
                    st["stages"]["s1"].pop("last_gate")
                    self.repo.save_state(st)
                self.assertEqual(self.close("--owner-ack", "a1", k=k)[0], 1)
                code, res = self.close("--owner-ack", "a2")
                self.assertEqual((code, res["owner_ack"]), (0, "a1"))
                self.assertIn("--owner-ack ignored", res["notes"][0])
                rec = json.loads((self.repo.archive_dir("s1") / "stage.json").read_text(encoding="utf-8"))
                self.assertEqual(rec["closed"]["owner_ack"], "a1")

    def test_after_the_close_a_rerun_reports_archived_and_the_stage_takes_no_posts(self) -> None:
        self.assertEqual(self.close()[0], 0)
        code, res = self.close()
        self.assertEqual((code, res["already_archived"]), (0, True))
        for argv in (("post", "--as", "w1", "--to", "router", "--text", "late", "--no-push"),
                     ("post", "--as", "router", "--to", "w2", "--reply-to", str(self.s1_post), "--text", "x", "--no-push")):
            self.assertEqual(self.run_cli(*argv), 1)
        self.assertEqual(self.repo.board.read_bytes(), self.board_bytes)
        self.assertEqual(self.run_cli("post", "--as", "router", "--to", "w2", "--text", "x", "--no-push"), 0)

    def test_junk_in_archive_files_stops_at_closed_until_cleared(self) -> None:
        # N5: the rename target is not empty, so the tidy fails after the decision; nothing is lost.
        junk = self.repo.archive_dir("s1") / "files" / "x"
        junk.parent.mkdir(parents=True)
        junk.write_text("junk")
        self.assertEqual(self.close()[0], 1)
        self.assertTrue(self.repo.load_state()["stages"]["s1"]["closed"])
        self.assertTrue(self.repo.stage_dir("s1").is_dir())
        code, b = self.cli("board", "--all")
        self.assertEqual(([r["stage"] for r in b["stages"]], [(a["stage"], a["tidied"]) for a in b["archived"]]),
                         (["s2"], [("s1", False)]))
        junk.unlink()
        self.assertEqual(self.close()[0], 0)
        code, b = self.cli("board", "--all")
        self.assertEqual([(a["stage"], a["tidied"]) for a in b["archived"]], [("s1", True)])
        self.assertEqual(self.final()["files"], self.files)

    def test_junk_in_archive_leaves_an_open_stage_alone(self) -> None:
        # P12: archive/<s>/ only means "taken" once the state entry is gone.
        adir = self.repo.archive_dir("s1")
        adir.mkdir(parents=True)
        (adir / "notes.txt").write_text("junk")
        (adir / "stage.json").write_text("{not json")
        self.assertEqual([r["stage"] for r in self.cli("board", "--all")[1]["stages"]], ["s1", "s2"])
        for argv in (("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE"),
                     ("set-role", "--stage", "s1", "--role", "impl", "--model", "m2"),
                     ("dispatch", "--stage", "s1", "--role", "impl", "--name", "late"),
                     ("close-worker", "--worker", "late", "--skip-backend"),
                     ("stage-new", "--stage", "s1", "--goal", "g", "--base", "HEAD", "--force")):
            self.assertEqual((argv[0], self.cli(*argv)[0]), (argv[0], 0))
        self.assertEqual(self.gate(), 0)  # stage-new --force voided the earlier pass
        self.assertEqual(self.close()[0], 0)
        self.assertEqual(json.loads((adir / "stage.json").read_text(encoding="utf-8"))["stage"], "s1")

    def test_an_explicit_open_stage_does_not_let_the_closed_stage_post(self) -> None:
        # Decision written, members not yet tidied: w1 is still listed but belongs to the closed s1.
        self.assertEqual(self.close(k=2)[0], 1)
        before = self.snapshot()
        for argv in (("post", "--as", "w1", "--to", "router", "--stage", "s2", "--text", "late", "--no-push"),
                     ("post", "--as", "router", "--to", "w2", "--stage", "s2", "--reply-to", str(self.s1_post),
                      "--text", "x", "--no-push")):
            self.assertEqual((argv[2], self.run_cli(*argv)), (argv[2], 1))
        self.assertEqual(self.snapshot(), before)

    def test_a_close_during_the_push_does_not_fail_the_post(self) -> None:
        # s2's w2 posts to s1's w1; s1 is closed and archived (w1 removed) while the notice is being pushed.
        def notify(*_: object, **__: object) -> dict:
            self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
            return {"sent": True}

        with mock.patch("sa.board.notify", notify):
            self.assertEqual(self.run_cli("post", "--as", "w2", "--to", "w1", "--text", "x"), 0)
        self.assertEqual([p["from"] for p in self.repo.read_board()], ["w1", "w2"])
        self.assertNotIn("w1", self.repo.load_members()["workers"])

    def test_output_inside_the_store_is_refused_before_any_write(self) -> None:
        before = self.snapshot()
        for argv in (("stage-close", "--stage", "s1", "--output", str(self.repo.state)),
                     ("post", "--as", "router", "--to", "w2", "--text", "x", "--no-push",
                      "--output", str(self.repo.dir / "out.json"))):
            self.assertEqual((argv[0], self.run_cli(*argv)), (argv[0], 1))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(stage_phase(self.repo, self.repo.load_state(), "s1"), "open")
        self.assertFalse(self.repo.archive_dir("s1").exists())
        self.assertFalse((self.repo.dir / "out.json").exists())

    def test_verify_gate_on_a_missing_or_archived_stage_is_not_found(self) -> None:
        # The report and logs live outside the stage folder, so every gate check would otherwise pass.
        report, logs = Path(self.tmp.name) / "r.md", Path(self.tmp.name) / "logs"
        report.write_text("ok\nIMPL DONE\n")
        logs.mkdir()
        (logs / "test.log").write_text("ok\nexit=0\n")
        self.assertEqual(self.close()[0], 0)
        before = self.snapshot()
        for stage in ("nope", "s1"):
            code, res = self.cli("verify-gate", "--stage", stage, "--report", str(report), "--marker", "IMPL DONE",
                                 "--logs-dir", str(logs))
            self.assertEqual((stage, code, res), (stage, 1, {}))
        self.assertEqual(self.snapshot(), before)

    def test_output_inside_the_store_is_refused_and_leaves_the_file_unchanged(self) -> None:
        # P13: --output follows symlinks into the store and is refused there; outside it is written.
        self.assertEqual(self.close()[0], 0)
        archived = self.repo.archive_dir("s1") / "stage.json"
        link = Path(self.tmp.name) / "link"
        link.symlink_to(self.repo.dir, target_is_directory=True)
        for path in (archived, self.repo.state, self.repo.members, self.repo.board, link / "state.json"):
            with self.subTest(path=path.name):
                before = path.read_bytes()
                self.assertEqual(self.run_cli("board", "--output", str(path)), 1)
                self.assertEqual(path.read_bytes(), before)
        outside = Path(self.tmp.name) / "board.json"
        self.assertEqual(self.run_cli("board", "--output", str(outside)), 0)
        self.assertIn("stages", json.loads(outside.read_text(encoding="utf-8")))


class CodexSandbox(Base):
    """codex's Windows sandbox is another user: git refuses repos it does not own."""

    def test_home_is_found_without_running_git(self) -> None:
        with mock.patch("sa.store.run_cmd", side_effect=AssertionError("git called")):
            self.assertEqual(default_home(), next(p for p in SCRIPT.parents if (p / ".git").exists()))

    def test_origin_is_read_with_the_project_marked_safe(self) -> None:
        with mock.patch("sa.store.run_cmd", return_value=ok("git@github.com:own/demo.git\n")) as run:
            self.assertEqual(repo_key(self.proj), "own-demo")
        self.assertEqual(run.call_args.args[0][1:3], ["-c", f"safe.directory={self.proj.as_posix()}"])


class StartupDialogs(unittest.TestCase):
    def test_mcp_and_hook_trust_screens_are_interactive(self) -> None:
        for lines in (["  New MCP server found in this project: noop", "  Enter to confirm · Esc to reject"],
                      ["  Hooks need review", "  1 hook is new or changed.", "› 1. Review hooks"]):
            with self.subTest(lines=lines[0]):
                self.assertEqual((detect_interactive_block(lines) or {}).get("pattern"), "trust_or_auth")


class OrcaWatcher(Base):
    def setUp(self) -> None:
        super().setUp()
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"].update(ade="orca", ref="term_router")
            self.repo.save_members(m)

    def test_handle_is_recorded_and_a_live_one_is_reused(self) -> None:
        created = ok(json.dumps({"ok": True, "result": {"terminal": {"handle": "term_w"}}}))
        with mock.patch("sa.ade.run_cmd", return_value=created) as run, \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.bin", return_value=None):
            self.assertEqual(ensure_watcher(self.repo)["name"], "term_w")
            with mock.patch("sa.adaptors.orca_adaptor.OrcaAdaptor.terminal_live", return_value=True):
                self.assertEqual(ensure_watcher(self.repo)["reason"], "already running")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.repo.load_members()["watcher"]["ref"], "term_w")
        # The Coordinator's handle is never lent to the watcher: it sends as its own terminal.
        self.assertNotIn("term_router", " ".join(run.call_args.args[0]))

    def test_leftover_hc_watcher_is_stopped(self) -> None:
        created = ok(json.dumps({"ok": True, "result": {"terminal": {"handle": "term_w"}}}))
        with mock.patch("sa.ade.run_cmd", return_value=created), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.bin", return_value="hc"), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.is_live", return_value=True), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.stop") as stop:
            self.assertTrue(ensure_watcher(self.repo)["started"])
        stop.assert_called_once_with(watcher_name(self.repo))

    def test_create_failure_is_reported_not_hidden(self) -> None:
        failed = {"ok": False, "returncode": 1, "stdout": "", "stderr": "runtime_unavailable"}
        with mock.patch("sa.ade.run_cmd", return_value=failed), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.bin", return_value=None):
            res = ensure_watcher(self.repo)
        self.assertFalse(res["started"])
        self.assertIn("runtime_unavailable", res["reason"])
        self.assertNotIn("watcher", self.repo.load_members())


class Overview(Base):
    def setUp(self) -> None:
        super().setUp()
        (self.home / "repos.local.md").write_text(
            f"- Demo (說明: 含冒號) [關鍵字: a, b] [remote: git@github.com:own/demo.git]: {self.proj}\n"
            f"- NoRemote (說明) [關鍵字: c]: {self.proj}-other\n", encoding="utf-8")

    def git(self, argv: list[str], **_: object) -> dict:
        self.assertEqual(argv[:2], ["git", "-C"])
        if argv[3:] == ["status", "-sb"]:
            return ok("## feat/x...origin/feat/x [ahead 2]\n M a\n")
        self.assertEqual(argv[3:], ["worktree", "list"])
        return ok("/a 111 [main]\n/b 222 [feat/x]\n")

    def row(self) -> dict:
        with mock.patch("sa.overview.run_cmd", side_effect=self.git):
            projects = collect(self.home)["projects"]
        self.assertEqual(len(projects), 1)
        return projects[0]

    def edit_stage(self, **fields: object) -> None:
        with self.repo.lock():
            state = self.repo.load_state()
            state["stages"]["s1"].update(fields)
            self.repo.save_state(state)

    def edit_worker(self, **fields: object) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w1"].update(fields)
            self.repo.save_members(m)

    def test_repos_local_entries_map_to_store_keys(self) -> None:
        index, warnings = repo_index(self.home)
        self.assertEqual(warnings, [])
        self.assertEqual(index["own-demo"], {"name": "Demo", "path": str(self.proj)})
        self.assertEqual(index["proj-other"]["name"], "NoRemote")

    def test_malformed_repos_local_lines_are_reported(self) -> None:
        (self.home / "repos.local.md").write_text(
            "# 註解\n\n@repos.local/billing.md\n"
            "- good (說明) [關鍵字: a]: /srv/good\n"
            "nodash (說明) [關鍵字: a]: /srv/x\n"
            "- nospace(說明) [關鍵字: a]: /srv/x\n"
            "- notag (說明): /srv/x\n", encoding="utf-8")
        index, warnings = repo_index(self.home)
        self.assertEqual(list(index), ["good"])
        self.assertEqual([w.split(" 行")[0].split()[-1] for w in warnings], ["5", "6", "7"])
        with mock.patch("sa.overview.run_cmd", side_effect=self.git), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["overview"]), 0)
        self.assertIn("第 5 行格式不符", out.getvalue())

    def test_repos_local_tags_are_checked(self) -> None:
        entry = self.home / "a b 索引.md"
        entry.write_text("", encoding="utf-8")
        (self.home / "repos.local.md").write_text(
            f"- good (說明) [remote: https://h/o/good.git] [docs: {entry}] [reference: {self.home}] [reference: refs]: /srv/good\n"
            f"- refs (說明) [reference]: {self.home}\n"
            "- typo (說明) [doc: /srv/x]: /srv/typo\n"
            "- gone (說明) [docs: /nonexistent/索引.md] [reference: good]: /srv/gone\n"
            "- empty (說明) [docs]: /srv/empty\n"
            "- lost (說明) [reference]: /srv/lost\n", encoding="utf-8")
        index, warnings = repo_index(self.home)
        self.assertEqual({e["name"]: e["path"] for e in index.values()},
                         {"refs": str(self.home)} | {n: f"/srv/{n}" for n in ("good", "typo", "gone", "empty", "lost")})
        self.assertEqual(len(warnings), 5)
        for warning, parts in zip(warnings, (("第 3 行", "不認得的標籤", "doc: /srv/x"), ("第 4 行", "docs 路徑不存在"),
                                             ("第 4 行", "沒有同名的 [reference] 條目：good"), ("第 5 行", "docs 沒有寫路徑"),
                                             ("第 6 行", "reference 路徑不存在：/srv/lost"))):
            for part in parts:
                self.assertIn(part, warning)

    def test_row_fields_and_idle(self) -> None:
        r = self.row()
        self.assertEqual((r["name"], r["branch"], r["worktrees"], r["stage"], r["round"], r["active_workers"], r["light"]),
                         ("Demo", "feat/x", 2, "s1", 1, 0, "idle"))
        line = format_row(r)
        self.assertNotIn("\n", line)
        for part in ("Demo", "feat/x wt=2", "s1 r1", "active=0", "閒置"):
            self.assertIn(part, line)

    def test_lights_follow_stage_and_worker_state(self) -> None:
        self.add_worker("w1")
        self.assertEqual((self.row()["light"], self.row()["active_workers"]), ("running", 1))
        self.edit_worker(alert_count=1)
        self.assertEqual(self.row()["light"], "stuck")
        self.edit_worker(alert_count=0, status="ready")
        r = self.row()
        self.assertEqual((r["light"], r["active_workers"]), ("review", 0))
        self.assertIn("待驗收", format_row(r))
        # One worker still running keeps the stage at running, whatever the others have reported.
        self.add_worker("w2")
        self.assertEqual(self.row()["light"], "running")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w2"]["status"] = "closed"
            self.repo.save_members(m)
        self.assertEqual(self.row()["light"], "review")
        self.edit_stage(last_gate={"pass": True, "round": 1, "attempt": 1, "commit": "abc1234", "at": "2026-02-01T00:00:00Z"})
        self.assertEqual(self.row()["light"], "merge")
        self.edit_stage(status="round_limit")
        self.assertEqual(self.row()["light"], "stuck")
        self.edit_stage(status="halted:owner_required")
        self.assertEqual(self.row()["light"], "owner")

    def test_escalated_objection_waits_for_the_owner(self) -> None:
        for wid in ("w1", "w2"):
            self.add_worker(wid)
        ruling = post_message(self.repo, "router", ["w1", "w2"], "ruling", "r", push=False)["post"]["seq"]
        for wid in ("w1", "w2"):
            post_message(self.repo, wid, ["router"], "objection", "no", reply_to=ruling, push=False)
        self.assertEqual(self.row()["light"], "owner")

    def test_the_most_urgent_stage_is_shown(self) -> None:
        self.edit_stage(status="round_limit")
        self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD")
        r = self.row()
        self.assertEqual((r["stage"], r["light"], len(r["open_stages"])), ("s1", "stuck", 2))
        self.assertIn("(+1)", format_row(r))

    def test_unreadable_store_is_reported_in_its_own_row(self) -> None:
        self.repo.board.write_text('{"seq": 1', encoding="utf-8")
        self.assertIn("讀取失敗", format_row(self.row()))

    def test_unlisted_project_uses_the_configured_root(self) -> None:
        (self.home / "repos.local.md").unlink()
        r = self.row()
        self.assertEqual((r["name"], r["path"]), ("own-demo", str(self.proj.resolve())))

    def test_cli_needs_no_project_and_writes_json(self) -> None:
        out = Path(self.tmp.name) / "overview.json"
        with mock.patch("sa.overview.run_cmd", side_effect=self.git):
            self.assertEqual(main(["overview", "--json", "--output", str(out)]), 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["projects"][0]["key"], "own-demo")


    def test_ask_stops_waiting_once_answered_reported_or_closed(self) -> None:
        def post(seq: int, frm: str, kind: str, reply_to: int | None = None) -> dict:
            return {"seq": seq, "from": frm, "kind": kind, "text": "?", "stage": "s1", "attempt": 1, "reply_to": reply_to}

        ask, live, closed = post(1, "w1", "ask"), [{"id": "w1", "status": "active"}], [{"id": "w1", "status": "closed"}]
        for name, workers, later, waiting in [
            ("no reply", live, [], True),
            ("answered", live, [post(2, "router", "answer", 1)], False),
            ("answered through the worker's later post", live, [post(2, "w1", "note"), post(3, "router", "answer", 2)], False),
            ("answer to another worker", live, [post(2, "w2", "note"), post(3, "router", "answer", 2)], True),
            ("answer to the worker's earlier post", live, [post(3, "router", "answer", 0)], True),
            ("broadcast ruling", live, [post(2, "router", "ruling")], True),
            ("worker reported", live, [post(2, "w1", "done")], False),
            ("worker closed", closed, [], False),
        ]:
            with self.subTest(name):
                found = unresolved_asks([post(0, "w1", "note"), ask, *later], "s1", 1, workers)
                self.assertEqual([a["seq"] for a in found], [1] if waiting else [])

    def test_unresolved_worker_ask_triggers_owner_light_and_next_summary(self) -> None:
        self.add_worker("w1")
        ask_seq = post_message(self.repo, "w1", ["router"], "ask", "RP ID 要用 localhost 還是讀設定檔？", push=False)["post"]["seq"]
        r = self.row()
        self.assertEqual(r["light"], "owner")
        self.assertEqual(r["router_unread"], 1)
        self.assertIn(f"問#{ask_seq}", r["next"])
        line = format_row(r)
        self.assertIn("unread=1", line)
        self.assertIn(f"問#{ask_seq}", line)
        # Answering the ask clears the owner block.
        post_message(self.repo, "router", ["w1"], "answer", "讀設定檔", reply_to=ask_seq, push=False)
        r2 = self.row()
        self.assertEqual(r2["light"], "running")

    def test_detail_flag_expands_all_open_stages_goals_and_rulings(self) -> None:
        self.edit_stage(goal="實作 Passkey 登入")
        post_message(self.repo, "router", ["all"], "ruling", "改用 rotation refresh token", push=False)
        self.run_cli("stage-new", "--stage", "s2", "--goal", "補齊單元測試覆蓋率", "--base", "HEAD")
        with mock.patch("sa.overview.run_cmd", side_effect=self.git):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["overview", "--detail"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("實作 Passkey 登入", out)
        self.assertIn("補齊單元測試覆蓋率", out)
        self.assertIn("改用 rotation refresh token", out)

    def test_idle_age_is_computed_from_updated_at(self) -> None:
        r = self.row()
        self.assertIn("idle_age", r)
        self.assertTrue(r["idle_age"])


class InitGuard(Base):
    def test_live_router_conflict_blocks_until_takeover_or_offline(self) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"] = {"ade": "hc", "ref": "term-A1", "last_read_seq": 0, "last_notified_seq": 0,
                           "last_alerted_seq": 0, "attached_at": "2026-12-12T10:00:00Z"}
            self.repo.save_members(m)
        out_path = Path(self.tmp.name) / "init_conflict.json"
        with mock.patch("sa.commands.detect_router", return_value={"ade": "hc", "ref": "term-B2"}), \
             mock.patch("sa.commands.is_router_live", return_value=True):
            rc = main(["init", "--project", str(self.proj), "--output", str(out_path)])
        self.assertEqual(rc, 2)
        payload = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["error_code"], "ROUTER_CONFLICT")
        self.assertEqual(self.repo.load_members()["router"]["ref"], "term-A1")

        # --takeover overrides a live router.
        with mock.patch("sa.commands.detect_router", return_value={"ade": "hc", "ref": "term-B2"}), \
             mock.patch("sa.commands.is_router_live", return_value=True):
            rc2 = main(["init", "--project", str(self.proj), "--takeover"])
        self.assertEqual(rc2, 0)
        self.assertEqual(self.repo.load_members()["router"]["ref"], "term-B2")

        # If the previous router is offline (e.g. after reboot), init takes over without --takeover.
        with mock.patch("sa.commands.detect_router", return_value={"ade": "hc", "ref": "term-C3"}), \
             mock.patch("sa.commands.is_router_live", return_value=False):
            rc3 = main(["init", "--project", str(self.proj)])
        self.assertEqual(rc3, 0)
        self.assertEqual(self.repo.load_members()["router"]["ref"], "term-C3")

if __name__ == "__main__":
    unittest.main()
