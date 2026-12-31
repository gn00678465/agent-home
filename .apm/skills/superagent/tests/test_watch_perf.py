"""Unit and concurrency tests for Phase 2 Gap #8 watch performance & lockless parallel probing."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS = TESTS_DIR.parent / "scripts"
for p in (str(SCRIPTS), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sa import watch as sa_watch  # noqa: E402
from sa.board import post_message  # noqa: E402
from sa.screen import probe_result  # noqa: E402
from sa.store import iso_str, parse_iso  # noqa: E402
from test_superagent import Base  # noqa: E402

DEFER_BUSY = {"sent": False, "reason": "target working; left for watch"}
RECORDED_ON_TASK = {"sent": False, "reason": "recordedOnTask"}


class WatchPerfBase(Base):
    def setUp(self) -> None:
        super().setUp()
        self.set_router("hc", "t-test-router")
        # These tests are about notices, so the commands they run come from whoever is recorded.
        caller = mock.patch("sa.ade.detect_router", side_effect=lambda: self.repo.load_members()["router"])
        caller.start()
        self.addCleanup(caller.stop)

    def set_router(self, ade: str, ref: str | None) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["router"] = {"ade": ade, "ref": ref, "last_read_seq": 0, "last_notified_seq": 0}
            self.repo.save_members(m)

    def set_watchdog(self, **updates: object) -> None:
        with self.repo.lock():
            cfg = self.repo.load_config()
            wd = dict(cfg.get("watchdog") or {})
            wd.update(updates)
            cfg["watchdog"] = wd
            self.repo.config.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    def add_worker(self, wid: str, *, ade: str = "hc", marker: str = "IMPL DONE",
                   stage: str = "s1", dispatch_seq: int = 1, round_num: int = 1,
                   attempt: int = 1, now_iso: str = "2026-01-01T00:00:00Z") -> Path:
        report = self.repo.stage_dir(stage) / f"report-{wid}.md"
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"][wid] = {
                "id": wid, "stage": stage, "role": "impl", "kind": "write",
                "round": round_num, "attempt": attempt, "dispatch_seq": dispatch_seq,
                "ade": ade, "cli": "claude", "backend_ref": f"ref-{wid}",
                "report_path": str(report), "expected_marker": marker,
                "watch_logs": [], "status": "active",
                "dispatched_at": now_iso, "last_progress_at": now_iso,
                "last_read_seq": 0, "alert_count": 0,
            }
            self.repo.save_members(m)
        return report

    def watch_args(self, *, loop: bool = False, now: str | None = None, auto_nudge: bool = True) -> argparse.Namespace:
        return argparse.Namespace(
            project=str(self.proj),
            loop=loop,
            now=now,
            auto_nudge=auto_nudge,
            mock_probe=None,
            output=None,
        )


class FastLoopAndDormantTests(WatchPerfBase):
    def test_fast_loop_accelerates_new_board_post_without_heavy_probe(self) -> None:
        self.add_worker("w1")
        with mock.patch("sa.board.notify", return_value=DEFER_BUSY):
            seq = post_message(self.repo, "w1", ["router"], "ask", "需要確認設計")["post"]["seq"]

        state = sa_watch.FastLoopState()
        with mock.patch("sa.watch.probe_worker") as m_probe, \
                mock.patch("sa.watch.notify", return_value={"sent": True}) as m_notify:
            res = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=10.0)

        m_probe.assert_not_called()
        m_notify.assert_called_once()
        self.assertTrue(res["attempted_push"])
        self.assertTrue(res["pushed"])
        self.assertEqual(self.repo.load_members()["router"]["last_notified_seq"], seq)

    def test_fast_loop_accelerates_completion_marker_without_post_and_no_heavy_probe(self) -> None:
        report = self.add_worker("w1", marker="IMPL DONE")
        report.write_text("all tests passed\nIMPL DONE\n", encoding="utf-8")

        state = sa_watch.FastLoopState()
        with mock.patch("sa.watch.probe_worker") as m_probe, \
                mock.patch("sa.board.notify", return_value={"sent": True}) as m_board_notify, \
                mock.patch("sa.watch.notify") as m_watch_notify:
            # Freshly written report (< marker_grace_sec) must NOT race worker's own post --kind done.
            res_early = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=8.0)
            self.assertEqual(res_early["marker_posts"], 0)
            m_board_notify.assert_not_called()

            # Once report mtime is idle past marker_grace_sec (default 30s), fast loop synthesizes done.
            old_ts = time.time() - 35.0
            os.utime(report, (old_ts, old_ts))
            res = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=10.0)
            # Second fast tick and direct duplicate watcher post must NOT post a duplicate done.
            res2 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=12.0)
            dup = post_message(self.repo, "w1", ["router"], "done", "(watch) dup", extra={"by": "watch"}, dry_run=True)

        m_probe.assert_not_called()
        m_board_notify.assert_called_once()
        m_watch_notify.assert_not_called()
        self.assertEqual(res["marker_posts"], 1)
        self.assertEqual(res2["marker_posts"], 0)
        self.assertTrue(dup.get("skipped_duplicate"))
        posts = self.repo.read_board()
        self.assertEqual(len(posts), 1)
        self.assertEqual((posts[0]["from"], posts[0]["kind"]), ("w1", "done"))
        w1 = self.repo.load_members()["workers"]["w1"]
        self.assertEqual(w1["status"], "ready")
        self.assertEqual(w1["done_seq"], posts[0]["seq"])

    def test_defer_busy_and_recorded_on_task_retry_after_cooldown_without_new_posts(self) -> None:
        self.set_watchdog(retry_cooldown_sec=10.0)
        self.add_worker("w1")
        with mock.patch("sa.board.notify", return_value=DEFER_BUSY):
            seq = post_message(self.repo, "w1", ["router"], "ask", "等待確認")["post"]["seq"]

        board_stat_before = (self.repo.board.stat().st_mtime_ns, self.repo.board.stat().st_size)
        state = sa_watch.FastLoopState()
        responses = [DEFER_BUSY, RECORDED_ON_TASK, {"sent": True}]

        with mock.patch("sa.watch.probe_worker") as m_probe, \
                mock.patch("sa.watch.notify", side_effect=responses) as m_notify:
            # First fast tick attempts push -> defer_busy.
            r0 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=100.0)
            self.assertTrue(r0["attempted_push"])
            self.assertFalse(r0["pushed"])
            self.assertEqual(m_notify.call_count, 1)

            # Subsequent fast ticks inside cooldown MUST NOT spam notify.
            for t in (102.0, 104.0, 106.0, 108.0, 109.9):
                r_cool = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=t)
                self.assertFalse(r_cool["attempted_push"])
            self.assertEqual(m_notify.call_count, 1)

            # Board has ZERO new posts (identical mtime & size), yet retry MUST fire once cooldown expires.
            self.assertEqual((self.repo.board.stat().st_mtime_ns, self.repo.board.stat().st_size), board_stat_before)
            r1 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=110.0)
            self.assertTrue(r1["attempted_push"])
            self.assertFalse(r1["pushed"])
            self.assertEqual(m_notify.call_count, 2)

            # Cooldown enforced again after Orca recordedOnTask.
            r_cool2 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=115.0)
            self.assertFalse(r_cool2["attempted_push"])
            self.assertEqual(m_notify.call_count, 2)

            # Retry fires again after cooldown expires and succeeds.
            r2 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=120.5)
            self.assertTrue(r2["attempted_push"])
            self.assertTrue(r2["pushed"])
            self.assertEqual(m_notify.call_count, 3)

            # Backlog is now delivered; later ticks do not call notify.
            r3 = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=135.0)
            self.assertFalse(r3["attempted_push"])
            self.assertEqual(m_notify.call_count, 3)

        m_probe.assert_not_called()
        self.assertEqual(self.repo.load_members()["router"]["last_notified_seq"], seq)

    def test_fast_loop_preserves_state_stall_sec_force_push_threshold(self) -> None:
        self.set_watchdog(retry_cooldown_sec=10.0)
        self.add_worker("w1")
        with mock.patch("sa.board.notify", return_value=DEFER_BUSY):
            post = post_message(self.repo, "w1", ["router"], "ask", "?")["post"]
        t0 = parse_iso(post["time"])
        assert t0 is not None
        state = sa_watch.FastLoopState()

        with mock.patch("sa.watch.notify", side_effect=[DEFER_BUSY, {"sent": True}]) as m_notify:
            sa_watch.watch_fast_tick(
                self.repo, self.watch_args(now=iso_str(t0 + timedelta(seconds=60))),
                fast_state=state, now_mono=10.0,
            )
            self.assertTrue(m_notify.call_args.kwargs["defer_busy"])

            sa_watch.watch_fast_tick(
                self.repo, self.watch_args(now=iso_str(t0 + timedelta(seconds=180))),
                fast_state=state, now_mono=25.0,
            )
            self.assertFalse(m_notify.call_args.kwargs["defer_busy"])
            self.assertEqual(m_notify.call_args.kwargs["dismiss_question_after"], 180)

    def test_cmd_watch_loop_dormant_protection_and_split_cadence(self) -> None:
        # No active/ready workers: fast loop runs every 2s inside each 180s poll interval,
        # but MUST NEVER increment idle_ticks (so dormancy happens after 5 heavy ticks = 720s, not 10-15s).
        self.set_watchdog(poll_interval_sec=180, fast_poll_sec=2.0, retry_cooldown_sec=10.0, dormant_idle_ticks=5)
        clock = [0.0]
        heavy_times: list[float] = []
        fast_count = [0]

        def fake_monotonic() -> float:
            return clock[0]

        def fake_sleep(sec: float) -> None:
            clock[0] += sec

        real_watch_tick = sa_watch.watch_tick
        real_fast_tick = sa_watch.watch_fast_tick

        def wrapped_heavy(repo, args, *, fast_state=None):
            heavy_times.append(clock[0])
            return real_watch_tick(repo, args, fast_state=fast_state)

        def wrapped_fast(repo, args, *, fast_state=None, now_mono=None):
            fast_count[0] += 1
            before_idle = repo.load_state().get("idle_ticks", 0)
            res = real_fast_tick(repo, args, fast_state=fast_state, now_mono=clock[0])
            after_idle = repo.load_state().get("idle_ticks", 0)
            self.assertEqual(before_idle, after_idle, "watch_fast_tick must NEVER modify idle_ticks")
            return res

        with mock.patch("sa.watch.time.monotonic", side_effect=fake_monotonic), \
                mock.patch("sa.watch.time.sleep", side_effect=fake_sleep), \
                mock.patch("sa.watch.watch_tick", side_effect=wrapped_heavy), \
                mock.patch("sa.watch.watch_fast_tick", side_effect=wrapped_fast):
            rc = sa_watch.cmd_watch(self.watch_args(loop=True))

        self.assertEqual(rc, 0)
        self.assertEqual(len(heavy_times), 5)
        self.assertEqual(heavy_times, [0.0, 180.0, 360.0, 540.0, 720.0])
        self.assertGreaterEqual(fast_count[0], 350)
        self.assertEqual(self.repo.load_state()["idle_ticks"], 5)

    def test_cmd_watch_loop_heavy_probe_count_vs_notify_count(self) -> None:
        self.set_watchdog(poll_interval_sec=180, fast_poll_sec=2.0, retry_cooldown_sec=15.0, dormant_idle_ticks=1)
        self.add_worker("w1")
        with mock.patch("sa.board.notify", return_value=DEFER_BUSY):
            post_message(self.repo, "w1", ["router"], "ask", "?")

        clock = [0.0]
        probe_calls = [0]
        notify_calls = [0]

        def fake_monotonic() -> float:
            return clock[0]

        def fake_sleep(sec: float) -> None:
            clock[0] += sec

        def fake_probe(worker, mock_probes=None):
            probe_calls[0] += 1
            if probe_calls[0] >= 2:
                # End loop after 2nd heavy tick by closing w1 and marking router notified.
                with self.repo.lock():
                    m = self.repo.load_members()
                    m["workers"]["w1"]["status"] = "closed"
                    m["router"]["last_notified_seq"] = 999
                    self.repo.save_members(m)
            return probe_result("working", backend_state="live", agent_status="working")

        def fake_notify(*args, **kwargs):
            notify_calls[0] += 1
            return DEFER_BUSY

        with mock.patch("sa.watch.time.monotonic", side_effect=fake_monotonic), \
                mock.patch("sa.watch.time.sleep", side_effect=fake_sleep), \
                mock.patch("sa.watch.probe_worker", side_effect=fake_probe), \
                mock.patch("sa.watch.notify", side_effect=fake_notify):
            rc = sa_watch.cmd_watch(self.watch_args(loop=True))

        self.assertEqual(rc, 0)
        # Heavy probe ran ONLY on the 2 heavy ticks (t=0 and t=180).
        self.assertEqual(probe_calls[0], 2)
        # Notify ran at t=0 (heavy) + every ~15s cooldown in fast loop (~12 times), NOT 90 times (every 2s).
        self.assertGreaterEqual(notify_calls[0], 10)
        self.assertLessEqual(notify_calls[0], 15)


class LocklessParallelProbingTests(WatchPerfBase):
    def test_three_workers_probe_in_parallel_and_do_not_block_concurrent_done(self) -> None:
        self.add_worker("w1", dispatch_seq=1)
        self.add_worker("w2", dispatch_seq=2)
        self.add_worker("w3", dispatch_seq=3)
        self.add_worker("w4", ade="native", dispatch_seq=4)

        started = threading.Event()
        lock = threading.Lock()
        in_flight = [0]
        max_in_flight = [0]

        def slow_probe(worker, mock_probes=None):
            with lock:
                in_flight[0] += 1
                if in_flight[0] > max_in_flight[0]:
                    max_in_flight[0] = in_flight[0]
                if in_flight[0] >= 2:
                    started.set()
            time.sleep(0.12)
            with lock:
                in_flight[0] -= 1
            return probe_result(f"screen-{worker['id']}", backend_state="live", agent_status="working")

        tick_result: dict = {}
        tick_elapsed = [0.0]

        def run_tick() -> None:
            t0 = time.monotonic()
            with mock.patch("sa.watch.probe_worker", side_effect=slow_probe):
                tick_result["res"] = sa_watch.watch_tick(self.repo, self.watch_args(now="2026-01-01T00:00:10Z"))
            tick_elapsed[0] = time.monotonic() - t0

        th = threading.Thread(target=run_tick)
        th.start()
        self.assertTrue(started.wait(timeout=2.0), "probes did not overlap in parallel")

        # While all 3 probes are sleeping ~120ms, post --kind done for w4 MUST acquire repo.lock() immediately.
        post_t0 = time.monotonic()
        post_message(self.repo, "w4", ["router"], "done", "done while probing", push=False)
        post_elapsed = time.monotonic() - post_t0

        th.join(timeout=5.0)
        self.assertFalse(th.is_alive())
        self.assertGreaterEqual(max_in_flight[0], 2)
        # 3 * 120ms serially would be >= 360ms; parallel must be well under 300ms.
        self.assertLess(tick_elapsed[0], 0.30, f"expected parallel probing <0.30s, got {tick_elapsed[0]:.3f}s")
        self.assertLess(post_elapsed, 0.09, f"concurrent post was blocked by lock ({post_elapsed:.3f}s)")

        members = self.repo.load_members()["workers"]
        self.assertEqual(members["w4"]["status"], "ready")
        self.assertIsNotNone(members["w4"].get("done_seq"))
        for wid in ("w1", "w2", "w3"):
            self.assertIsNotNone(members[wid].get("last_probe"))

    def test_mid_probe_close_worker_discards_stale_probe(self) -> None:
        self.add_worker("w1", dispatch_seq=1)

        def probe_with_mid_close(worker, mock_probes=None):
            rc = self.run_cli("close-worker", "--worker", "w1", "--skip-backend")
            self.assertEqual(rc, 0)
            return probe_result("crashed", backend_state="finished", agent_status="done", exit_code=1)

        with mock.patch("sa.watch.probe_worker", side_effect=probe_with_mid_close):
            res = sa_watch.watch_tick(self.repo, self.watch_args(now="2026-01-01T00:05:00Z"))

        w1 = self.repo.load_members()["workers"]["w1"]
        self.assertEqual(w1["status"], "closed")
        self.assertIsNone(w1.get("last_probe"))
        self.assertEqual(w1.get("alert_count", 0), 0)
        self.assertNotIn("WORKER_EXITED_NO_POST", [e["event"] for e in res["events"]])

    def test_mid_probe_done_discards_stale_probe(self) -> None:
        self.add_worker("w1", dispatch_seq=1)

        def probe_with_mid_done(worker, mock_probes=None):
            post_message(self.repo, "w1", ["router"], "done", "completed mid-probe", push=False)
            return probe_result("exited", backend_state="finished", agent_status="done", exit_code=0)

        with mock.patch("sa.watch.probe_worker", side_effect=probe_with_mid_done):
            res = sa_watch.watch_tick(self.repo, self.watch_args(now="2026-01-01T00:05:00Z"))

        w1 = self.repo.load_members()["workers"]["w1"]
        self.assertEqual(w1["status"], "ready")
        self.assertIsNotNone(w1.get("done_seq"))
        self.assertIsNone(w1.get("last_probe"))
        self.assertEqual(w1.get("alert_count", 0), 0)
        self.assertNotIn("WORKER_EXITED_NO_POST", [e["event"] for e in res["events"]])

    def test_mid_probe_same_second_same_name_redispatch_discards_stale_probe(self) -> None:
        fixed_iso = "2026-01-01T00:00:00Z"
        self.add_worker("w1", dispatch_seq=1, now_iso=fixed_iso)

        def probe_with_same_second_redispatch(worker, mock_probes=None):
            # Re-dispatch same worker name 'w1' within the EXACT SAME second (identical iso_str()),
            # differentiated ONLY by Wave 1's monotonic dispatch_seq (1 -> 2).
            with self.repo.lock():
                m = self.repo.load_members()
                m["workers"]["w1"] = {
                    **m["workers"]["w1"],
                    "dispatch_seq": 2,
                    "backend_ref": "ref-w1-v2",
                    "dispatched_at": fixed_iso,
                    "last_progress_at": fixed_iso,
                    "last_probe": None,
                    "alert_count": 0,
                    "last_alert_sig": None,
                    "last_alert_at": None,
                }
                self.repo.save_members(m)
            # Stale probe from dispatch_seq=1 reports finished/exited.
            return probe_result("old worker died", backend_state="finished", agent_status="done", exit_code=137)

        with mock.patch("sa.watch.probe_worker", side_effect=probe_with_same_second_redispatch):
            res = sa_watch.watch_tick(self.repo, self.watch_args(now=fixed_iso))

        w1 = self.repo.load_members()["workers"]["w1"]
        self.assertEqual(w1["status"], "active")
        self.assertEqual(w1["dispatch_seq"], 2)
        self.assertEqual(w1["backend_ref"], "ref-w1-v2")
        self.assertIsNone(w1.get("last_probe"), "stale probe from dispatch_seq=1 must not overwrite dispatch_seq=2")
        self.assertEqual(w1.get("alert_count", 0), 0)
        self.assertNotIn("WORKER_EXITED_NO_POST", [e["event"] for e in res["events"]])

    def test_marker_in_a_draft_report_waits_until_the_turn_ends(self) -> None:
        """A member drafts its report, marker included, while its checks still run: that is not a finished member."""
        hc = "sa.adaptors.hc_adaptor.HcAdaptor.get"
        # (hc answer, posted?). No status or no terminal says nothing about a running turn, so watch still reports for it.
        cases = [({"state": "live", "status": {"state": "working"}}, False),
                 ({"state": "live", "status": {"state": "blocked"}}, False),
                 ({"state": "live", "status": {"state": "idle"}}, True),
                 ({"state": "live", "status": {"state": "done"}}, True),
                 ({"state": "live", "status": {"state": "error"}}, True),
                 ({"state": "live"}, True),
                 ({"state": "finished", "status": {"state": "working"}}, True),
                 (None, True)]
        for i, (mode, (info, posted)) in enumerate((m, c) for m in ("fast", "slow") for c in cases):
            with self.subTest(mode=mode, info=info):
                wid = f"w-{i}"
                report = self.add_worker(wid)
                report.write_text("draft\nIMPL DONE\n", encoding="utf-8")
                os.utime(report, (time.time() - 60,) * 2)

                def tick() -> None:
                    if mode == "fast":
                        sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=sa_watch.FastLoopState())
                    else:
                        sa_watch.watch_tick(self.repo, self.watch_args())

                with mock.patch("sa.watch.probe_worker",
                                return_value=probe_result("ok", backend_state="live", agent_status="working")) as probe:
                    with mock.patch(hc, return_value=info):
                        tick()
                    self.assertEqual(self.repo.load_members()["workers"][wid]["status"], "ready" if posted else "active")
                    if mode == "slow":  # a running member keeps its stall checks
                        self.assertEqual(probe.called, not posted)
                    with mock.patch(hc, return_value={"state": "live", "status": {"state": "done"}}):
                        tick()
                done = [p for p in self.repo.read_board() if p["from"] == wid and p["kind"] == "done"]
                self.assertEqual(len(done), 1)

    def test_orca_marker_is_left_to_the_full_tick(self) -> None:
        orca = "sa.adaptors.orca_adaptor.OrcaAdaptor.mid_turn"
        report = self.add_worker("w-orca", ade="orca")
        report.write_text("draft\nIMPL DONE\n", encoding="utf-8")
        os.utime(report, (time.time() - 60,) * 2)
        status = lambda: self.repo.load_members()["workers"]["w-orca"]["status"]  # noqa: E731
        with mock.patch(orca, return_value=True) as m, \
                mock.patch("sa.watch.probe_worker", return_value=probe_result("ok", backend_state="live", agent_status="working")):
            sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=sa_watch.FastLoopState())
            m.assert_not_called()
            sa_watch.watch_tick(self.repo, self.watch_args())
            self.assertEqual(status(), "active")
            m.return_value = False
            sa_watch.watch_tick(self.repo, self.watch_args())
        self.assertEqual(status(), "ready")

    def test_fast_and_slow_loop_marker_post_rejects_same_name_redispatch_toctou(self) -> None:
        """#8 P1: Re-dispatching same-name worker between watch identity check and post_message must NOT mark new worker ready."""
        for mode in ("fast", "slow"):
            with self.subTest(mode=mode):
                wid = f"w-{mode}"
                report = self.add_worker(wid, marker="IMPL DONE", dispatch_seq=1)
                report.write_text("old report\nIMPL DONE\n", encoding="utf-8")
                old_ts = time.time() - 60.0
                os.utime(report, (old_ts, old_ts))

                orig_post = sa_watch.post_message

                def racing_post(repo, sender, to, kind, text, **kwargs):
                    if sender == wid and kind == "done":
                        # Simulate same-name re-dispatch (dispatch_seq=99, no report yet) right before post_message locks.
                        with repo.lock():
                            m = repo.load_members()
                            m["workers"][wid]["dispatch_seq"] = 99
                            m["workers"][wid]["status"] = "active"
                            m["workers"][wid].pop("done_seq", None)
                            repo.save_members(m)
                    return orig_post(repo, sender, to, kind, text, **kwargs)

                with mock.patch("sa.watch.post_message", side_effect=racing_post), \
                        mock.patch("sa.watch.probe_worker",
                                   return_value=probe_result("ok", backend_state="running", agent_status="working")):
                    if mode == "fast":
                        res = sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=sa_watch.FastLoopState(), now_mono=10.0)
                        self.assertEqual(res["marker_posts"], 0)
                    else:
                        sa_watch.watch_tick(self.repo, self.watch_args())

                w = self.repo.load_members()["workers"][wid]
                self.assertEqual(w["dispatch_seq"], 99)
                self.assertEqual(w["status"], "active")
                self.assertIsNone(w.get("done_seq"))
                self.assertFalse(any(p["from"] == wid and p["kind"] == "done" for p in self.repo.read_board()))

    def test_fast_loop_skips_read_board_when_unchanged_and_no_backlog(self) -> None:
        """#8 P2-1: Without backlog and with unchanged board.jsonl stat, fast tick skips full board read."""
        state = sa_watch.FastLoopState()
        with mock.patch.object(self.repo, "read_board", wraps=self.repo.read_board) as m_read:
            sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=10.0)
            sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=12.0)
            sa_watch.watch_fast_tick(self.repo, self.watch_args(), fast_state=state, now_mono=14.0)
        self.assertEqual(m_read.call_count, 1)

    def test_reactivated_worker_with_done_seq_is_still_probed(self) -> None:
        """#8 P2-2: A worker reactivated for ruling ack (status=active, existing done_seq) must still be probed."""
        report = self.add_worker("w-react", marker="IMPL DONE", dispatch_seq=1)
        report.write_text("old\nIMPL DONE\n", encoding="utf-8")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["w-react"]["done_seq"] = 5
            m["workers"]["w-react"]["status"] = "active"
            repo_m = m
            self.repo.save_members(repo_m)

        with mock.patch("sa.watch.probe_worker",
                        return_value=probe_result("awaiting ack", backend_state="running", agent_status="working")) as m_probe:
            sa_watch.watch_tick(self.repo, self.watch_args())

        m_probe.assert_called_once()
        w = self.repo.load_members()["workers"]["w-react"]
        self.assertIsNotNone(w.get("last_probe"))
        self.assertEqual(w["done_seq"], 5)


if __name__ == "__main__":
    unittest.main()
