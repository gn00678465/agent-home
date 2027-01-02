"""Tests for default <project>/.worktree/<stage> placement, .git/info/exclude, and stage-close worktree removal."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from sa.store import stage_phase  # noqa: E402
from test_superagent import Base  # noqa: E402


class WorktreeLifecycle(Base):
    """Default worktree under <project>/.worktree/<stage>, .git/info/exclude, and stage-close auto-cleanup."""

    def setUp(self) -> None:
        super().setUp()
        for cmd in (["git", "-C", str(self.proj), "config", "user.email", "t@example.com"],
                    ["git", "-C", str(self.proj), "config", "user.name", "Test"],
                    ["git", "-C", str(self.proj), "commit", "--allow-empty", "-m", "init"]):
            subprocess.run(cmd, check=True, capture_output=True)
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write",
                     "--ade", "native", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm")

    def _close_ready_stage(self, wid: str) -> None:
        rep = self.repo.stage_dir("s1") / "report-impl.md"
        rep.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        (self.repo.stage_dir("s1") / "logs" / "test.log").write_text("pass\nexit=0\n", encoding="utf-8")
        self.assertEqual(self.run_cli("verify-gate", "--stage", "s1", "--report", str(rep), "--marker", "IMPL DONE",
                                      "--commit", self.head_sha()), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", wid, "--skip-backend"), 0)

    def test_default_worktree_under_project_and_local_exclude(self) -> None:
        out = Path(self.tmp.name) / "dispatch.json"
        code = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                            "--create-worktree-branch", "feat/s1", "--output", str(out))
        self.assertEqual(code, 0)
        expected_wt = (self.proj / ".worktree" / "s1").resolve()
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(Path(data["worker"]["workdir"]).resolve(), expected_wt)
        self.assertTrue((expected_wt / ".git").is_file())
        # Ignored via .git/info/exclude; target repo's .gitignore is not created or modified.
        self.assertFalse((self.proj / ".gitignore").exists())
        exclude = self.proj / ".git" / "info" / "exclude"
        self.assertIn(".worktree/", exclude.read_text(encoding="utf-8"))
        # git status on main project stays clean (no untracked .worktree/).
        st = subprocess.run(["git", "-C", str(self.proj), "status", "--porcelain"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        self.assertEqual(st.stdout.strip(), "")

    def test_stage_close_removes_clean_worktree_by_default(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-clean"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        self.assertTrue(wt.is_dir())
        self._close_ready_stage("impl-s1")
        out = Path(self.tmp.name) / "close.json"
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--output", str(out)), 0)
        self.assertFalse(wt.exists())
        # Empty .worktree container is cleaned up too, while the git branch remains intact.
        self.assertFalse((self.proj / ".worktree").exists())
        br = subprocess.run(["git", "-C", str(self.proj), "branch", "--list", "feat/s1-clean"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        self.assertIn("feat/s1-clean", br.stdout)
        closed = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(len(closed["worktrees_removed"]), 1)
        self.assertTrue(closed["worktrees_removed"][0]["ok"])

    def worktree_of_a_ready_stage(self, name: str) -> Path:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", f"feat/{name}"), 0)
        self._close_ready_stage("impl-s1")
        return (self.proj / ".worktree" / "s1").resolve()

    def test_a_slow_delete_does_not_stop_the_close_or_hold_the_store(self) -> None:
        wt = self.worktree_of_a_ready_stage("s1-slow")
        (wt / "node_modules").mkdir()
        deep = wt / "node_modules" / "read-only.bin"
        deep.write_text("x", encoding="utf-8")
        (self.proj / ".git" / "info" / "exclude").write_text("node_modules/\n.worktree/\n", encoding="utf-8")
        os.chmod(deep, 0o400)
        seen = []
        real = shutil.rmtree

        def slow(path: object, *args: object, **kw: object) -> None:
            with self.repo.lock():  # another command may use the store meanwhile
                seen.append((stage_phase(self.repo, self.repo.load_state(), "s1"), wt.exists()))
            real(path, *args, **kw)

        with mock.patch("sa.stage.shutil.rmtree", slow):
            self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertEqual(seen, [("archived", False)])
        self.assertFalse((self.proj / ".worktree").exists())
        listed = subprocess.run(["git", "-C", str(self.proj), "worktree", "list"], capture_output=True, text=True, check=True).stdout
        self.assertEqual(len(listed.splitlines()), 1)

    def test_a_delete_that_stopped_halfway_is_finished_by_the_next_close(self) -> None:
        wt = self.worktree_of_a_ready_stage("s1-half")
        with mock.patch("sa.stage.shutil.rmtree", side_effect=OSError("disk busy")):
            out = Path(self.tmp.name) / "close.json"
            self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--output", str(out)), 0)
        self.assertIn("disk busy", " ".join(json.loads(out.read_text(encoding="utf-8"))["notes"]))
        self.assertFalse(wt.exists())
        self.assertTrue(any((self.proj / ".worktree").iterdir()))
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertFalse((self.proj / ".worktree").exists())

    def test_a_later_folder_at_the_place_of_the_deleted_one_stays(self) -> None:
        self.worktree_of_a_ready_stage("s1-again")
        out = Path(self.tmp.name) / "close.json"
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--output", str(out)), 0)
        removed, = json.loads(out.read_text(encoding="utf-8"))["worktrees_removed"]
        new = Path(removed["was_at"]) / "new-work.txt"
        new.parent.mkdir(parents=True)
        new.write_text("new work", encoding="utf-8")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertTrue(new.exists())

    @unittest.skipUnless(sys.platform == "win32", "only Windows keeps a folder in use from being renamed")
    def test_a_worktree_in_use_stays_whole(self) -> None:
        wt = self.worktree_of_a_ready_stage("s1-used")
        before = sorted(p.name for p in wt.iterdir())
        user = subprocess.Popen([sys.executable, "-c", "print(1, flush=True); input()"], cwd=wt, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        user.stdout.readline()
        try:
            self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 1)
            self.assertEqual(sorted(p.name for p in wt.iterdir()), before)
        finally:
            user.communicate(b"\n")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertFalse(wt.exists())

    def test_stage_close_refuses_dirty_worktree_unless_forced_or_kept(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-dirty"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        (wt / "uncommitted.txt").write_text("wip\n", encoding="utf-8")
        self._close_ready_stage("impl-s1")
        out = Path(self.tmp.name) / "close_fail.json"
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--output", str(out)), 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "WORKTREE_DIRTY")
        # Stage stays open (not half-closed) and worktree stays intact.
        self.assertEqual(stage_phase(self.repo, self.repo.load_state(), "s1"), "open")
        self.assertTrue(wt.is_dir())
        # --force-remove-worktree removes it and archives cleanly.
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--force-remove-worktree"), 0)
        self.assertFalse(wt.exists())

    def test_stage_close_keep_worktree_preserves_directory(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-keep"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        self._close_ready_stage("impl-s1")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1", "--keep-worktree"), 0)
        self.assertTrue(wt.is_dir())

    def test_stage_close_keeps_worktree_shared_with_another_open_stage(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-shared"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        self.assertEqual(self.run_cli("stage-new", "--stage", "s2", "--goal", "g"), 0)
        self.run_cli("set-role", "--stage", "s2", "--role", "impl", "--kind", "write",
                     "--ade", "native", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm")
        self.assertEqual(self.run_cli("dispatch", "--stage", "s2", "--role", "impl", "--marker", "IMPL DONE",
                                      "--worktree", str(wt)), 0)
        # s2 is between rounds: its member is closed, but the stage still needs the worktree.
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl-s2", "--skip-backend"), 0)
        self._close_ready_stage("impl-s1")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertTrue(wt.is_dir())
        # The last stage using it removes it.
        self.assertEqual(self.run_cli("stage-close", "--stage", "s2", "--owner-ack", "done"), 0)
        self.assertFalse(wt.exists())

    def test_stage_close_keeps_worktree_of_an_in_flight_dispatch(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-flight"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        self.assertEqual(self.run_cli("stage-new", "--stage", "s2", "--goal", "g"), 0)
        state = self.repo.load_state()
        state["stages"]["s2"]["pending_dispatches"] = {"t": {"worker_id": "impl-s2", "workdir": str(wt)}}
        self.repo.save_state(state)
        self._close_ready_stage("impl-s1")
        self.assertEqual(self.run_cli("stage-close", "--stage", "s1"), 0)
        self.assertTrue(wt.is_dir())

    def test_close_worker_refuses_to_remove_worktree_others_need(self) -> None:
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--marker", "IMPL DONE",
                                      "--create-worktree-branch", "feat/s1-cw"), 0)
        wt = (self.proj / ".worktree" / "s1").resolve()
        self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl2-s1",
                                      "--marker", "IMPL DONE", "--worktree", str(wt)), 0)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s2", "--goal", "g"), 0)
        self.run_cli("set-role", "--stage", "s2", "--role", "impl", "--kind", "write",
                     "--ade", "native", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm")
        self.assertEqual(self.run_cli("dispatch", "--stage", "s2", "--role", "impl", "--marker", "IMPL DONE",
                                      "--worktree", str(wt)), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl-s2"), 0)
        (wt / "uncommitted.txt").write_text("wip\n", encoding="utf-8")
        out = Path(self.tmp.name) / "cw.json"
        close = ("close-worker", "--worker", "impl-s1", "--remove-worktree", "--output", str(out))
        # impl2-s1 still runs there. A refusal leaves the member open, so nothing is half done.
        self.assertEqual(self.run_cli(*close), 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "WORKTREE_IN_USE")
        self.assertEqual(self.repo.load_members()["workers"]["impl-s1"]["status"], "active")
        # s2 has no running member but is still open.
        self.assertEqual(self.run_cli("close-worker", "--worker", "impl2-s1"), 0)
        self.assertEqual(self.run_cli(*close), 1)
        self.assertTrue((wt / "uncommitted.txt").is_file())
        self.assertEqual(self.run_cli("stage-close", "--stage", "s2", "--owner-ack", "done"), 0)
        self.assertEqual(self.run_cli(*close), 0)
        self.assertFalse(wt.exists())


if __name__ == "__main__":
    unittest.main()
