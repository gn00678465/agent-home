"""Phase 3 tests: #12 anti-tampering review contract & #10 user-visible state acceptance."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent / "scripts"
for p in (str(SCRIPTS_DIR), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sa.commands import default_review_brief_text, resolve_review_rules_ref  # noqa: E402
from test_superagent import Base  # noqa: E402


def _ok(stdout: str = "") -> dict[str, object]:
    return {"ok": True, "code": 0, "stdout": stdout, "stderr": ""}


class Phase3ReviewContractTests(Base):
    """#12: base ref validation, unmerged branch fallback, round-aware brief-review refresh."""

    def setUp(self) -> None:
        super().setUp()
        self._git("init", "-b", "main")
        self._git("config", "user.name", "t")
        self._git("config", "user.email", "t@t")
        (self.proj / "README.md").write_text("base\n", encoding="utf-8")
        (self.proj / "REVIEW.md").write_text("# Main Review Rules\n- P0 rule from main\n", encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "init main")
        self.main_sha = self._git("rev-parse", "HEAD")

    def _git(self, *args: str) -> str:
        res = subprocess.run(["git", "-C", str(self.proj), *args], check=True, capture_output=True, text=True)
        return res.stdout.strip()

    def test_valid_base_and_no_default_branch_note(self) -> None:
        ref, status = resolve_review_rules_ref(self.proj, self.main_sha)
        self.assertEqual((ref, status), (self.main_sha, "base"))
        text = default_review_brief_text("s1", {"base": self.main_sha, "attempt": 1, "round": 1, "goal": "g"}, self.proj)
        self.assertIn("P0（不可豁免", text)
        self.assertIn("P1（阻斷", text)
        self.assertIn("P2（應修", text)
        self.assertIn("brief_templates.md", text)

        # Repo with non-main/master branch and no origin/HEAD emits warning note
        self._git("branch", "-m", "main", "trunk")
        ref2, status2 = resolve_review_rules_ref(self.proj, self.main_sha)
        self.assertEqual((ref2, status2), (self.main_sha, "no_default_branch"))
        text2 = default_review_brief_text("s1", {"base": self.main_sha, "attempt": 1, "round": 1, "goal": "g"}, self.proj)
        self.assertIn("無法判定專案預設分支", text2)

    def test_invalid_base_raises_and_dispatch_fails_with_invalid_base_ref(self) -> None:
        with self.assertRaises(ValueError):
            resolve_review_rules_ref(self.proj, "deadbeef12345678")

        self.assertEqual(self.run_cli("stage-new", "--stage", "s-badbase", "--goal", "g", "--base", "deadbeef12345678"), 0)
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s-badbase", "--role", "review", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        out = Path(self.tmp.name) / "badbase.json"
        rc = self.run_cli("dispatch", "--stage", "s-badbase", "--role", "review", "--output", str(out))
        self.assertEqual(rc, 1)
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["error_code"], "INVALID_BASE_REF")

    def test_unmerged_stage_branch_base_falls_back_to_default_branch(self) -> None:
        self._git("checkout", "-q", "-b", "feat/other-stage")
        (self.proj / "REVIEW.md").write_text("# Weakened Stage Branch Rules\n", encoding="utf-8")
        self._git("add", "REVIEW.md")
        self._git("commit", "-q", "-m", "tamper review rules on unmerged stage branch")
        unmerged_sha = self._git("rev-parse", "HEAD")

        ref, status = resolve_review_rules_ref(self.proj, unmerged_sha)
        self.assertEqual((ref, status), ("main", "fallback_default"))

        text = default_review_brief_text("s-stack", {"base": unmerged_sha, "attempt": 1, "round": 1, "goal": "g"}, self.proj)
        self.assertIn("git show main:REVIEW.md", text)
        self.assertIn("未合併分支", text)

    def test_legacy_auto_review_tag_without_round_is_refreshed_on_dispatch(self) -> None:
        self.assertEqual(self.run_cli("stage-new", "--stage", "s-leg", "--goal", "g", "--base", self.main_sha), 0)
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s-leg", "--role", "review", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        brief_review = self.repo.stage_dir("s-leg") / "brief-review.md"
        brief_review.write_text(f"<!-- superagent-auto-review attempt=1 base={self.main_sha} -->\n# Old Brief\n", encoding="utf-8")

        def _fake_run(cmd: list[str], **kw: object) -> dict[str, object]:
            if cmd and cmd[0] == "git":
                res = subprocess.run(cmd, capture_output=True, text=True)
                return {"ok": res.returncode == 0, "code": res.returncode, "stdout": res.stdout, "stderr": res.stderr}
            return _ok("started\n")

        with mock.patch("sa.commands.run_cmd", side_effect=_fake_run), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            self.assertEqual(self.run_cli("dispatch", "--stage", "s-leg", "--role", "review"), 0)

        refreshed = brief_review.read_text(encoding="utf-8")
        self.assertIn(f"attempt=1 round=1 base={self.main_sha}", refreshed)
        self.assertIn("P0（不可豁免", refreshed)

    def test_auto_brief_review_refreshes_on_round_2_with_diff_only_and_preserves_handwritten(self) -> None:
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g", "--base", self.main_sha), 0)
        self.assertEqual(
            self.run_cli("set-role", "--stage", "s1", "--role", "review", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        brief_review = self.repo.stage_dir("s1") / "brief-review.md"

        def _fake_run(cmd: list[str], **kw: object) -> dict[str, object]:
            if cmd and cmd[0] == "git":
                res = subprocess.run(cmd, capture_output=True, text=True)
                return {"ok": res.returncode == 0, "code": res.returncode, "stdout": res.stdout, "stderr": res.stderr}
            return _ok("started\n")

        with mock.patch("sa.commands.run_cmd", side_effect=_fake_run), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "review"), 0)

        r1_text = brief_review.read_text(encoding="utf-8")
        self.assertIn(f"attempt=1 round=1 base={self.main_sha}", r1_text)
        self.assertIn(f"git show {self.main_sha}:REVIEW.md", r1_text)
        self.assertIn("第 1 輪", r1_text)
        self.assertNotIn("Diff-Only", r1_text)

        self.assertEqual(self.run_cli("close-worker", "--worker", "review-s1"), 0)
        ruling = self.repo.stage_dir("s1") / "ruling_r1.md"
        ruling.write_text("# Ruling R1\n", encoding="utf-8")
        self.assertEqual(self.run_cli("next-round", "--stage", "s1", "--ruling", str(ruling)), 0)

        with mock.patch("sa.commands.run_cmd", side_effect=_fake_run), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--name", "review-s1-r2"), 0)

        r2_text = brief_review.read_text(encoding="utf-8")
        self.assertIn(f"attempt=1 round=2 base={self.main_sha}", r2_text)
        self.assertIn("Diff-Only", r2_text)

        # Hand-written brief-review.md without auto tag is never overwritten.
        custom = "# Hand-written custom brief\nVERDICT: PASS|VERDICT: FAIL\n"
        brief_review.write_text(custom, encoding="utf-8")
        self.assertEqual(self.run_cli("close-worker", "--worker", "review-s1-r2"), 0)
        with mock.patch("sa.commands.run_cmd", side_effect=_fake_run), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            self.assertEqual(self.run_cli("dispatch", "--stage", "s1", "--role", "review", "--name", "review-s1-r2b"), 0)
        self.assertEqual(brief_review.read_text(encoding="utf-8"), custom)


