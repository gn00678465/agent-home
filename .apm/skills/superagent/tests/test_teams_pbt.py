"""Property tests of the rules in evals/tla/*.tla, run against the real commands.

A second agent acts inside the two gaps the specs name: between a command's check and its first lock, and while a push is
under way. INV numbers are the specs'.
"""

from __future__ import annotations

import contextlib
import functools
import io
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st
    from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule
    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False

import sa.store
import test_teams  # not `from`: unittest would collect its tests here too
from sa.adaptors import LaunchRequest, get_adaptor
from sa.board import post_message
from sa.store import Repo
from sa.watch import watch_fast_tick, watch_tick
from superagent import main

AGENTS = {
    "t1": {"ade": "hc", "ref": "t1", "session": "a"},
    "t2": {"ade": "hc", "ref": "t2", "session": "a"},  # a terminal opened by t1 inherits its session id
    "t1-restarted": {"ade": "hc", "ref": "t1", "session": "b"},
    "chat-c": {"ade": "none", "ref": None, "session": "c"},
    "chat-d": {"ade": "none", "ref": None, "session": "d"},
}
COMMANDS = {
    "read": ["read", "--as", "router"],
    "post": ["post", "--as", "router", "--to", "w1", "--kind", "note", "--text", "hi", "--no-push"],
    "stage-new": ["stage-new", "--stage", "s1", "--goal", "new", "--force"],
    "set-role": ["set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--ade", "native", "--cli", "claude", "--confirm"],
    "close-worker": ["close-worker", "--worker", "w2"],
    "reset-stage": ["reset-stage", "--stage", "s1", "--reason", "x"],
}


def same(a: dict, b: dict) -> bool:
    """One terminal is one Coordinator; without a terminal, one session is."""
    return a["ref"] == b["ref"] if a.get("ref") or b.get("ref") else a["session"] == b["session"]


class World:
    """One project's real store. Only the terminals are fake: who is alive, and which notices arrived."""

    def __init__(self) -> None:
        self.t = test_teams.Teams("call")
        self.t.setUp()
        self.live = {"t1", "t2"}
        self.told: set[tuple[int, str]] = set()
        self.stopped: list[str] = []
        self.before_lock = self.during_push = None
        self.arrives = True
        self.caller = AGENTS["t1"]
        real_lock = Repo.lock

        @contextlib.contextmanager
        def lock(repo: Repo):
            act, self.before_lock = self.before_lock, None
            if act:
                act()
            with real_lock(repo):
                yield

        for target, new in (("sa.store.Repo.lock", lock), ("sa.board.notify", self.notify), ("sa.watch.notify", self.notify),
                            ("sa.ade.detect_router", lambda: dict(self.caller)), ("sa.commands.detect_router", lambda: dict(self.caller)),
                            ("sa.commands.is_router_live", lambda ade, ref: ref in self.live),
                            ("sa.store.repo_key", functools.lru_cache(None)(sa.store.repo_key)),
                            ("sa.commands.ensure_home_ignored", lambda home: {}),
                            ("sa.adaptors.hc_adaptor.HcAdaptor.stop", lambda _, ref: self.stopped.append(ref) or {})):
            patch = mock.patch(target, new)
            patch.start()
            self.t.addCleanup(patch.stop)
        self.repo = self.t.repo
        self.t.add_worker("w1")

    def close(self) -> None:
        self.t.doCleanups()
        self.t.tearDown()

    def notify(self, ade: str | None, ref: str | None, text: str, *, seq: int = 0, **_: object) -> dict:
        sent = self.arrives and ref in self.live
        if sent:
            self.told |= {(s, ref) for s in range(1, seq + 1)}
        act, self.during_push = self.during_push, None
        if act:
            act()
        return {"sent": sent}

    def run(self, agent: str, *argv: str) -> int:
        """Each command is its own process, so nothing it holds in memory reaches the one it interrupts."""
        held = self.caller, Repo.on_first_lock
        self.caller, Repo.on_first_lock = AGENTS[agent], None
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return main([argv[0], "--project", str(self.t.proj), *argv[1:]])
        finally:
            self.caller, Repo.on_first_lock = held

    def router(self) -> dict:
        return self.repo.load_members()["router"]

    def command(self, agent: str, command: str, intruder: str | None) -> int:
        """Run it, with `intruder` taking over between its check and its first lock."""
        self.t.add_worker("w2")
        seen, stopped = {}, len(self.stopped)

        def gap() -> None:
            if intruder:
                self.run(intruder, "init", "--takeover")
            seen.update(files=self.t.files(), router=self.router())

        self.before_lock = gap
        rc = self.run(agent, *COMMANDS[command])
        self.before_lock = None
        if not seen:  # refused by the first check
            assert rc == 2 and not same(self.router(), AGENTS[agent])
        elif not same(seen["router"], AGENTS[agent]):
            assert rc == 2, "INV1: a replaced Coordinator's command went through"
            assert self.t.files() == seen["files"] and len(self.stopped) == stopped, "INV1: it left something behind"
        elif command == "read":
            assert rc == 0 and self.router()["last_read_seq"] == len(self.repo.read_board())
        return rc


