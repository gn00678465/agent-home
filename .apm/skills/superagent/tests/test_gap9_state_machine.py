"""Comprehensive unit tests for Phase 2 Gap #9 state machine fixes (S3, S5, L2, SPEC-01, SPEC-05b)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS = TESTS_DIR.parent / "scripts"
for p in (str(SCRIPTS), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sa.board import post_message  # noqa: E402
from sa.constants import DEFAULT_MAX_DISPATCHES_PER_ROUND  # noqa: E402
from sa.store import stage_phase  # noqa: E402
from test_superagent import Base  # noqa: E402


def _ok(stdout: str = "") -> dict[str, object]:
    return {"ok": True, "returncode": 0, "stdout": stdout, "stderr": "", "elapsed_sec": 0.01}


def _fail(stderr: str = "boom") -> dict[str, object]:
    return {"ok": False, "returncode": 1, "stdout": "", "stderr": stderr, "elapsed_sec": 0.01}


class Gap9Base(Base):
    def setUp(self) -> None:
        super().setUp()
        self.sha = self.head_sha()
        self.report = self.repo.stage_dir("s1") / "report-impl.md"
        self.report.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("ok\nexit=0\n", encoding="utf-8")
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "native", "--confirm")
        self.run_cli("set-role", "--stage", "s1", "--role", "rev", "--kind", "review", "--ade", "hc", "--confirm")

    def pass_gate(self, stage: str = "s1", report: Path | None = None) -> tuple[int, dict]:
        out = Path(self.tmp.name) / f"gate_{stage}.json"
        out.unlink(missing_ok=True)
        code = self.run_cli(
            "verify-gate", "--stage", stage,
            "--report", str(report or self.report),
            "--marker", "IMPL DONE",
            "--commit", self.sha,
            "--output", str(out),
        )
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def close_stage(self, stage: str = "s1", *extra: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / f"close_{stage}.json"
        out.unlink(missing_ok=True)
        code = self.run_cli("stage-close", "--stage", stage, "--output", str(out), *extra)
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def set_config(self, **updates: object) -> None:
        with self.repo.lock():
            cfg = self.repo.load_config()
            cfg.update(updates)
            self.repo.config.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


class S3GateAndDispatchRaceTests(Gap9Base):
    def test_gate_pass_then_same_round_fail_review_blocks_normal_close_but_owner_ack_abandons(self) -> None:
        code, res = self.pass_gate()
        self.assertEqual((code, res["pass"]), (0, True))
        # Simulate a same-round review worker whose report ended with VERDICT: FAIL
        rev_report = self.repo.stage_dir("s1") / "report-rev.md"
        rev_report.write_text("found P1 bug\nVERDICT: FAIL\n", encoding="utf-8")
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"]["rev-s1"] = {
                "id": "rev-s1", "stage": "s1", "role": "rev", "kind": "review",
                "round": 1, "attempt": 1, "ade": "native", "status": "closed",
                "report_path": str(rev_report), "expected_marker": "VERDICT: PASS|VERDICT: FAIL",
                "done_seq": 1, "last_read_seq": 0, "alert_count": 0,
            }
            self.repo.save_members(m)
        # Normal stage-close MUST reject with STAGE_NOT_CLOSABLE
        c_code, c_res = self.close_stage()
        self.assertEqual((c_code, c_res["error_code"]), (1, "STAGE_NOT_CLOSABLE"))
        self.assertEqual(len(c_res["unaddressed_fail_reviews"]), 1)
        self.assertEqual(c_res["unaddressed_fail_reviews"][0]["worker_id"], "rev-s1")
        # Owner abandon with --owner-ack is still allowed
        c_code2, c_res2 = self.close_stage("s1", "--owner-ack", "Owner 放棄此階段")
        self.assertEqual((c_code2, c_res2["ok"]), (0, True))

    def test_mid_verify_gate_dispatch_rejects_stale_pass_writeback(self) -> None:
        from sa import stage as sa_stage

        real_check_scope = sa_stage.check_scope
        dispatched_mid_gate = {"ran": False}

        def check_scope_with_mid_dispatch(*args, **kwargs):
            result = real_check_scope(*args, **kwargs)
            if not dispatched_mid_gate["ran"]:
                dispatched_mid_gate["ran"] = True
                # Dispatch a worker while verify-gate is mid-flight
                rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-mid", "--marker", "IMPL DONE")
                self.assertEqual(rc, 0)
            return result

        with mock.patch("sa.stage.check_scope", side_effect=check_scope_with_mid_dispatch):
            code, res = self.pass_gate()

        self.assertEqual(code, 1)
        self.assertFalse(res["pass"])
        failed_names = [c["name"] for c in res["checks"] if not c["pass"]]
        self.assertIn("stage_unchanged", failed_names)
        # last_gate MUST NOT have been written with PASS
        self.assertIsNone(self.repo.load_state()["stages"]["s1"].get("last_gate"))
        # Worker record carries monotonic dispatch_seq
        self.assertEqual(self.repo.load_members()["workers"]["impl-mid"]["dispatch_seq"], 1)

    def test_in_flight_dispatch_blocks_verify_gate_and_stage_close(self) -> None:
        code, _ = self.pass_gate()
        self.assertEqual(code, 0)
        with self.repo.lock():
            st = self.repo.load_state()
            st["stages"]["s1"]["pending_dispatches"] = {
                "impl-s1:1": {"worker_id": "impl-s1", "role": "impl", "attempt": 1, "round": 1, "dispatch_seq": 1}
            }
            self.repo.save_state(st)
        # stage-close blocked
        c_code, c_res = self.close_stage()
        self.assertEqual((c_code, c_res["error_code"]), (1, "STAGE_NOT_CLOSABLE"))
        self.assertEqual(c_res["pending_dispatches"], ["impl-s1:1"])
        # verify-gate --commit rejected
        g_code, g_res = self.pass_gate()
        self.assertEqual((g_code, g_res["pass"]), (1, False))
        self.assertIn("stage_unchanged", [c["name"] for c in g_res["checks"] if not c["pass"]])

    def test_dry_run_does_not_clear_last_gate_or_bump_dispatch_seq(self) -> None:
        self.assertEqual(self.pass_gate()[0], 0)
        before_stage = dict(self.repo.load_state()["stages"]["s1"])
        self.assertTrue(before_stage["last_gate"]["pass"])
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run")
        self.assertEqual(rc, 0)
        after_stage = self.repo.load_state()["stages"]["s1"]
        self.assertEqual(after_stage.get("last_gate"), before_stage.get("last_gate"))
        self.assertEqual(after_stage.get("dispatch_seq", 0), before_stage.get("dispatch_seq", 0))
        self.assertNotIn("pending_dispatches", after_stage)
        self.assertNotIn("dispatch_counts", after_stage)


class S5WorktreeRemovalRetryTests(Gap9Base):
    def _add_worktree(self, name: str, branch: str) -> Path:
        wt = (self.proj / ".worktree" / name).resolve()
        wt.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "-C", str(self.proj), "worktree", "add", "-b", branch, str(wt), "HEAD"],
            check=True, capture_output=True, text=True,
        )
        return wt

    def _register_closed_worker_with_wt(self, wid: str, wt: Path) -> None:
        with self.repo.lock():
            m = self.repo.load_members()
            m["workers"][wid] = {
                "id": wid, "stage": "s1", "role": "impl", "kind": "write",
                "round": 1, "attempt": 1, "ade": "native", "status": "closed",
                "workdir": str(wt), "report_path": str(self.report),
                "last_read_seq": 0, "alert_count": 0,
            }
            self.repo.save_members(m)

    def test_partial_worktree_remove_failure_stays_closed_and_rerun_retries_remaining_only(self) -> None:
        wt1 = self._add_worktree("s1-a", "feat/s1-a")
        wt2 = self._add_worktree("s1-b", "feat/s1-b")
        self._register_closed_worker_with_wt("w1", wt1)
        self._register_closed_worker_with_wt("w2", wt2)
        self.assertEqual(self.pass_gate()[0], 0)

        from sa import stage as sa_stage
        real_run_cmd = sa_stage.run_cmd
        fail_wt2_once = {"fail": True}
        removed_calls: list[str] = []

        def flaky_run_cmd(argv: list[str], **kwargs):
            if "worktree" in argv and "remove" in argv:
                target = Path(argv[-1]).resolve()
                removed_calls.append(str(target))
                if target == wt2 and fail_wt2_once["fail"]:
                    fail_wt2_once["fail"] = False
                    return _fail("Permission denied (file locked)")
            return real_run_cmd(argv, **kwargs)

        with mock.patch("sa.stage.run_cmd", side_effect=flaky_run_cmd):
            c1, r1 = self.close_stage()
            self.assertEqual(c1, 1)
            self.assertEqual(r1["error_code"], "WORKTREE_REMOVE_FAILED")
            self.assertFalse(r1["tidied"])
            self.assertEqual(r1["remaining_worktrees"], [str(wt2)])
            # Stage remains closed (not archived), archive stage.json not yet written
            self.assertEqual(stage_phase(self.repo, self.repo.load_state(), "s1"), "closed")
            self.assertIn("s1", self.repo.load_state()["stages"])
            self.assertFalse((self.repo.archive_dir("s1") / "stage.json").exists())
            self.assertFalse(wt1.exists())
            self.assertTrue(wt2.exists())

            # Rerun stage-close: retries ONLY wt2, then finishes archiving
            removed_calls.clear()
            c2, r2 = self.close_stage()
            self.assertEqual(c2, 0)
            self.assertTrue(r2["ok"])
            self.assertEqual(removed_calls, [str(wt2)])
            self.assertEqual(stage_phase(self.repo, self.repo.load_state(), "s1"), "archived")
            self.assertTrue((self.repo.archive_dir("s1") / "stage.json").is_file())
            self.assertFalse(wt2.exists())

    def test_keep_worktree_excluded_from_s5_and_archives_cleanly(self) -> None:
        wt = self._add_worktree("s1-keep", "feat/s1-keep")
        self._register_closed_worker_with_wt("w1", wt)
        self.assertEqual(self.pass_gate()[0], 0)
        code, res = self.close_stage("s1", "--keep-worktree")
        self.assertEqual((code, res["ok"]), (0, True))
        self.assertEqual(stage_phase(self.repo, self.repo.load_state(), "s1"), "archived")
        self.assertTrue(wt.exists())
        # Cleanup worktree so TemporaryDirectory removes cleanly on Windows
        subprocess.run(["git", "-C", str(self.proj), "worktree", "remove", "--force", str(wt)], check=True)


class L2DispatchLimitAndConcurrencyTests(Gap9Base):
    def test_dispatch_limit_exit_2_owner_ack_override_and_resets(self) -> None:
        self.assertEqual(DEFAULT_MAX_DISPATCHES_PER_ROUND, 3)
        self.set_config(max_dispatches_per_round=2)

        for i in range(1, 3):
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", f"impl-{i}")
            self.assertEqual(rc, 0)
            self.assertEqual(self.run_cli("close-worker", "--worker", f"impl-{i}", "--skip-backend"), 0)

        # Pass a gate so we can verify DISPATCH_LIMIT does NOT clear last_gate or bump dispatch_seq
        self.assertEqual(self.pass_gate()[0], 0)
        st_before = self.repo.load_state()["stages"]["s1"]
        seq_before = st_before["dispatch_seq"]
        gate_before = st_before["last_gate"]

        out = Path(self.tmp.name) / "limit.json"
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-3", "--output", str(out))
        self.assertEqual(rc, 2)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["error_code"], "DISPATCH_LIMIT")
        st_after = self.repo.load_state()["stages"]["s1"]
        self.assertEqual(st_after["dispatch_seq"], seq_before)
        self.assertEqual(st_after["last_gate"], gate_before)

        # Whitespace-only --owner-ack is rejected (exit 1)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-3", "--owner-ack", "  "), 1)

        # Non-empty --owner-ack unlocks override
        rc_ack = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-3", "--owner-ack", "重派卡死 worker")
        self.assertEqual(rc_ack, 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl-3", "--skip-backend"), 0)

        # next-round resets dispatch count
        ruling = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling.write_text("fix P1\n", encoding="utf-8")
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling)), 0)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-r2-1"), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl-r2-1", "--skip-backend"), 0)

        # reset-stage also resets dispatch count
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "brief gap"), 0)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-a2-1"), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl-a2-1", "--skip-backend"), 0)

    def test_concurrent_two_thread_dispatch_for_last_slot_launches_backend_once(self) -> None:
        self.set_config(max_dispatches_per_round=1)
        self.run_cli("set-role", "--stage", "s1", "--role", "hcimpl", "--kind", "write", "--ade", "hc", "--confirm")

        launch_calls = []
        launch_lock = threading.Lock()
        barrier = threading.Barrier(2)

        def fake_run_cmd(argv: list[str], **kwargs):
            with launch_lock:
                launch_calls.append(argv)
            time.sleep(0.05)
            return _ok("launched")

        results: dict[str, int] = {}

        def worker_thread(name: str) -> None:
            barrier.wait()
            results[name] = self.run_cli("dispatch", "--stage", "s1", "--role", "hcimpl", "--name", name)

        with mock.patch("sa.commands.run_cmd", side_effect=fake_run_cmd), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "test"}):
            t1 = threading.Thread(target=worker_thread, args=("w-race-1",))
            t2 = threading.Thread(target=worker_thread, args=("w-race-2",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

        self.assertEqual(sorted(results.values()), [0, 2])
        self.assertEqual(len(launch_calls), 1)
        self.assertNotIn("pending_dispatches", self.repo.load_state()["stages"]["s1"])

    def test_backend_launch_failure_releases_slot_and_keeps_dispatch_seq_monotonic(self) -> None:
        self.set_config(max_dispatches_per_round=1)
        self.run_cli("set-role", "--stage", "s1", "--role", "hcimpl", "--kind", "write", "--ade", "hc", "--confirm")

        with mock.patch("sa.commands.run_cmd", return_value=_fail("backend crashed")):
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "hcimpl", "--name", "w-fail-1")
        self.assertEqual(rc, 1)

        st = self.repo.load_state()["stages"]["s1"]
        # dispatch_seq stays monotonic (=1), pending_dispatches cleared, slot released (count=0)
        self.assertEqual(st["dispatch_seq"], 1)
        self.assertNotIn("pending_dispatches", st)
        self.assertEqual((st.get("dispatch_counts") or {}).get("1:1:hcimpl", 0), 0)

        # Next dispatch succeeds on the released slot and bumps dispatch_seq to 2
        with mock.patch("sa.commands.run_cmd", return_value=_ok("launched")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "test"}):
            rc2 = self.run_cli("dispatch", "--stage", "s1", "--role", "hcimpl", "--name", "w-ok-2")
        self.assertEqual(rc2, 0)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["dispatch_seq"], 2)
        self.assertEqual(self.repo.load_members()["workers"]["w-ok-2"]["dispatch_seq"], 2)


class Spec01And05bTests(Gap9Base):
    def test_round_limit_even_with_same_round_pass_requires_non_empty_owner_ack(self) -> None:
        self.set_config(max_review_rounds=1)
        # First pass verify-gate in round 1
        self.assertEqual(self.pass_gate()[0], 0)
        # Trigger next-round which hits round_limit (exit 2) while last_gate PASS still exists for round 1
        ruling = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling.write_text("still failing\n", encoding="utf-8")
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling)), 2)
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["status"], "round_limit")

        # Closing without --owner-ack MUST fail even though last_gate passed in round 1
        c1, r1 = self.close_stage()
        self.assertEqual((c1, r1["error_code"]), (1, "STAGE_NOT_CLOSABLE"))
        # Whitespace-only --owner-ack MUST fail
        c2, _ = self.close_stage("s1", "--owner-ack", "   \t ")
        self.assertEqual(c2, 1)
        # Non-empty --owner-ack succeeds
        c3, r3 = self.close_stage("s1", "--owner-ack", "Owner 放棄 round_limit 階段")
        self.assertEqual((c3, r3["ok"]), (0, True))
        self.assertEqual(r3["owner_ack"], "Owner 放棄 round_limit 階段")

    def test_halted_requires_non_empty_owner_ack(self) -> None:
        self.set_config(max_stage_resets=0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap"), 2)
        self.assertTrue(self.repo.load_state()["stages"]["s1"]["status"].startswith("halted"))
        self.assertEqual(self.close_stage()[0], 1)
        self.assertEqual(self.close_stage("s1", "--owner-ack", "  ")[0], 1)
        c3, r3 = self.close_stage("s1", "--owner-ack", "Owner 裁定結案")
        self.assertEqual((c3, r3["ok"]), (0, True))

    def test_spec_05b_pstack_mentions_force_with_lease(self) -> None:
        pstack_md = (TESTS_DIR.parent.parent / "superagent-pstack" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("--force-with-lease", pstack_md)

    def test_expired_orphan_reservation_reaped_on_stage_close(self) -> None:
        self.assertEqual(self.pass_gate()[0], 0)
        st = self.repo.load_state()
        st["stages"]["s1"]["dispatch_seq"] = 4
        st["stages"]["s1"]["dispatch_counts"] = {"1:1:impl": 1}
        st["stages"]["s1"]["pending_dispatches"] = {
            "impl-s1:4": {
                "worker_id": "impl-s1", "role": "impl", "attempt": 1, "round": 1,
                "dispatch_seq": 4, "report_path": "r.md",
                "at": "2020-01-01T00:00:00Z", "deadline": "2020-01-01T00:03:00Z", "pid": 99999999,
            }
        }
        self.repo.save_state(st)
        rc, res = self.close_stage()
        self.assertEqual((rc, res["ok"]), (0, True))
        self.assertTrue(any("reaped stale dispatch reservation" in n for n in res.get("notes", [])))

    def test_dispatch_limit_owner_ack_recorded_in_dispatch_history(self) -> None:
        self.set_config(max_dispatches_per_round=1)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl"), 0)
        wid = next(iter(self.repo.load_members()["workers"]))
        self.assertEqual(self.run_cli("close-worker", "--worker", wid), 0)
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--owner-ack", "retry stalled"), 0)
        hist = self.repo.load_state()["stages"]["s1"].get("dispatch_history") or []
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["owner_ack"], "retry stalled")
        self.assertEqual(hist[0]["event"], "owner_ack_dispatch_limit")

    def test_premature_dispatch_owner_ack_under_limit_rejected(self) -> None:
        """#9 P2-3: Passing --owner-ack when under DISPATCH_LIMIT exits 1 (matches next-round)."""
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--owner-ack", "not at limit")
        self.assertEqual(rc, 1)

    def test_next_round_and_reset_stage_blocked_while_dispatch_reserved(self) -> None:
        """#9 P1 (a): Active dispatch reservation blocks next-round and reset-stage with DISPATCH_IN_FLIGHT."""
        st = self.repo.load_state()
        st["stages"]["s1"]["pending_dispatches"] = {
            "impl-s1:1": {
                "worker_id": "impl-s1", "role": "impl", "attempt": 1, "round": 1,
                "dispatch_seq": 1, "report_path": "r.md",
                "at": "2099-01-01T00:00:00Z", "deadline": "2099-01-01T00:03:00Z", "pid": os.getpid(),
            }
        }
        self.repo.save_state(st)
        ruling = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling.write_text("fix\n", encoding="utf-8")
        out_nr = Path(self.tmp.name) / "nr_blocked.json"
        out_rs = Path(self.tmp.name) / "rs_blocked.json"
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling), "--output", str(out_nr)), 1)
        self.assertEqual(json.loads(out_nr.read_text(encoding="utf-8"))["error_code"], "DISPATCH_IN_FLIGHT")
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap", "--output", str(out_rs)), 1)
        self.assertEqual(json.loads(out_rs.read_text(encoding="utf-8"))["error_code"], "DISPATCH_IN_FLIGHT")

    def test_dispatch_aborts_registration_and_stops_backend_when_attempt_changes_mid_launch(self) -> None:
        """#9 P1 (b): If stage attempt changes while external backend launches, dispatch aborts and stops backend."""
        self.run_cli("set-role", "--stage", "s1", "--role", "hcw", "--kind", "write",
                     "--ade", "hc", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm")

        def launch_and_mutate_attempt(cmd, **kwargs):
            # Simulate attempt bumping to 2 while backend is starting
            with self.repo.lock():
                st = self.repo.load_state()
                st["stages"]["s1"]["attempt"] = 2
                self.repo.save_state(st)
            return {"ok": True, "stdout": "started\n", "stderr": "", "code": 0}

        out = Path(self.tmp.name) / "stale_disp.json"
        with mock.patch("sa.commands.run_cmd", side_effect=launch_and_mutate_attempt), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.stop", return_value={"ok": True}) as m_stop:
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "hcw", "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "DISPATCH_STALE")
        m_stop.assert_called_once()
        self.assertNotIn("hcw-s1", self.repo.load_members().get("workers") or {})

    def test_keep_worktree_records_worktrees_kept_in_archive(self) -> None:
        """#9 P2-2: stage-close --keep-worktree preserves kept worktree paths in archive stage.json."""
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl",
                                      "--create-worktree-branch", "feat/s1-keep"), 0)
        wid = next(iter(self.repo.load_members()["workers"]))
        self.assertEqual(self.run_cli("close-worker", "--worker", wid), 0)
        self.assertEqual(self.pass_gate()[0], 0)
        rc, res = self.close_stage("s1", "--keep-worktree")
        self.assertEqual((rc, res["ok"]), (0, True))
        archived = json.loads((self.repo.archive_dir("s1") / "stage.json").read_text(encoding="utf-8"))
        self.assertTrue(archived["closed"].get("worktrees_kept"))

    def test_reaped_stale_dispatch_does_not_double_decrement_dispatch_count(self) -> None:
        """#9 P1 (Codex): A expires -> B reaps A & dispatches (count=1) -> A returns DISPATCH_STALE -> count stays 1, C hits DISPATCH_LIMIT."""
        self.set_config(max_dispatches_per_round=1)
        self.run_cli("set-role", "--stage", "s1", "--role", "hcw", "--kind", "write",
                     "--ade", "hc", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm")

        b_called = False

        def launch_hook(cmd, **kwargs):
            nonlocal b_called
            if not b_called:
                b_called = True
                # Expire A's reservation so B reaps it and takes the sole slot.
                with self.repo.lock():
                    st = self.repo.load_state()
                    for info in (st["stages"]["s1"].get("pending_dispatches") or {}).values():
                        info["deadline"] = "2020-01-01T00:00:00Z"
                    self.repo.save_state(st)
                # B dispatches cleanly and consumes the 1/1 slot.
                rc_b = self.run_cli("dispatch", "--stage", "s1", "--role", "hcw", "--name", "hcw-b")
                self.assertEqual(rc_b, 0)
            return {"ok": True, "stdout": "started\n", "stderr": "", "code": 0}

        out_a = Path(self.tmp.name) / "a_stale.json"
        with mock.patch("sa.commands.run_cmd", side_effect=launch_hook), \
                mock.patch("sa.adaptors.hc_adaptor.HcAdaptor.stop", return_value={"ok": True}):
            rc_a = self.run_cli("dispatch", "--stage", "s1", "--role", "hcw", "--name", "hcw-a", "--output", str(out_a))
        self.assertEqual(rc_a, 1)
        self.assertEqual(json.loads(out_a.read_text(encoding="utf-8"))["error_code"], "DISPATCH_STALE")
        # Count must still be 1 (NOT decremented to 0 by A's finally block).
        self.assertEqual(self.repo.load_state()["stages"]["s1"]["dispatch_counts"]["1:1:hcw"], 1)
        # C must hit DISPATCH_LIMIT (exit 2) without launching backend.
        out_c = Path(self.tmp.name) / "c_lim.json"
        with mock.patch("sa.commands.run_cmd") as m_c:
            rc_c = self.run_cli("dispatch", "--stage", "s1", "--role", "hcw", "--name", "hcw-c", "--output", str(out_c))
        self.assertEqual(rc_c, 2)
        self.assertEqual(json.loads(out_c.read_text(encoding="utf-8"))["error_code"], "DISPATCH_LIMIT")
        m_c.assert_not_called()

    def test_s5_rerun_skips_worktree_when_branch_changed(self) -> None:
        """#9 P2-1: If a worktree path now checks out a different branch, stage-close rerun skips removing it."""
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl",
                                      "--create-worktree-branch", "feat/s1-orig"), 0)
        wid = next(iter(self.repo.load_members()["workers"]))
        wt_path = Path(self.repo.load_members()["workers"][wid]["workdir"])
        self.assertEqual(self.run_cli("close-worker", "--worker", wid), 0)
        self.assertEqual(self.pass_gate()[0], 0)

        # First close fails worktree remove -> stays closed with worktrees_pending recording branch feat/s1-orig.
        from sa import stage as sa_stage
        orig_run = sa_stage.run_cmd

        def fail_remove(cmd, **kwargs):
            if cmd[:4] == ["git", "-C", str(self.repo.project), "worktree"] and "remove" in cmd:
                return {"ok": False, "stdout": "", "stderr": "locked", "code": 1}
            return orig_run(cmd, **kwargs)

        with mock.patch("sa.stage.run_cmd", side_effect=fail_remove):
            rc1, res1 = self.close_stage()
        self.assertEqual((rc1, res1["error_code"]), (1, "WORKTREE_REMOVE_FAILED"))

        # Switch the worktree to a different branch (simulating another stage reusing the path).
        subprocess.run(["git", "-C", str(wt_path), "checkout", "-b", "feat/other-stage"],
                       check=True, capture_output=True)
        rc2, res2 = self.close_stage()
        self.assertEqual((rc2, res2["ok"]), (0, True))
        self.assertTrue(wt_path.exists(), "worktree on another branch must NOT be deleted")
        self.assertTrue(any("branch changed" in n for n in res2.get("notes", [])))


if __name__ == "__main__":
    unittest.main()
