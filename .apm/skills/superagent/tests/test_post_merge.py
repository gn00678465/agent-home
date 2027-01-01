from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from sa import engine, post_merge  # noqa: E402

TEMPLATE = SKILL.parent / "verification-setup" / "assets" / ".github" / "workflows" / "post-merge.yml"

REPO = "o/r"


VERIFY_YAML = """preset: go
tamper_test_files:
  - '*.test'
tamper_functions:
  - '^test (\\w+)'
tamper_assertions:
  - 'check'
"""


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        root = Path(tmp.name)
        env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GITHUB_STEP_SUMMARY": ""}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.git(root, "init", "-q", "--bare", "-b", "main", "remote.git")
        self.git(root, "clone", "-q", "remote.git", "work")
        self.work = root / "work"
        os.chdir(self.work)
        self.write("a.txt", "one\n")
        self.git(".", "switch", "-q", "-C", "main")
        self.save("first")
        self.parent = self.git(".", "rev-parse", "HEAD")
        self.git(".", "switch", "-q", "-c", "topic")
        self.write("a.txt", "two\n")
        self.save("topic")
        self.git(".", "switch", "-q", "main")
        self.git(".", "merge", "-q", "--no-ff", "-m", "Merge pull request #7", "topic")
        self.git(".", "push", "-q", "origin", "main")
        self.sha = self.git(".", "rev-parse", "HEAD")
        self.calls: list[tuple[str, ...]] = []
        self.parent_ci = "success"
        self.second_ci = "failure"
        self.reruns = 0
        self.issues: list[dict[str, str]] = []
        self.can_open_pulls = True
        real = post_merge.run

        def fake(*args: str) -> subprocess.CompletedProcess[str]:
            return self.gh(*args) if args[0] == "gh" else real(*args)

        for name, value in (("run", fake), ("POLL_SECONDS", 0)):
            patch = mock.patch.object(post_merge, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, folder: str | Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, encoding="utf-8").stdout.strip()

    def write(self, path: str, text: str) -> None:
        Path(path).write_text(text, encoding="utf-8", newline="\n")

    def save(self, message: str) -> None:
        self.git(".", "add", "-A")
        self.git(".", "commit", "-q", "-m", message)

    def gh(self, *args: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        code, out = 0, ""
        if args[1] == "api":
            path = args[2]
            if path.endswith("/actions/runs/5"):
                again = self.reruns > 0
                out = {"status": "completed", "run_attempt": 1 + self.reruns, "conclusion": self.second_ci if again else "failure",
                       "head_sha": self.sha, "html_url": "https://run/5", "path": ".github/workflows/ci.yml"}
            elif "/runs/5/jobs" in path:
                out = {"jobs": [{"name": "windows-tests", "conclusion": "failure"}, {"name": "g1-gate", "conclusion": "success"}]}
            elif path.endswith("/pulls"):
                out = [{"number": 7, "merge_commit_sha": self.sha}]
            elif "/workflows/ci.yml/runs" in path:
                assert self.parent in path
                out = {"workflow_runs": [{"conclusion": self.parent_ci}] if self.parent_ci else []}
            out = json.dumps(out)
        elif args[1:3] == ("run", "rerun"):
            self.reruns += 1
        elif args[1:3] == ("issue", "list"):
            out = json.dumps(self.issues)
        elif args[1:3] == ("pr", "create"):
            code, out = (0, "https://pull/8") if self.can_open_pulls else (1, "")
        elif args[1:3] == ("issue", "comment"):
            self.issues[-1]["body"] += "\n" + args[args.index("--body") + 1]
        elif args[1:3] == ("issue", "create"):
            self.issues.append({"title": args[args.index("--title") + 1], "url": "https://issue/9", "body": args[args.index("--body") + 1]})
            out = "https://issue/9"
        return subprocess.CompletedProcess(args, code, out, "")

    def made(self, *verb: str) -> list[tuple[str, ...]]:
        return [c for c in self.calls if c[1:3] == verb]

    def remote_branches(self) -> str:
        return self.git(".", "ls-remote", "--heads", "origin")


class Watch(Case):
    def test_a_failure_that_passes_on_the_second_attempt_reverts_nothing(self) -> None:
        self.second_ci = "success"
        self.assertEqual(post_merge.watch(REPO, "5", 60), 0)
        self.assertEqual((self.made("pr", "create"), self.issues), ([], []))
        self.assertNotIn("revert/", self.remote_branches())

    def test_two_failures_open_a_revert_and_merge_nothing(self) -> None:
        self.assertEqual(post_merge.watch(REPO, "5", 60), 1)
        self.assertEqual((len(self.made("pr", "create")), self.made("pr", "merge")), (1, []))
        self.assertIn("refs/heads/revert/pr-7", self.remote_branches())
        self.assertEqual(self.git(".", "diff", "--stat", self.parent, "origin/revert/pr-7"), "")
        self.assertEqual(self.git(".", "rev-parse", "origin/main"), self.sha)
        self.assertIn("### Caused by\n\n#7", self.issues[0]["body"])

    def test_only_a_second_failure_counts(self) -> None:
        for result in ("cancelled", "timed_out", "action_required", None):
            with self.subTest(result):
                self.second_ci = result
                self.assertEqual(post_merge.watch(REPO, "5", 60), 1)
                self.assertEqual((self.made("pr", "create"), self.issues), ([], []))
                self.assertNotIn("revert/", self.remote_branches())

    def test_the_wait_ends(self) -> None:
        with mock.patch.object(post_merge, "must", wraps=post_merge.must):
            self.reruns = -1
            with self.assertRaises(SystemExit):
                post_merge.finished(REPO, "5", 1, 0)


class Anomaly(Case):
    def anomaly(self) -> int:
        return post_merge.anomaly(REPO, self.sha, "smoke failed", "https://run/5", "ci.yml")

    def test_a_repository_that_forbids_pull_requests_gets_a_link(self) -> None:
        self.can_open_pulls = False
        self.assertEqual(self.anomaly(), 1)
        self.assertIn("https://github.com/o/r/compare/main...revert/pr-7?expand=1", self.issues[0]["body"])

    def test_no_revert_when_the_commit_before_was_not_good(self) -> None:
        for state in ("failure", None):
            with self.subTest(state):
                self.parent_ci, self.issues = state, []
                self.anomaly()
                self.assertEqual(self.made("pr", "create"), [])
                self.assertIn("the cause may be older", self.issues[0]["body"])
                self.assertNotIn("revert/", self.remote_branches())

    def test_a_conflict_is_reported_and_leaves_no_branch(self) -> None:
        self.write("a.txt", "three\n")
        self.save("later")
        self.anomaly()
        self.assertIn("conflicts", self.issues[0]["body"])
        self.assertNotIn("revert/", self.remote_branches())
        self.assertEqual(self.git(".", "status", "--porcelain"), "")

    def test_the_revert_explains_the_tests_it_takes_back(self) -> None:
        Path("verification").mkdir()
        self.write("VERIFY.yaml", VERIFY_YAML)
        self.save("rules")
        self.parent = self.git(".", "rev-parse", "HEAD")
        self.write("new.test", "check\n")
        self.save("feature")
        self.git(".", "push", "-q", "origin", "main")
        self.sha = self.git(".", "rev-parse", "HEAD")
        self.anomaly()
        message = self.git(".", "log", "-1", "--format=%B", "origin/revert/pr-7")
        self.assertIn("Test-Change-Reason: new.test -- revert: #7", message)
        self.assertIn("Escaped: none -- it is recorded as https://issue/9", message)

    def test_the_same_anomaly_is_recorded_once(self) -> None:
        self.anomaly()
        self.anomaly()
        self.assertEqual((len(self.issues), len(self.made("pr", "create"))), (1, 1))


class Incident(Case):
    def register(self, **case: object) -> None:
        Path("verification").mkdir(exist_ok=True)
        self.write("VERIFY.yaml", VERIFY_YAML)
        self.write("keep.test", "test keeps_files\ncheck\n")
        entry = {"id": "7", "pull_request": 7, "class": "deletes", "found": "user", "status": "fixed", "problem": "it deleted a file",
                 "tests": [{"path": "keep.test", "name": "keeps_files"}], **case}
        self.write("verification/replay.json", json.dumps({"classes": {"deletes": {"mistake": "it deletes what it did not write"}}, "cases": [entry]}))
        self.save("register")

    def close(self, title: str = "[Incident] #7 broke main", state: str = "completed") -> str:
        self.calls.clear()
        post_merge.incident_closed(REPO, {"issue": {"number": 9, "title": title, "state_reason": state}})
        return " ".join(a for c in self.made("issue", "reopen") for a in c)

    def test_it_stays_open_until_the_register_has_a_finished_case(self) -> None:
        for case, reason in (({}, "no case has incident 9"), ({"incident": 9, "status": "open"}, "7 is still open"),
                             ({"incident": 9, "tests": []}, "names no test"), ({"incident": 9, "class": "other"}, "there is no class other")):
            with self.subTest(reason):
                self.register(**case)
                self.assertIn(reason, self.close())
        self.register(incident=9)
        self.assertEqual(self.close(), "")

    def test_what_is_no_incident_may_close(self) -> None:
        self.register()
        self.assertEqual((self.close(state="not_planned"), self.close("Install fails")), ("", ""))


class Commands(Case):
    """CI reaches all of this through one script, with the lines of the workflow template."""

    def test_the_lines_of_the_template_reach_their_function(self) -> None:
        text = re.sub(r"\\\n\s*", "", TEMPLATE.read_text(encoding="utf-8"))
        lines = re.findall(r"verify_engine\.py (post-merge .*)$", text, re.M)
        event = Path("../event.json").resolve()
        event.write_text(json.dumps({"issue": {"number": 9}}), encoding="utf-8")
        values = {"$GITHUB_SHA": self.sha, "$RUN_ID": "5", "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID": "https://run/5"}
        reached = []
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": REPO, "GITHUB_EVENT_PATH": str(event)}), \
                mock.patch.object(post_merge, "watch", lambda *a: reached.append(("watch", *a)) or 0), \
                mock.patch.object(post_merge, "anomaly", lambda *a: reached.append(("anomaly", *a)) or 1), \
                mock.patch.object(post_merge, "incident_closed", lambda *a: reached.append(("incident", *a)) or 0):
            codes = [engine.main([values.get(a, a) for a in shlex.split(line)]) for line in lines]
        self.assertEqual(codes, [1, 0, 0])
        self.assertEqual(reached, [("anomaly", REPO, self.sha, "the run of the real program failed", "https://run/5", "post-merge.yml"),
                                   ("watch", REPO, "5", 300 * 60), ("incident", REPO, {"issue": {"number": 9}})])


if __name__ == "__main__":
    unittest.main()
