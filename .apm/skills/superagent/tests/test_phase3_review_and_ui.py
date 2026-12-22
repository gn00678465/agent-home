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

from sa.commands import default_review_brief_text, read_base_file, resolve_review_rules_ref  # noqa: E402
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

    def test_valid_base_reads_base_review_md_and_ignores_working_tree_tampering(self) -> None:
        (self.proj / "REVIEW.md").write_text("# Tampered PR Rules\n", encoding="utf-8")
        ref, content = read_base_file(self.proj, self.main_sha, "REVIEW.md")
        self.assertEqual(ref, self.main_sha)
        self.assertIsNotNone(content)
        self.assertIn("P0 rule from main", content or "")
        self.assertNotIn("Tampered", content or "")

    def test_valid_base_missing_file_returns_none_not_error(self) -> None:
        ref, content = read_base_file(self.proj, self.main_sha, "NONEXISTENT_REVIEW.md")
        self.assertEqual(ref, self.main_sha)
        self.assertIsNone(content)

    def test_invalid_base_raises_and_dispatch_fails_with_invalid_base_ref(self) -> None:
        with self.assertRaises(ValueError):
            resolve_review_rules_ref(self.proj, "deadbeef12345678")
        with self.assertRaises(ValueError):
            read_base_file(self.proj, "deadbeef12345678", "REVIEW.md")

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

        ref, fell_back = resolve_review_rules_ref(self.proj, unmerged_sha)
        self.assertTrue(fell_back)
        self.assertEqual(ref, "main")

        read_ref, content = read_base_file(self.proj, unmerged_sha, "REVIEW.md")
        self.assertEqual(read_ref, "main")
        self.assertIn("P0 rule from main", content or "")
        self.assertNotIn("Weakened", content or "")

        text = default_review_brief_text("s-stack", {"base": unmerged_sha, "attempt": 1, "round": 1, "goal": "g"}, self.proj)
        self.assertIn("git show main:REVIEW.md", text)
        self.assertIn("未合併分支", text)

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


if __name__ == "__main__":
    unittest.main()