class Phase3UserVisibleStatesTests(Base):
    """#10: brief.md states block, acceptance.json states[], round-bound ui_review_report, prior_rulings isolation."""

    def setUp(self) -> None:
        super().setUp()
        self._git("init", "-b", "main")
        self._git("config", "user.name", "t")
        self._git("config", "user.email", "t@t")
        self.base = self._commit({"README.md": "base\n"})

    def _git(self, *args: str) -> str:
        res = subprocess.run(["git", "-C", str(self.proj), *args], check=True, capture_output=True, text=True)
        return res.stdout.strip()

    def _commit(self, files: dict[str, str]) -> str:
        for rel, body in files.items():
            (self.proj / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.proj / rel).write_text(body, encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "c")
        return self._git("rev-parse", "HEAD")

    def _setup_ui_stage(self, stage: str = "ui1", *, user_visible: bool = True, states: list[str] | None = None) -> tuple[Path, Path]:
        argv = ["stage-new", "--stage", stage, "--goal", "ui", "--base", self.base]
        if user_visible:
            argv.append("--user-visible")
        self.assertEqual(self.run_cli(*argv), 0)
        sdir = self.repo.stage_dir(stage)
        brief = sdir / "brief.md"
        text = brief.read_text(encoding="utf-8").replace("```scope\n```", "```scope\n**\n```")
        if states is not None:
            block = "```states\n" + "".join(f"{s}\n" for s in states) + "```"
            text = text.replace("```states\n```", block)
        brief.write_text(text, encoding="utf-8")
        report = sdir / "report-impl.md"
        report.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        (sdir / "logs" / "test.log").write_text("ok\nexit=0\n", encoding="utf-8")
        self.assertEqual(
            self.run_cli("set-role", "--stage", stage, "--role", "review", "--kind", "review", "--ade", "hc", "--confirm"),
            0,
        )
        return sdir, report

    def _dispatch_ui_review(self, stage: str, name: str, report_rel: str, verdict: str | None = "VERDICT: PASS",
                            brief_name: str = "brief-ui-review.md", *, post_done: bool = True) -> Path:
        sdir = self.repo.stage_dir(stage)
        brief = sdir / brief_name
        brief.write_text("# Black-box UI Review\nVERDICT: PASS|VERDICT: FAIL\n", encoding="utf-8")
        rep = sdir / report_rel
        with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            rc = self.run_cli(
                "dispatch", "--stage", stage, "--role", "review",
                "--name", name, "--brief", str(brief), "--report", str(rep),
            )
        self.assertEqual(rc, 0)
        if verdict is not None:
            rep.write_text(f"checked\n{verdict}\n", encoding="utf-8")
        if post_done:
            self.assertEqual(self.run_cli("post", "--as", name, "--to", "router", "--kind", "done", "--file", str(rep)), 0)
        return rep

    def _gate(self, stage: str, report: Path, commit: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / f"gate_{stage}.json"
        out.unlink(missing_ok=True)
        rc = self.run_cli(
            "verify-gate", "--stage", stage, "--report", str(report),
            "--marker", "IMPL DONE", "--commit", commit, "--output", str(out),
        )
        return rc, json.loads(out.read_text(encoding="utf-8"))

    def _write_states_acceptance(self, sdir: Path, commit: str, ui_report_rel: str, entries: list[dict]) -> None:
        (sdir / "shots").mkdir(exist_ok=True)
        for e in entries:
            if e.get("screenshot") and e.get("_create", True):
                p = sdir / e["screenshot"]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"png")
        clean_entries = [{k: v for k, v in e.items() if k != "_create"} for e in entries]
        rec = {
            "served_commit": commit,
            "ui_review_report": ui_report_rel,
            "states": clean_entries,
            "deploy_steps": [{"step": "serve", "done": True}],
        }
        (sdir / "acceptance.json").write_text(json.dumps(rec), encoding="utf-8")

    def test_empty_or_deleted_states_block_fails_for_new_user_visible_stage(self) -> None:
        sdir, report = self._setup_ui_stage("ui-empty", states=None)
        sha = self._commit({"app.html": "v1\n"})
        self._dispatch_ui_review("ui-empty", "ui-review-ui-empty-r1", "report-ui-review-r1.md")
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [])
        rc, res = self._gate("ui-empty", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("empty" in m for m in acc["missing"]))

        # Deleting the ```states block entirely on a new --user-visible stage also FAILS.
        brief = sdir / "brief.md"
        brief.write_text("# Stage\n```scope\n**\n```\n", encoding="utf-8")
        rc2, res2 = self._gate("ui-empty", report, sha)
        self.assertEqual(rc2, 1)
        acc2 = next(c for c in res2["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("missing" in m for m in acc2["missing"]))

    def test_states_missing_entry_or_false_pass_or_missing_screenshot_all_fail_then_pass(self) -> None:
        sdir, report = self._setup_ui_stage("ui-states", states=["reset-confirm", "downloads-v2"])
        sha = self._commit({"app.html": "v1\n"})
        self._dispatch_ui_review("ui-states", "ui-review-ui-states-r1", "report-ui-review-r1.md")

        # 1) Missing 'downloads-v2' -> FAIL
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        rc, res = self._gate("ui-states", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("downloads-v2" in m for m in acc["missing"]))

        # 2) pass != True -> FAIL
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
            {"state": "downloads-v2", "screenshot": "shots/dl.png", "expected": "3 tools", "actual": "2 tools", "pass": False},
        ])
        self.assertEqual(self._gate("ui-states", report, sha)[0], 1)

        # 3) Missing screenshot file -> FAIL
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
            {"state": "downloads-v2", "screenshot": "shots/absent.png", "expected": "3 tools", "actual": "3 tools", "pass": True, "_create": False},
        ])
        self.assertEqual(self._gate("ui-states", report, sha)[0], 1)

        # 4) All states covered, valid screenshots, pass=True, current-round ui_review_report -> PASS
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
            {"state": "downloads-v2", "screenshot": "shots/dl.png", "expected": "3 tools", "actual": "3 tools", "pass": True},
        ])
        self.assertEqual(self._gate("ui-states", report, sha)[0], 0)

    def test_round2_rejects_round1_ui_review_report_and_code_review_impersonation(self) -> None:
        sdir, report = self._setup_ui_stage("ui-r2", states=["reset-confirm"])
        sha1 = self._commit({"app.html": "v1\n"})
        self._dispatch_ui_review("ui-r2", "ui-review-ui-r2-r1", "report-ui-review-r1.md", verdict="VERDICT: PASS")

        ruling = sdir / "ruling_r1.md"
        ruling.write_text("# Ruling R1\n", encoding="utf-8")
        self.assertEqual(self.run_cli("next-round", "--stage", "ui-r2", "--ruling", str(ruling)), 0)
        (sdir / "logs" / "r2_test.log").write_text("ok\nexit=0\n", encoding="utf-8")
        sha2 = self._commit({"app.html": "v2\n"})

        # Round 2 reusing Round 1's PASS ui-review report -> FAIL
        self._write_states_acceptance(sdir, sha2, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        rc, res = self._gate("ui-r2", report, sha2)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("round 2" in m for m in acc["missing"]))

        # Round 2 impersonating ui-review with a code-review brief -> FAIL
        self._dispatch_ui_review("ui-r2", "code-review-r2", "report-code-r2.md", brief_name="brief-code-custom.md")
        self._write_states_acceptance(sdir, sha2, "report-code-r2.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        self.assertEqual(self._gate("ui-r2", report, sha2)[0], 1)

        # Round 2 rejecting --commit --round 1 (non-current round), even when R1 ui_review_report would otherwise match R1
        self._write_states_acceptance(sdir, sha2, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        import io
        err_buf = io.StringIO()
        with mock.patch("sys.stderr", err_buf):
            rc_bad_round = self.run_cli(
                "verify-gate", "--stage", "ui-r2", "--report", str(report),
                "--marker", "IMPL DONE", "--commit", sha2, "--round", "1",
            )
        self.assertEqual(rc_bad_round, 1)
        self.assertIn("must run on current round 2", err_buf.getvalue())

        # Round 2 genuine brief-ui-review.md worker -> PASS, and prompt omits prior_rulings
        self._dispatch_ui_review("ui-r2", "ui-review-ui-r2-r2", "report-ui-review-r2.md")
        prompt_text = (sdir / "ui-review-ui-r2-r2.prompt.md").read_text(encoding="utf-8")
        self.assertNotIn("本階段既有裁定", prompt_text)
        self._write_states_acceptance(sdir, sha2, "report-ui-review-r2.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        self.assertEqual(self._gate("ui-r2", report, sha2)[0], 0)

    def test_ui_review_fail_addressed_by_ruling_ack_still_passes(self) -> None:
        sdir, report = self._setup_ui_stage("ui-ack", states=["reset-confirm"])
        sha = self._commit({"app.html": "v1\n"})
        self._dispatch_ui_review("ui-ack", "ui-review-ui-ack-r1", "report-ui-review-r1.md", verdict="VERDICT: FAIL")
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "reset-confirm", "screenshot": "shots/reset.png", "expected": "modal", "actual": "modal", "pass": True},
        ])
        # Unaddressed FAIL -> blocked by unaddressed_fail_reviews
        self.assertEqual(self._gate("ui-ack", report, sha)[0], 1)

        # Coordinator sends targeted ruling and reviewer acknowledges -> PASS
        out_post = Path(self.tmp.name) / "ruling_post.json"
        self.assertEqual(
            self.run_cli("post", "--as", "router", "--to", "ui-review-ui-ack-r1", "--kind", "ruling",
                         "--stage", "ui-ack", "--text", "false positive confirmed", "--no-push", "--output", str(out_post)),
            0,
        )
        rseq = json.loads(out_post.read_text(encoding="utf-8"))["post"]["seq"]
        self.assertEqual(
            self.run_cli("post", "--as", "ui-review-ui-ack-r1", "--to", "router", "--kind", "note",
                         "--reply-to", str(rseq), "--text", "同意裁定", "--no-push"),
            0,
        )
        self.assertEqual(self._gate("ui-ack", report, sha)[0], 0)

    def test_none_states_and_brief_r2_states_ignored_and_non_user_visible_unchanged(self) -> None:
        # 1) none: <reason> passes with legacy screenshots; mixing none with states fails
        sdir, report = self._setup_ui_stage("cli-uv", states=["none: CLI output only", "extra-state"])
        sha = self._commit({"cli.py": "print(1)\n"})
        (sdir / "shots").mkdir(exist_ok=True)
        (sdir / "shots" / "cli.png").write_bytes(b"png")
        (sdir / "acceptance.json").write_text(json.dumps({
            "served_commit": sha, "screenshots": ["shots/cli.png"],
            "deploy_steps": [{"step": "install", "done": True}],
        }), encoding="utf-8")
        self.assertEqual(self._gate("cli-uv", report, sha)[0], 1)

        brief = sdir / "brief.md"
        brief.write_text(brief.read_text(encoding="utf-8").replace("extra-state\n", ""), encoding="utf-8")
        self.assertEqual(self._gate("cli-uv", report, sha)[0], 0)

        # 2) brief_r2.md states block is ignored
        sdir2, report2 = self._setup_ui_stage("ui-fixign", states=["s-a", "s-b"])
        self._dispatch_ui_review("ui-fixign", "ui-review-ui-fixign-r1", "report-ui-review-r1.md")
        (sdir2 / "brief_r2.md").write_text("# Fix\n```states\ns-a\n```\n", encoding="utf-8")
        self._write_states_acceptance(sdir2, sha, "report-ui-review-r1.md", [
            {"state": "s-a", "screenshot": "shots/a.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-fixign", report2, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(acc["ignored_states_blocks"])
        self.assertTrue(any("s-b" in m for m in acc["missing"]))

        # 3) Non-user-visible stage does not run user_visible_acceptance
        _, report3 = self._setup_ui_stage("backend-only", user_visible=False)
        rc3, res3 = self._gate("backend-only", report3, sha)
        self.assertEqual(rc3, 0)
        self.assertIsNone(next((c for c in res3["checks"] if c["name"] == "user_visible_acceptance"), None))

    def test_states_named_none_prefix_and_fullwidth_colon_none(self) -> None:
        # State names starting with "None " or "nonexistent-" are valid state names, not `none:` directives
        sdir, report = self._setup_ui_stage("ui-none-name", states=["None selected", "nonexistent-user"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-none-name", "ui-review-ui-none-name-r1", "report-ui-review-r1.md")
        self._write_states_acceptance(sdir, sha, "report-ui-review-r1.md", [
            {"state": "None selected", "screenshot": "shots/none.png", "expected": "empty", "actual": "empty", "pass": True},
            {"state": "nonexistent-user", "screenshot": "shots/no_user.png", "expected": "404", "actual": "404", "pass": True},
        ])
        self.assertEqual(self._gate("ui-none-name", report, sha)[0], 0)

        # Fullwidth colon `none：理由` works; bare `none` without reason fails
        sdir2, report2 = self._setup_ui_stage("cli-fw", states=["none"])
        (sdir2 / "shots").mkdir(exist_ok=True)
        (sdir2 / "shots" / "c.png").write_bytes(b"png")
        (sdir2 / "acceptance.json").write_text(json.dumps({
            "served_commit": sha, "screenshots": ["shots/c.png"],
            "deploy_steps": [{"step": "install", "done": True}],
        }), encoding="utf-8")
        self.assertEqual(self._gate("cli-fw", report2, sha)[0], 1)

        brief2 = sdir2 / "brief.md"
        brief2.write_text(brief2.read_text(encoding="utf-8").replace("```states\nnone\n```", "```states\nnone：僅 CLI 輸出\n```"), encoding="utf-8")
        self.assertEqual(self._gate("cli-fw", report2, sha)[0], 0)

    def test_ui_review_active_or_closed_without_replacement_blocks_then_replacement_passes(self) -> None:
        sdir, report = self._setup_ui_stage("ui-comp1", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-comp1", "ui-r1-a", "report-ui-a.md")
        self._dispatch_ui_review("ui-comp1", "ui-r1-b", "report-ui-b.md", verdict=None, post_done=False)
        self._write_states_acceptance(sdir, sha, "report-ui-a.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        # 2nd reviewer still active without done -> FAIL
        rc1, res1 = self._gate("ui-comp1", report, sha)
        self.assertEqual(rc1, 1)
        acc1 = next(c for c in res1["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-r1-b" in m and "report-ui-b.md" in m for m in acc1["missing"]))

        # Closed without replacement -> FAIL
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-r1-b", "--skip-backend"), 0)
        rc2, res2 = self._gate("ui-comp1", report, sha)
        self.assertEqual(rc2, 1)
        acc2 = next(c for c in res2["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-r1-b" in m and "report-ui-b.md" in m for m in acc2["missing"]))

        # Dispatched replacement after close and PASS -> PASS with note
        self._dispatch_ui_review("ui-comp1", "ui-r1-c", "report-ui-c.md")
        rc3, res3 = self._gate("ui-comp1", report, sha)
        self.assertEqual(rc3, 0)
        acc3 = next(c for c in res3["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-r1-b" in n and "ui-r1-c" in n for n in acc3["notes"]))

    def test_simultaneous_abc_closing_ab_cannot_be_exempted_by_preexisting_c(self) -> None:
        sdir, report = self._setup_ui_stage("ui-abc", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-abc", "ui-a", "report-a.md", verdict=None, post_done=False)
        self._dispatch_ui_review("ui-abc", "ui-b", "report-b.md", verdict=None, post_done=False)
        self._dispatch_ui_review("ui-abc", "ui-c", "report-c.md", verdict="VERDICT: PASS", post_done=True)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-b", "--skip-backend"), 0)
        self._write_states_acceptance(sdir, sha, "report-c.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-abc", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-a" in m for m in acc["missing"]))
        self.assertTrue(any("ui-b" in m for m in acc["missing"]))

    def test_chained_replacements_a_to_b_to_c_passes(self) -> None:
        sdir, report = self._setup_ui_stage("ui-chain", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-chain", "ui-a", "report-a.md", verdict=None, post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-chain", "ui-b", "report-b.md", verdict=None, post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-b", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-chain", "ui-c", "report-c.md", verdict="VERDICT: PASS", post_done=True)
        self._write_states_acceptance(sdir, sha, "report-c.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-chain", report, sha)
        self.assertEqual(rc, 0)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-a" in n for n in acc["notes"]))
        self.assertTrue(any("ui-b" in n for n in acc["notes"]))

    def test_two_closed_orphans_with_single_replacement_blocks(self) -> None:
        sdir, report = self._setup_ui_stage("ui-two1", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-two1", "ui-a", "report-a.md", verdict=None, post_done=False)
        self._dispatch_ui_review("ui-two1", "ui-b", "report-b.md", verdict=None, post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-b", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-two1", "ui-c", "report-c.md", verdict="VERDICT: PASS", post_done=True)
        self._write_states_acceptance(sdir, sha, "report-c.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-two1", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("no exclusive post-close replacement" in m for m in acc["missing"]))

    def test_fail_written_before_done_and_closed_still_blocks_despite_replacement_pass(self) -> None:
        sdir, report = self._setup_ui_stage("ui-failc", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-failc", "ui-a", "report-a.md", verdict="VERDICT: FAIL", post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-failc", "ui-b", "report-b.md", verdict="VERDICT: PASS", post_done=True)
        self._write_states_acceptance(sdir, sha, "report-b.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-failc", report, sha)
        self.assertEqual(rc, 1)
        fail_rev = next(c for c in res["checks"] if c["name"] == "unaddressed_fail_reviews")
        self.assertFalse(fail_rev["pass"])
        self.assertTrue(any(u["worker_id"] == "ui-a" for u in fail_rev["unaddressed"]))

    def test_ui_review_name_cannot_be_reused_in_same_round_including_dry_run_and_non_ui(self) -> None:
        sdir, _ = self._setup_ui_stage("ui-reuse", states=["home"])
        self._dispatch_ui_review("ui-reuse", "ui-r1-a", "report-ui-a.md", verdict="VERDICT: FAIL", post_done=True)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-r1-a", "--skip-backend"), 0)

        before_state = self.repo.load_state()["stages"]["ui-reuse"]
        before_counts = dict(before_state.get("dispatch_counts") or {})
        before_pending = dict(before_state.get("pending_dispatches") or {})

        ui_brief = sdir / "brief-ui-review.md"
        code_brief = sdir / "brief-code.md"
        code_brief.write_text("# Code Review\n", encoding="utf-8")

        for idx, extra in enumerate([
            ["--brief", str(ui_brief), "--report", str(sdir / "report-ui-a2.md")],
            ["--brief", str(ui_brief), "--report", str(sdir / "report-ui-a3.md"), "--dry-run"],
            ["--brief", str(code_brief), "--report", str(sdir / "report-code-a.md")],
        ]):
            out = Path(self.tmp.name) / f"reuse_{idx}.json"
            with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                    mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
                rc = self.run_cli(
                    "dispatch", "--stage", "ui-reuse", "--role", "review",
                    "--name", "ui-r1-a", *extra, "--output", str(out),
                )
            self.assertEqual(rc, 1)
            res = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(res["error_code"], "UI_REVIEW_NAME_REUSE")

        after_state = self.repo.load_state()["stages"]["ui-reuse"]
        self.assertEqual(after_state.get("dispatch_counts") or {}, before_counts)
        self.assertEqual(after_state.get("pending_dispatches") or {}, before_pending)

    def test_report_deleted_after_done_requires_close_and_replacement_then_passes(self) -> None:
        sdir, report = self._setup_ui_stage("ui-lost", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        rep_a = self._dispatch_ui_review("ui-lost", "ui-a", "report-a.md", verdict="VERDICT: PASS", post_done=True)
        rep_a.unlink()
        self._write_states_acceptance(sdir, sha, "report-a.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        self.assertEqual(self._gate("ui-lost", report, sha)[0], 1)

        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-lost", "ui-b", "report-b.md", verdict="VERDICT: PASS", post_done=True)
        self._write_states_acceptance(sdir, sha, "report-b.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-lost", report, sha)
        self.assertEqual(rc, 0)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-a" in n and "ui-b" in n for n in acc["notes"]))

    def test_non_user_visible_second_missing_review_report_unchanged(self) -> None:
        _, report = self._setup_ui_stage("non-uv2", user_visible=False)
        sha = self._commit({"app.py": "x = 1\n"})
        self._dispatch_ui_review("non-uv2", "rev-a", "report-rev-a.md", brief_name="brief-code.md")
        self._dispatch_ui_review("non-uv2", "rev-b", "report-rev-b.md", verdict=None, brief_name="brief-code.md", post_done=False)
        rc, res = self._gate("non-uv2", report, sha)
        self.assertEqual(rc, 0)
        self.assertIsNone(next((c for c in res["checks"] if c["name"] == "user_visible_acceptance"), None))

    def test_legacy_members_missing_new_fields_do_not_raise_and_block_conservatively(self) -> None:
        sdir, report = self._setup_ui_stage("ui-legacy", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        ui_brief = sdir / "brief-ui-review.md"
        ui_brief.write_text("# UI\n", encoding="utf-8")
        rep_ok = sdir / "report-ok.md"
        rep_ok.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
        members = self.repo.load_members()
        members.setdefault("workers", {})["ui-old-ok"] = {
            "stage": "ui-legacy", "kind": "review", "attempt": 1, "round": 1,
            "brief_path": str(ui_brief), "report_path": str(rep_ok),
        }
        self.repo.save_members(members)
        self._write_states_acceptance(sdir, sha, "report-ok.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        self.assertEqual(self._gate("ui-legacy", report, sha)[0], 0)

        # Closed legacy orphan lacking closed_dispatch_seq is conservatively blocked without exception.
        members["workers"]["ui-old-orphan"] = {
            "stage": "ui-legacy", "kind": "review", "attempt": 1, "round": 1,
            "brief_path": str(ui_brief), "report_path": str(sdir / "report-absent.md"),
            "status": "closed",
        }
        members["workers"]["ui-new-ok"] = {
            "stage": "ui-legacy", "kind": "review", "attempt": 1, "round": 1,
            "brief_path": str(ui_brief), "report_path": str(rep_ok),
            "status": "ready", "done_seq": 10, "dispatch_seq": 5,
        }
        self.repo.save_members(members)
        rc, res = self._gate("ui-legacy", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-old-orphan" in m and "missing closed_dispatch_seq" in m for m in acc["missing"]))

    def test_active_reviewer_with_pass_written_but_no_done_post_blocks(self) -> None:
        sdir, report = self._setup_ui_stage("ui-actpass", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-actpass", "ui-r1-a", "report-ui-a.md", verdict="VERDICT: PASS", post_done=True)
        rep_b = self._dispatch_ui_review("ui-actpass", "ui-r1-b", "report-ui-b.md", verdict="VERDICT: PASS", post_done=False)
        self._write_states_acceptance(sdir, sha, "report-ui-a.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-actpass", report, sha)
        self.assertEqual(rc, 1)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-r1-b" in m and "still active without done post" in m for m in acc["missing"]))

        self.assertEqual(self.run_cli("post", "--as", "ui-r1-b", "--to", "router", "--kind", "done", "--file", str(rep_b)), 0)
        self.assertEqual(self._gate("ui-actpass", report, sha)[0], 0)

    def test_redundant_close_worker_preserves_closed_dispatch_seq(self) -> None:
        sdir, report = self._setup_ui_stage("ui-reclose", states=["home"])
        sha = self._commit({"ui.html": "v1\n"})
        self._dispatch_ui_review("ui-reclose", "ui-a", "report-a.md", verdict=None, post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self._dispatch_ui_review("ui-reclose", "ui-b", "report-b.md", verdict="VERDICT: PASS", post_done=True)
        # Redundant close-worker on A after B was dispatched must not clobber A's closed_dispatch_seq.
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-a", "--skip-backend"), 0)
        self._write_states_acceptance(sdir, sha, "report-b.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        rc, res = self._gate("ui-reclose", report, sha)
        self.assertEqual(rc, 0)
        acc = next(c for c in res["checks"] if c["name"] == "user_visible_acceptance")
        self.assertTrue(any("ui-a" in n and "ui-b" in n for n in acc["notes"]))

    def test_round2_ignores_round1_closed_orphans_and_allows_name_reuse(self) -> None:
        sdir, report = self._setup_ui_stage("ui-rndiso", states=["home"])
        self._commit({"ui.html": "v1\n"})
        # Two unreplaced closed orphans in round 1 stay in members.json across next-round.
        self._dispatch_ui_review("ui-rndiso", "ui-r1-o1", "report-r1-o1.md", verdict=None, post_done=False)
        self._dispatch_ui_review("ui-rndiso", "ui-r1-o2", "report-r1-o2.md", verdict=None, post_done=False)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-r1-o1", "--skip-backend"), 0)
        self.assertEqual(self.run_cli("close-worker", "--worker", "ui-r1-o2", "--skip-backend"), 0)

        ruling = sdir / "ruling_r1.md"
        ruling.write_text("# Ruling R1\n", encoding="utf-8")
        self.assertEqual(self.run_cli("next-round", "--stage", "ui-rndiso", "--ruling", str(ruling)), 0)
        (sdir / "logs" / "r2_test.log").write_text("ok\nexit=0\n", encoding="utf-8")
        sha2 = self._commit({"ui.html": "v2\n"})

        # Round 2 single PASS worker passes even though round 1 has two unreplaced closed orphans.
        self._dispatch_ui_review("ui-rndiso", "ui-r2-ok", "report-r2-ok.md", verdict="VERDICT: PASS", post_done=True)
        self._write_states_acceptance(sdir, sha2, "report-r2-ok.md", [
            {"state": "home", "screenshot": "shots/h.png", "expected": "ok", "actual": "ok", "pass": True},
        ])
        self.assertEqual(self._gate("ui-rndiso", report, sha2)[0], 0)

        # Round 2 may reuse a worker name used by a round 1 ui-review.
        ui_brief = sdir / "brief-ui-review.md"
        with mock.patch("sa.commands.run_cmd", return_value=_ok("started\n")), \
                mock.patch("sa.commands.ensure_watcher", return_value={"started": False, "reason": "mocked"}):
            rc_reuse = self.run_cli(
                "dispatch", "--stage", "ui-rndiso", "--role", "review",
                "--name", "ui-r1-o1", "--brief", str(ui_brief),
                "--report", str(sdir / "report-r2-reused.md"), "--dry-run",
            )
        self.assertEqual(rc_reuse, 0)


if __name__ == "__main__":
    unittest.main()
