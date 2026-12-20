"""Unit tests for Phase 2 Stage 2B (Gap #8 CLI & docs contracts).

Covers:
1. `stage-new --with-default-roles` (preserving `--confirm` boundary & snapshot invalidation).
2. Python runner selection: prefer bare `python3` (>= 3.10) over `uv run --no-cache`, never hardcode `sys.executable`,
   preserve `SUPERAGENT_HOME` isolation.
3. `dispatch --role review` auto-generated `brief-review.md` & `native` adaptor forbidden for `review` roles.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent / "scripts"))

from sa.ade import ensure_watcher
from sa.board import cli_cmd
from sa.store import atomic_write_json, runner_argv
from test_superagent import Base


def _ok(stdout: str = "") -> dict[str, object]:
    return {"ok": True, "returncode": 0, "stdout": stdout, "stderr": "", "elapsed_sec": 0.01}


class StageNewWithDefaultRolesTests(Base):
    def _out(self, name: str) -> Path:
        p = Path(self.tmp.name) / name
        p.unlink(missing_ok=True)
        return p

    def test_first_run_requires_confirm_then_reuses_until_config_changes(self) -> None:
        out = self._out("s2_prop.json")
        rc = self.run_cli("stage-new", "--stage", "s2", "--goal", "feature", "--with-default-roles", "--output", str(out))
        self.assertEqual(rc, 3)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["error_code"], "ROLE_CONFIRM_REQUIRED")
        self.assertFalse(res["approved_snapshot_changed"])
        self.assertEqual(set(res["proposal"]), {"impl", "review"})
        self.assertEqual(res["proposal"]["impl"]["kind"], "write")
        self.assertEqual(res["proposal"]["review"]["kind"], "review")
        # Refused stage-new must not create a stray stage directory or state entry.
        self.assertNotIn("s2", self.repo.load_state()["stages"])
        self.assertFalse(self.repo.stage_dir("s2").exists())

        # Confirming once persists approved_default_roles and registers roles on s2.
        out = self._out("s2_ok.json")
        rc = self.run_cli("stage-new", "--stage", "s2", "--goal", "feature", "--with-default-roles", "--confirm",
                          "--output", str(out))
        self.assertEqual(rc, 0)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(sorted(res["roles_registered"]), ["impl", "review"])
        st = self.repo.load_state()
        self.assertIn("approved_default_roles", st)
        self.assertEqual(set(st["stages"]["s2"]["roles"]), {"impl", "review"})

        # Subsequent stage with unchanged config.json kinds registers roles directly without --confirm.
        out = self._out("s3_ok.json")
        rc = self.run_cli("stage-new", "--stage", "s3", "--goal", "next", "--with-default-roles", "--output", str(out))
        self.assertEqual(rc, 0)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(sorted(res["roles_registered"]), ["impl", "review"])
        self.assertEqual(self.repo.load_state()["stages"]["s3"]["roles"]["impl"],
                         st["approved_default_roles"]["impl"])

        # Changing any field (model / effort / ade / cli) in config.json kinds forces re-confirmation (exit 3).
        for field, value in (("model", "sonnet"), ("effort", "medium"), ("ade", "orca"), ("cli", "agy")):
            cfg = self.repo.load_config()
            cfg["kinds"]["write"][field] = value
            atomic_write_json(self.repo.config, cfg)

            out = self._out(f"s4_{field}.json")
            rc = self.run_cli("stage-new", "--stage", f"s4-{field}", "--goal", "changed",
                              "--with-default-roles", "--output", str(out))
            self.assertEqual(rc, 3, f"expected re-confirm when write.{field} changed")
            res = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(res["error_code"], "ROLE_CONFIRM_REQUIRED")
            self.assertTrue(res["approved_snapshot_changed"])
            self.assertEqual(res["proposal"]["impl"][field], value)

    def test_dispatch_role_undefined_and_unpinned_checks_unchanged(self) -> None:
        # Stage s1 has no roles registered -> ROLE_UNDEFINED.
        out = self._out("undef.json")
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run", "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROLE_UNDEFINED")

        # Unpinned role (cleared model on hc) -> ROLE_UNPINNED.
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "hc",
                         "--clear-model", "--confirm"),
            0,
        )
        out = self._out("unpinned.json")
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", "--dry-run", "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROLE_UNPINNED")

    def test_with_default_roles_rejects_native_review_in_config(self) -> None:
        cfg = self.repo.load_config()
        cfg["kinds"]["review"]["ade"] = "native"
        atomic_write_json(self.repo.config, cfg)
        out = self._out("bad_cfg.json")
        rc = self.run_cli("stage-new", "--stage", "s-bad", "--goal", "x", "--with-default-roles", "--confirm",
                          "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "NATIVE_REVIEW_FORBIDDEN")


class PythonRunnerSelectionTests(Base):
    def setUp(self) -> None:
        super().setUp()
        import sa.store as sa_store
        sa_store._python3_meets_min.cache_clear()

    def tearDown(self) -> None:
        import sa.store as sa_store
        sa_store._python3_meets_min.cache_clear()
        super().tearDown()

    def test_prefers_python3_ge_310_over_uv_and_never_embeds_sys_executable(self) -> None:
        def fake_which(name: str) -> str | None:
            return {"python3": "/usr/bin/python3", "uv": "/usr/bin/uv"}.get(name)

        with mock.patch("sa.store.shutil.which", side_effect=fake_which), \
                mock.patch("sa.store.run_cmd", return_value=_ok("Python 3.12.4\n")) as m_run:
            self.assertEqual(runner_argv(), ["python3"])
            cmd = cli_cmd("post", self.repo, "--as", "w1")
            watch_cmd = ensure_watcher(self.repo, dry_run=True)["command"]
            # lru_cache ensures python3 --version is probed only once across multiple calls.
            self.assertEqual(m_run.call_count, 1)

        self.assertIn(" python3 ", cmd)
        self.assertNotIn("uv run", cmd)
        self.assertNotIn(sys.executable, cmd)
        self.assertIn(f"SUPERAGENT_HOME={self.home.resolve()}", cmd)
        self.assertIn("python3", watch_cmd)
        self.assertNotIn(sys.executable, " ".join(watch_cmd))
        self.assertTrue(any(f"SUPERAGENT_HOME={self.home.resolve()}" in part for part in watch_cmd))

    def test_falls_back_to_uv_when_python3_lt_310(self) -> None:
        def fake_which(name: str) -> str | None:
            return {"python3": "/usr/bin/python3", "uv": "/usr/bin/uv"}.get(name)

        with mock.patch("sa.store.shutil.which", side_effect=fake_which), \
                mock.patch("sa.store.run_cmd", return_value=_ok("Python 3.9.18\n")):
            self.assertEqual(runner_argv(), ["uv", "run", "--no-cache"])
            cmd = cli_cmd("post", self.repo, "--as", "w1")

        self.assertIn(" uv run --no-cache ", cmd)
        self.assertNotIn(sys.executable, cmd)
        self.assertIn(f"SUPERAGENT_HOME={self.home.resolve()}", cmd)

    def test_falls_back_to_uv_when_python3_missing(self) -> None:
        def fake_which(name: str) -> str | None:
            return {"uv": "/usr/bin/uv"}.get(name)

        with mock.patch("sa.store.shutil.which", side_effect=fake_which):
            self.assertEqual(runner_argv(), ["uv", "run", "--no-cache"])
            cmd = cli_cmd("read", self.repo, "--as", "router")

        self.assertIn(" uv run --no-cache ", cmd)
        self.assertNotIn(sys.executable, cmd)
        self.assertIn(f"SUPERAGENT_HOME={self.home.resolve()}", cmd)


class ReviewBriefAndNativeGuardTests(Base):
    def _out(self, name: str) -> Path:
        p = Path(self.tmp.name) / name
        p.unlink(missing_ok=True)
        return p

    def test_set_role_and_dispatch_reject_native_for_review_but_allow_for_write(self) -> None:
        # set-role rejects ade=native for kind=review
        out = self._out("nat_rev.json")
        rc = self.run_cli("set-role", "--stage", "s1", "--role", "rev", "--kind", "review",
                          "--ade", "native", "--confirm", "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "NATIVE_REVIEW_FORBIDDEN")

        # set-role allows ade=hc for kind=review, but dispatch --ade native is still rejected (defense-in-depth)
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "rev", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        out = self._out("nat_disp.json")
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "rev", "--ade", "native", "--dry-run",
                          "--output", str(out))
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "NATIVE_REVIEW_FORBIDDEN")

        # set-role and dispatch ALLOW ade=native for kind=write (e.g., exploration)
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "explore", "--kind", "write", "--ade", "native", "--confirm"),
            0,
        )
        out = self._out("nat_write.json")
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "explore", "--dry-run", "--output", str(out))
        self.assertEqual(rc, 0)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["ade"], "native")
        self.assertIsNotNone(res["native_spawn"])

    def test_dispatch_review_auto_generates_brief_review_md(self) -> None:
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "review", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        brief_review = self.repo.stage_dir("s1") / "brief-review.md"
        self.assertFalse(brief_review.exists())

        # Dry-run points at brief-review.md without creating it on disk.
        out = self._out("rev_dry.json")
        rc = self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--dry-run", "--output", str(out))
        self.assertEqual(rc, 0)
        dry = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(Path(dry["brief_path"]).resolve(), brief_review.resolve())
        self.assertEqual(dry["expected_marker"], "VERDICT: PASS|VERDICT: FAIL")
        self.assertIn(str(brief_review), dry["instructions"])
        self.assertFalse(brief_review.exists())

        # Real dispatch auto-generates brief-review.md with read-only rules & VERDICT marker contract.
        out = self._out("rev_real.json")
        with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--output", str(out))
        self.assertEqual(rc, 0)
        self.assertTrue(brief_review.is_file())
        content = brief_review.read_text(encoding="utf-8")
        self.assertIn("VERDICT: PASS", content)
        self.assertIn("VERDICT: FAIL", content)
        self.assertIn("唯讀", content)
        real = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(Path(real["worker"]["brief_path"]).resolve(), brief_review.resolve())
        self.assertEqual(real["worker"]["expected_marker"], "VERDICT: PASS|VERDICT: FAIL")

        # Auto-generated brief-review.md refreshes when attempt changes (e.g. after reset-stage),
        # whereas hand-written custom brief-review.md without the auto tag is preserved.
        self.assertEqual(self.run_cli("close-worker", "--worker", real["worker"]["id"]), 0)
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "revise base"), 0)
        out_r2 = self._out("rev_attempt2.json")
        with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--output", str(out_r2))
        self.assertEqual(rc, 0)
        self.assertIn("attempt=2", brief_review.read_text(encoding="utf-8"))

        # Existing custom brief-review.md is preserved and NOT overwritten on subsequent review dispatch.
        custom = "# Custom review focus\nVERDICT: PASS|VERDICT: FAIL\n"
        brief_review.write_text(custom, encoding="utf-8")
        out2 = self._out("rev_real2.json")
        with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            rc = self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--name", "review-s1-2",
                              "--output", str(out2))
        self.assertEqual(rc, 0)
        self.assertEqual(brief_review.read_text(encoding="utf-8"), custom)

    def test_stage_new_confirm_without_with_default_roles_exits_1(self) -> None:
        rc = self.run_cli("stage-new", "--stage", "s-confirm-only", "--goal", "g", "--confirm")
        self.assertEqual(rc, 1)

    def test_dispatch_role_field_overrides_rejected_without_launching_backend(self) -> None:
        """#8 P1: dispatch --model/--ade/--cli/--effort differing from role config are rejected without launching backend."""
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write",
                         "--ade", "hc", "--cli", "claude", "--model", "opus", "--effort", "high", "--confirm"),
            0,
        )
        for flag, val in (("--effort", "medium"), ("--model", "sonnet"), ("--ade", "native"), ("--cli", "codex")):
            with self.subTest(flag=flag, val=val):
                out = self._out(f"ovr_{flag.lstrip('-')}.json")
                with mock.patch("sa.commands.run_cmd") as m_run:
                    rc = self.run_cli("dispatch", "--stage", "s1", "--role", "impl", flag, val, "--output", str(out))
                self.assertEqual(rc, 1)
                self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error_code"], "ROLE_OVERRIDE_FORBIDDEN")
                m_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
