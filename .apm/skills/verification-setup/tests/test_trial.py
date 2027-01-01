"""The trial of draft settings on merged changes, and the files the skill copies into a project."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL.parent / "superagent" / "scripts"))

from sa.engine_version import CHECKOUT, pins  # noqa: E402


class Trial(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.write("go.mod", "module x\n")
        self.write("lib/api.go", "package lib\n\nfunc Open() {}\n\nfunc Close() {}\n")
        self.write("login/key.go", "package login\n")
        self.save("start")
        self.write("lib/api.go", "package lib\n\nfunc Open() {}\n")
        self.save("refactor: drop Close (#1)")
        self.git("switch", "-q", "-c", "topic")
        self.write("login/key.go", "package login\n\nvar a = 1\n")
        self.save("login")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #2", "topic")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root, check=True, capture_output=True)

    def write(self, path: str, text: str) -> None:
        (self.root / path).parent.mkdir(exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8", newline="\n")

    def save(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def trial(self, *args: str) -> str:
        return subprocess.run([sys.executable, str(SKILL / "scripts" / "trial.py"), "--branch", "main", *args], cwd=self.root, check=True,
                              capture_output=True, encoding="utf-8", env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}).stdout

    def test_a_project_without_settings_is_tried_with_its_preset(self) -> None:
        out = self.trial("--flags")
        self.assertIn("high risk 1/2, tamper 0/2, probe 1/2", out)
        self.assertIn("lib/api.go no longer has Close", out)

    def test_a_draft_is_applied_before_it_is_merged(self) -> None:
        self.write("draft.yaml", "preset: go\nhigh_risk_paths:\n  - 'login/**'\n")
        rule = {"paths": ["login/**"], "added_lines": "var", "ask": "?", "run": "true"}
        self.write("draft.json", json.dumps({"classes": {"leaks": {"mistake": "x", "rule": rule}}, "cases": []}))
        out = self.trial("--config", "draft.yaml", "--register", "draft.json")
        for line in ("high risk 2/2", "high_risk_paths: 1", "removed_lines: 1", "leaks: 1"):
            self.assertIn(line, out)


class Assets(unittest.TestCase):
    def test_every_job_that_runs_the_engine_gets_it_first(self) -> None:
        text = (SKILL / "assets/.github/workflows/post-merge.yml").read_text(encoding="utf-8")
        jobs = [j for j in re.split(r"^  (?=[\w-]+:$)", text, flags=re.M) if "verify_engine.py" in j]
        self.assertEqual(len(jobs), 3)
        for job in jobs:
            self.assertEqual(len(pins({"x": job})), 1)
            self.assertLess(job.index(f"path: {CHECKOUT}"), job.index("verify_engine.py"))
        self.assertIn(f"{CHECKOUT}/\n", (SKILL / "assets/gitignore.template").read_text(encoding="utf-8"))
        self.assertIn("/.github/workflows/ ", (SKILL / "assets/.github/CODEOWNERS").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
