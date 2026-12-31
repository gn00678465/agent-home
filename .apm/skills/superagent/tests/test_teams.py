"""Several projects, or several Coordinators on one project: nobody may act on, or silently share, another team's records."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from sa.adaptors import LaunchRequest, get_adaptor
from sa.ade import watcher_name
from sa.store import Repo
from superagent import main
from test_superagent import Base


def git(at: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@t", *argv], check=True, capture_output=True)


class Teams(Base):
    ME, OTHER = {"ade": "hc", "ref": "t1", "session": "a"}, {"ade": "hc", "ref": "t2", "session": "b"}

    def call(self, *argv: str, who: dict | None = None, live: bool = True, project: Path | None = None) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "out.json"
        out.unlink(missing_ok=True)
        with mock.patch("sa.ade.detect_router", return_value=dict(who or self.ME)), \
                mock.patch("sa.commands.detect_router", return_value=dict(who or self.ME)), \
                mock.patch("sa.commands.is_router_live", return_value=live):
            rc = main([argv[0], "--project", str(project or self.proj), "--output", str(out), *argv[1:]])
        return rc, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def new_repo(self, *parts: str, remote: str | None = None) -> Path:
        path = Path(self.tmp.name).joinpath(*parts)
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        git(path, "commit", "-q", "--allow-empty", "-m", "x")
        if remote:
            git(path, "remote", "add", "origin", remote)
        return path

    def files(self) -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in self.repo.dir.rglob("*") if p.is_file() and p.name != ".lock"}

    def test_only_the_recorded_coordinator_may_run_its_commands(self) -> None:
        self.assertEqual(self.call("init", "--takeover")[0], 0)
        self.add_worker("w1")
        before = self.files()
        for argv in (("stage-new", "--stage", "s2", "--goal", "g"), ("mark-user-visible", "--stage", "s1"),
                     ("set-role", "--stage", "s1", "--role", "x", "--kind", "write", "--confirm"),
                     ("dispatch", "--stage", "s1", "--role", "impl"), ("close-worker", "--worker", "w1"),
                     ("next-round", "--stage", "s1", "--ruling", "x"), ("reset-stage", "--stage", "s1", "--reason", "x"),
                     ("stage-close", "--stage", "s1"), ("verify-gate", "--stage", "s1", "--report", "x", "--marker", "D"),
                     ("preflight",), ("read", "--as", "router"),
                     ("post", "--as", "router", "--to", "w1", "--kind", "note", "--text", "hi")):
            with self.subTest(argv[0]):
                rc, res = self.call(*argv, who=self.OTHER)
                self.assertEqual((rc, res["error_code"]), (2, "ROUTER_CONFLICT"))
        self.assertEqual(self.files(), before)
        # Members and read-only commands are not the Coordinator's.
        self.assertEqual(self.call("post", "--as", "w1", "--to", "router", "--kind", "note", "--text", "hi", "--no-push", who=self.OTHER)[0], 0)
        self.assertEqual(self.call("board", who=self.OTHER)[0], 0)
        self.assertEqual(self.call("stage-new", "--stage", "s2", "--goal", "g")[0], 0)

    def test_init_replaces_a_coordinator_only_when_it_is_gone_or_the_owner_says_so(self) -> None:
        none = lambda s: {"ade": "none", "ref": None, "session": s}  # noqa: E731
        for name, old, new, live, open_stage, want in (
            ("live, no stage yet", self.ME, self.OTHER, True, False, 2),
            ("offline", self.ME, self.OTHER, False, True, 0),
            ("same terminal, new session", self.ME, {**self.ME, "session": "z"}, True, True, 0),
            ("another terminal that inherited the session id", self.ME, {**self.OTHER, "session": "a"}, True, True, 2),
            ("no terminal, stages open", none("a"), self.OTHER, False, True, 2),
            ("no terminal, other session", none("a"), none("b"), False, True, 2),
            ("no terminal, nothing open", none("a"), none("b"), False, False, 0),
            ("no terminal, session never recorded", none(None), none("b"), False, True, 0),
        ):
            with self.subTest(name), self.repo.lock():
                members, state = self.repo.load_members(), self.repo.load_state()
                members["router"] = dict(old)
                state["stages"] = {"s1": {"stage": "s1", "goal": "g"}} if open_stage else {}
                self.repo.save_members(members)
                self.repo.save_state(state)
            with self.subTest(name):
                self.assertEqual(self.call("init", who=new, live=live)[0], want)
                self.assertEqual(self.repo.load_members()["router"].get("ref"), (new if want == 0 else old)["ref"])
                self.assertEqual(self.call("init", "--takeover", who=new, live=live)[0], 0)

    def test_an_open_stage_keeps_its_goal(self) -> None:
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "g"), 0)
        before = self.files()
        self.assertEqual(self.call("stage-new", "--stage", "s1", "--goal", "別的", who={"ade": "none", "ref": None})[1]["error_code"], "STAGE_EXISTS")
        self.assertEqual(self.files(), before)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s1", "--goal", "別的", "--force"), 0)

    def test_same_folder_name_without_a_remote_is_refused(self) -> None:
        one, two = self.new_repo("n1", "app"), self.new_repo("n2", "app")
        self.assertEqual(self.call("init", "--use-defaults", project=one)[0], 0)
        for argv in (("init", "--use-defaults"), ("stage-new", "--stage", "x", "--goal", "g"), ("board",)):
            rc, res = self.call(*argv, project=two)
            self.assertEqual((rc, res["error_code"]), (2, "STORE_CONFLICT"))
        self.assertEqual(self.call("board", project=one)[0], 0)
        # Its own worktree of the same folder name, and a second clone of one remote, are the same project.
        git(one, "worktree", "add", "-q", str(Path(self.tmp.name) / "wt" / "app"), "-b", "w")
        self.assertEqual(self.call("board", project=Path(self.tmp.name) / "wt" / "app")[0], 0)
        clone = self.new_repo("clone", remote="git@github.com:own/demo.git")
        self.assertEqual(self.call("board", project=clone, who={"ade": "none", "ref": None})[0], 0)

    def test_members_stay_inside_the_project(self) -> None:
        self.head_sha()
        lib = self.new_repo("lib", remote="git@github.com:own/lib.git")
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "native", "--cli", "claude", "--confirm")
        me = {"ade": "none", "ref": None}
        for extra in ((), ("--create-worktree-branch", "feat/x")):
            target = lib / ".worktree" / "x" if extra else lib
            rc, res = self.call("dispatch", "--stage", "s1", "--role", "impl", "--allow-cli-default", "--worktree", str(target), *extra, who=me)
            self.assertEqual((rc, res["error_code"], res["belongs_to"]), (1, "FOREIGN_WORKTREE", str(lib.resolve())))
        self.assertFalse((lib / ".worktree").exists())
        # A folder outside any repository is fine for a new worktree, and so is the project's own one.
        for n, target in enumerate((Path(self.tmp.name) / "wt" / "a", self.proj / ".worktree" / "b")):
            rc, res = self.call("dispatch", "--stage", "s1", "--role", "impl", "--allow-cli-default", "--name", f"m{n}",
                                "--worktree", str(target), "--create-worktree-branch", f"feat/{n}", who=me)
            self.assertEqual(rc, 0, res)

    def test_terminal_names_differ_between_projects(self) -> None:
        def name(store: str, wid: str) -> str:
            req = LaunchRequest(wid=wid, role="impl", stage="s", workdir=self.proj, prompt_file=Path(f"/{store}/{wid}.prompt.md"),
                                instructions="", cli="claude", model="opus", effort="high")
            plan = get_adaptor("hc").launch(req)
            shown = plan.command[plan.command.index("--name") + 1]
            self.assertEqual(shown, plan.terminal)
            self.assertRegex(shown, r"^[a-z0-9_-]{1,32}$")
            return shown
        self.assertNotEqual(name("a", "impl-ui"), name("b", "impl-ui"))
        self.assertNotEqual(name("a", "x" * 31 + "1"), name("a", "x" * 31 + "2"))
        self.assertEqual(name("a", "impl-ui"), name("a", "impl-ui"))
        with mock.patch("sa.ade.default_home", return_value=self.home.resolve()):
            repos = [Repo(self.new_repo(n, remote=f"https://x.test/some-long-group/project-name/{n}.git")) for n in ("web", "api")]
            self.assertNotEqual(*map(watcher_name, repos))
            self.assertEqual(watcher_name(self.repo), "sa-watch-own-demo")

    def test_a_failed_launch_is_recorded_until_one_succeeds(self) -> None:
        self.head_sha()
        me = {"ade": "none", "ref": None}
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "hc", "--cli", "claude",
                     "--model", "opus", "--effort", "high", "--confirm")
        for result, want in (({"ok": False, "stdout": "", "stderr": "名稱已被使用"}, "名稱已被使用"),
                             ({"ok": True, "stdout": '{"address": "t9"}', "stderr": ""}, None)):
            with mock.patch("sa.commands.run_cmd", return_value=result):
                self.assertEqual(self.call("dispatch", "--stage", "s1", "--role", "impl", who=me)[0], 1 if want else 0)
            error = self.repo.load_state()["stages"]["s1"].get("dispatch_error")
            self.assertEqual(error and (error["worker_id"], error["reason"]), want and ("impl-s1", want))


if __name__ == "__main__":
    unittest.main()
