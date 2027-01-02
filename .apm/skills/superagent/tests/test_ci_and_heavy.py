"""CI results stand in for local checks (verify-gate `ci`), and heavy commands run one at a time per machine."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent / "scripts"
for p in (str(SCRIPTS_DIR), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import sa.stage  # noqa: E402
from sa.stage import GITHUB_SLUG_RE, check_ci  # noqa: E402
from test_superagent import Base  # noqa: E402

SUPERAGENT = SCRIPTS_DIR / "superagent.py"


class CiGate(Base):
    def setUp(self) -> None:
        super().setUp()
        self.sha = self.head_sha()
        self.brief = self.repo.stage_dir("s1") / "brief.md"
        self.rec = self.repo.load_state()["stages"]["s1"]
        self.declare("linux\nwindows")

    def declare(self, body: str | None) -> None:
        block = "" if body is None else f"```ci\n{body}\n```"
        self.brief.write_text(re.sub(r"```ci\n.*?```", "", self.brief.read_text(encoding="utf-8"), flags=re.S) + "\n" + block,
                              encoding="utf-8")

    def check(self, runs: list[tuple[str, str, str | None]] | None, commit: str | None = None) -> dict:
        real, self.asked = sa.stage.run_cmd, []

        def fake(argv: list[str], **kw: object) -> dict:
            if argv[0] != "gh":
                return real(argv, **kw)
            self.asked.append(next(a for a in argv if a.startswith("repos/")))
            if runs is None:
                return {"ok": False, "stdout": "", "stderr": "HTTP 502"}
            return {"ok": True, "stdout": "\n".join(json.dumps(r) for r in runs), "stderr": ""}

        with mock.patch("sa.stage.run_cmd", side_effect=fake):
            return check_ci(self.repo, self.rec, commit or self.sha)

    def test_all_listed_jobs_green_passes_and_asks_for_the_full_sha(self) -> None:
        ok = [("linux", "completed", "success"), ("windows", "completed", "success"), ("linux", "completed", "success")]
        self.assertTrue(self.check(ok, commit=self.sha[:8])["pass"])
        self.assertIn(f"repos/own/demo/commits/{self.sha}/check-runs", self.asked[0])

    def test_every_other_outcome_of_a_listed_job_fails(self) -> None:
        for status, conclusion in (("completed", "failure"), ("completed", "cancelled"), ("completed", "skipped"),
                                   ("completed", "neutral"), ("completed", "timed_out"), ("completed", "action_required"),
                                   ("completed", "stale"), ("in_progress", None), ("queued", None)):
            with self.subTest(status=status, conclusion=conclusion):
                green = [("linux", "completed", "success"), ("windows", "completed", "success")]
                self.assertFalse(self.check([*green, ("windows", status, conclusion)])["pass"])

    def test_missing_job_no_run_and_unreadable_api_fail(self) -> None:
        self.assertIn("windows: no run", "\n".join(self.check([("linux", "completed", "success")])["hint"]))
        self.assertFalse(self.check([])["pass"])
        self.assertIn("HTTP 502", "\n".join(self.check(None)["hint"]))

    def test_unlisted_job_may_skip_but_not_fail(self) -> None:
        green = [("linux", "completed", "success"), ("windows", "completed", "success")]
        self.assertTrue(self.check([*green, ("release", "completed", "skipped")])["pass"])
        self.assertFalse(self.check([*green, ("lint", "completed", "failure")])["pass"])

    def test_block_rules(self) -> None:
        for body in ("", "# only a comment", "none", "none:", "none: 沒有 CI\nlinux"):
            with self.subTest(body=body):
                self.declare(body)
                self.assertFalse(self.check([("linux", "completed", "success")])["pass"])
        self.declare(None)
        self.assertFalse(self.check([])["pass"])
        self.declare("none：專案沒有 CI")
        res = self.check(None)
        self.assertTrue(res["pass"])
        self.assertIn("本機", res["notes"][0])
        self.assertEqual(self.asked, [])

    def test_stage_from_before_this_check_still_passes(self) -> None:
        self.declare(None)
        self.rec.pop("ci_required")
        self.assertTrue(self.check(None)["pass"])

    def test_non_github_origin_fails(self) -> None:
        subprocess.run(["git", "-C", str(self.proj), "remote", "set-url", "origin", "http://192.168.0.2:13000/own/demo.git"], check=True)
        self.assertFalse(self.check([("linux", "completed", "success"), ("windows", "completed", "success")])["pass"])

    def test_verify_gate_commit_runs_the_check(self) -> None:
        self.brief.write_text(self.brief.read_text(encoding="utf-8").replace("```scope\n```", "```scope\n**\n```"), encoding="utf-8")
        report, logs = self.repo.stage_dir("s1") / "r.md", self.repo.stage_dir("s1") / "logs"
        report.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        (logs / "test.log").write_text("exit=0\n", encoding="utf-8")
        gate = ("verify-gate", "--stage", "s1", "--report", str(report), "--marker", "IMPL DONE", "--commit", self.sha)
        for ok, rc in ((False, 1), (True, 0)):
            with mock.patch("sa.stage.check_ci", return_value={"name": "ci", "pass": ok}):
                self.assertEqual(self.run_cli(*gate), rc)
            self.assertIs(self.repo.load_state()["stages"]["s1"]["last_gate"]["pass"], ok)

    def test_github_remote_forms(self) -> None:
        for url in ("https://github.com/o/r.git", "https://github.com/o/r", "git@github.com:o/r.git",
                    "ssh://git@github.com/o/r.git", "ssh://git@github.com:22/o/r", "https://tok@github.com/o/r/"):
            self.assertEqual(GITHUB_SLUG_RE.search(url)[1], "o/r", url)
        for url in ("https://notgithub.com/o/r", "https://gitlab.com/o/r.git", "https://github.com.evil.x/o/r", ""):
            self.assertIsNone(GITHUB_SLUG_RE.search(url), url)


class Heavy(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {**os.environ, "SUPERAGENT_HOME": str(self.root)}
        self.env.pop("SUPERAGENT_HEAVY_HELD", None)

    def start(self, code: str, *opts: str, prelude: str = "pass") -> subprocess.Popen:
        """Run `heavy ... -- python -c code`; prelude patches the runner itself."""
        boot = (f"import sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); import sa.heavy as h; h.HEAVY_POLL_SEC = 0.05; "
                f"h.HEAVY_MIN_FREE_MB = 0; {prelude}; import superagent; sys.exit(superagent.main(sys.argv[1:]))")
        p = subprocess.Popen([sys.executable, "-c", boot, "heavy", "--project", str(self.root), *opts, "--", sys.executable, "-c", code],
                             env=self.env, stderr=subprocess.PIPE, text=True)
        self.addCleanup(p.stderr.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def wait_for(self, name: str) -> Path:
        path, end = self.root / name, time.monotonic() + 20
        while not path.exists():
            self.assertLess(time.monotonic(), end, f"{name} never appeared")
            time.sleep(0.02)
        return path

    def log(self) -> list[dict]:
        return [json.loads(ln) for ln in (self.root / ".superagent" / "heavy" / "runs.jsonl").read_text(encoding="utf-8").splitlines()]

    def span(self, n: int) -> str:
        return (f"import time, pathlib; a = time.time(); time.sleep(0.4); "
                f"pathlib.Path({str(self.root)!r}, 'span{n}').write_text(f'{{a}} {{time.time()}}')")

    def test_commands_never_overlap_and_all_run(self) -> None:
        procs = [self.start(self.span(i)) for i in range(4)]
        self.assertEqual([p.wait(60) for p in procs], [0] * 4)
        spans = sorted(tuple(map(float, (self.root / f"span{i}").read_text().split())) for i in range(4))
        for (_, end), (begin, _) in zip(spans, spans[1:]):
            self.assertGreaterEqual(begin, end)
        self.assertEqual(len(self.log()), 4)
        self.assertGreater(max(e["wait_sec"] for e in self.log()), 0.3)

    def test_exit_code_and_arguments_pass_through(self) -> None:
        p = self.start("import sys; sys.exit(7)")
        self.assertEqual(p.wait(30), 7)
        self.assertEqual(self.log()[0]["exit"], 7)

    def test_killed_holder_frees_the_lock_without_two_running_at_once(self) -> None:
        beat = self.root / "beat"
        grandchild = (f"import time, pathlib; p = pathlib.Path({str(beat)!r}); end = time.time() + 6\n"
                      "while time.time() < end: p.write_text(repr(time.time())); time.sleep(0.02)")
        for _ in range(3):
            beat.unlink(missing_ok=True)
            holder = self.start(f"import subprocess, sys; subprocess.run([sys.executable, '-c', {grandchild!r}])")
            self.wait_for("beat")
            nxt = self.start(f"import time, pathlib; b = pathlib.Path({str(beat)!r}); t = time.time(); time.sleep(0.5); "
                             "last = b.stat().st_mtime; raise SystemExit(3 if last > t + 0.05 else 0)")
            time.sleep(0.3)
            self.assertIsNone(nxt.poll(), "a live holder lost its lock")
            holder.kill()
            holder.wait()
            self.assertEqual(nxt.wait(30), 0, "the killed holder's test process was still running next to the new one")

    @unittest.skipUnless(sys.platform == "win32", "only Windows gives each sandbox its own account")
    def test_every_sandbox_may_use_the_lock_another_one_made(self) -> None:
        root = self.root / ".superagent" / "heavy"
        root.mkdir(parents=True)
        for name in ("lock", "owner", "runs.jsonl"):
            (root / name).touch()
            # As the file of an earlier sandbox looks to a new one: no entry that lets it in.
            subprocess.run(["icacls", str(root / name), "/inheritance:r", "/grant", "*S-1-5-18:F"], check=True, capture_output=True)
        with self.assertRaises(PermissionError):
            open(root / "lock", "a+b").close()
        self.assertEqual(self.start("pass").wait(30), 0)
        for name in ("lock", "owner", "runs.jsonl"):
            subprocess.run(["icacls", str(root / name), "/save", str(self.root / "acl")], check=True, capture_output=True)
            self.assertIn(";;;WD)", (self.root / "acl").read_text(encoding="utf-16-le"))  # WD: everyone

    def test_a_lock_that_cannot_be_opened_says_what_to_do(self) -> None:
        ran = self.root / "ran"
        p = self.start(f"import pathlib; pathlib.Path({str(ran)!r}).touch()",
                       prelude="h.open = lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, 'Permission denied'))")
        self.assertEqual((p.wait(30), ran.exists()), (77, False))
        self.assertIn("HEAVY_LOCK_DENIED", p.stderr.read())

    def test_wait_is_bounded_and_runs_nothing(self) -> None:
        ready, ran = self.root / "ready", self.root / "ran"
        holder = self.start(f"import time, pathlib; pathlib.Path({str(ready)!r}).touch(); time.sleep(30)")
        self.wait_for("ready")
        p = self.start(f"import pathlib; pathlib.Path({str(ran)!r}).touch()", "--wait-timeout", "0.3")
        self.assertEqual(p.wait(30), 75)
        self.assertFalse(ran.exists())
        self.assertIn(f"pid {holder.pid}", p.stderr.read())

    def test_low_memory_waits_without_holding_the_lock(self) -> None:
        ran = self.root / "ran"
        starved = self.start(f"import pathlib; pathlib.Path({str(ran)!r}).touch()", "--wait-timeout", "4",
                             prelude="h.HEAVY_MIN_FREE_MB = 10**9")
        time.sleep(1)
        self.assertEqual(self.start("pass").wait(30), 0)
        self.assertEqual(starved.wait(30), 75)
        self.assertFalse(ran.exists())

    def test_nested_call_does_not_wait_on_itself(self) -> None:
        inner = [sys.executable, str(SUPERAGENT), "heavy", "--project", str(self.root), "--wait-timeout", "5", "--",
                 sys.executable, "-c", "raise SystemExit(4)"]
        self.assertEqual(self.start(f"import subprocess, sys; sys.exit(subprocess.run({inner!r}).returncode)").wait(30), 4)

    def test_free_memory_is_measured_here(self) -> None:
        from sa.heavy import free_mb
        if sys.platform in ("win32", "linux"):
            self.assertGreater(free_mb(), 0)


if __name__ == "__main__":
    unittest.main()