class EveryCommandIsCheckedUnderTheLock(unittest.TestCase):
    """INV1 for each command in turn; the random runs below may not reach every pair. Needs no hypothesis."""

    def test_takeover_between_check_and_lock(self) -> None:
        w = World()
        self.addCleanup(w.close)
        post_message(w.repo, "w1", ["router"], "note", "x", push=False)
        for command in COMMANDS:
            for intruder, want in (("t2", 2), (None, 0)):
                with self.subTest(command, intruder=intruder):
                    w.run("t1", "init", "--takeover")
                    self.assertEqual(w.command("t1", command, intruder), want)


if HAS_HYPOTHESIS:
    SETTINGS = settings(derandomize=True, deadline=None, database=None, max_examples=60, stateful_step_count=25)
    AGENT = st.sampled_from(sorted(AGENTS))
    INTRUDER = st.none() | AGENT

    class Coordinators(RuleBasedStateMachine):
        def __init__(self) -> None:
            super().__init__()
            self.w = World()
            self.w.run("t1", "init", "--takeover")
            self.last_read = 0

        def teardown(self) -> None:
            self.w.close()

        def takeover_by(self, agent: str | None):
            return agent and (lambda: self.w.run(agent, "init", "--takeover"))

        @rule(agent=AGENT, takeover=st.booleans())
        def init(self, agent: str, takeover: bool) -> None:
            old = self.w.router()
            # s1 is open, so a Coordinator without a terminal counts as still there.
            held = not same(old, AGENTS[agent]) and (old["ref"] in self.w.live or not old["ref"])
            rc = self.w.run(agent, "init", *(["--takeover"] if takeover else []))
            now = self.w.router()
            if held and not takeover:
                assert rc == 2 and now == old, "INV2: a Coordinator that is still there was replaced silently"
            else:
                assert rc == 0 and same(now, AGENTS[agent])
                if now["session"] != old["session"]:
                    assert now["last_notified_seq"] == now["last_read_seq"], "a restarted session was never told"

        @rule(agent=AGENT, command=st.sampled_from(sorted(COMMANDS)), intruder=INTRUDER)
        def command(self, agent: str, command: str, intruder: str | None) -> None:
            self.w.command(agent, command, intruder)

        @rule(arrives=st.booleans(), intruder=INTRUDER)
        def member_posts(self, arrives: bool, intruder: str | None) -> None:
            self.w.arrives, self.w.during_push = arrives, self.takeover_by(intruder)
            post_message(self.w.repo, "w1", ["router"], "note", "x")
            self.w.during_push = None

        @rule(arrives=st.booleans(), fast=st.booleans(), intruder=INTRUDER)
        def watch(self, arrives: bool, fast: bool, intruder: str | None) -> None:
            self.w.arrives, self.w.during_push = arrives, self.takeover_by(intruder)
            self.tick(watch_fast_tick if fast else watch_tick)
            self.w.during_push = None

        def tick(self, tick) -> None:
            probes = Path(self.w.t.tmp.name) / "probe.json"
            probes.write_text("{}", encoding="utf-8")
            tick(self.w.repo, Namespace(now=None, mock_probe=str(probes), auto_nudge=False))

        @rule(ref=st.sampled_from(["t1", "t2"]))
        def terminal_closes_or_returns(self, ref: str) -> None:
            self.w.live ^= {ref}

        @precondition(lambda self: self.w.router()["ref"] in self.w.live)
        @rule()
        def every_post_reaches_a_live_coordinator(self) -> None:
            """LIVE: one undisturbed watch pass leaves nothing that this Coordinator neither read nor was told about."""
            self.w.arrives = True
            self.tick(watch_fast_tick)
            router = self.w.router()
            for post in self.w.repo.read_board():
                if "router" in post["to"]:
                    assert post["seq"] <= router["last_read_seq"] or (post["seq"], router["ref"]) in self.w.told

        @invariant()
        def notified_means_told_to_this_coordinator(self) -> None:
            router = self.w.router()
            for seq in range(router["last_read_seq"] + 1, router["last_notified_seq"] + 1):
                assert (seq, router["ref"]) in self.w.told, f"INV3: #{seq} is marked notified but {router['ref']} never got it"

        @invariant()
        def read_cursor_never_goes_back(self) -> None:
            router = self.w.router()
            assert self.last_read <= router["last_read_seq"] <= len(self.w.repo.read_board())
            self.last_read = router["last_read_seq"]

    Coordinators.TestCase.settings = SETTINGS
    CoordinatorsPBT = Coordinators.TestCase

    class NamesAndStoresPBT(test_teams.Teams):
        @settings(SETTINGS, max_examples=20)
        @given(steps=st.lists(st.tuples(st.integers(0, 1), st.booleans(), st.sampled_from(["init", "stage-new"])), min_size=1, max_size=5))
        def test_inv4_one_project_per_store(self, steps: list[tuple[int, bool, str]]) -> None:
            self.n = getattr(self, "n", 0) + 1
            projects = [self.new_repo(str(self.n), side, f"app{self.n}") for side in "ab"]
            argv = {"init": ["--use-defaults"], "stage-new": ["--stage", "s", "--goal", "g"]}
            store = Repo(projects[0])
            real_lock, wrote = Repo.lock, set()

            def run(who: int, command: str) -> None:
                held, Repo.on_first_lock = Repo.on_first_lock, None
                if self.call(command, *argv[command], project=projects[who])[0] == 0:
                    wrote.add(who)
                Repo.on_first_lock = held

            for who, raced, command in steps:
                gap = [lambda who=who: run(1 - who, "init")] if raced else []

                @contextlib.contextmanager
                def lock(repo: Repo):
                    if gap:
                        gap.pop()()
                    with real_lock(repo):
                        yield

                with mock.patch.object(Repo, "lock", lock):
                    run(who, command)
                self.assertLessEqual(len(wrote), 1, "INV4: two projects wrote into one store")
            if wrote:
                self.assertEqual(store.load_config()["project_root"], str(projects[wrote.pop()].resolve()))

        @settings(SETTINGS, max_examples=100)
        @given(wids=st.lists(st.from_regex(r"[a-z0-9_-]{1,32}", fullmatch=True), min_size=2, max_size=5, unique=True))
        def test_inv5_terminal_names_are_valid_and_unique(self, wids: list[str]) -> None:
            names = [get_adaptor("hc").launch(LaunchRequest(
                wid=wid, role="r", stage="s", workdir=self.proj, prompt_file=Path(f"/{store}/{wid}.prompt.md"), instructions="",
                cli="claude", model="m", effort="high")).terminal for store in ("a", "b") for wid in wids]
            self.assertEqual(len(set(names)), len(names))
            for name in names:
                self.assertRegex(name, r"\A[a-z0-9_-]{1,32}\Z")

    # Only the properties: the base class is here for its helpers, and its own tests run in test_teams.
    for _name in [n for n in dir(test_teams.Teams) if n.startswith("test_")]:
        setattr(NamesAndStoresPBT, _name, None)
else:
    class HypothesisMissing(unittest.TestCase):
        @unittest.skip("needs hypothesis: uv run --no-project --with hypothesis python -m unittest test_teams_pbt")
        def test_teams_pbt(self) -> None: ...

if __name__ == "__main__":
    unittest.main()
