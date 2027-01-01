"""preflight reports every stop an unattended run would hit, and dispatch refuses roles that did not pass it."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
for p in (str(TESTS_DIR.parent / "scripts"), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sa.adaptors import LaunchPlan  # noqa: E402
from test_superagent import Base  # noqa: E402

HC = "sa.adaptors.hc_adaptor.HcAdaptor"


class Preflight(Base):
    def setUp(self) -> None:
        super().setUp()
        cfg = self.repo.load_config()
        cfg["preflight"] = {"write": ["true"], "review": ["true"]}
        self.repo.config.write_text(json.dumps(cfg), encoding="utf-8")
        self.screen: dict | None = None
        # The fake CLI runs the generated script, as a worker would, unless a prompt is on its screen.
        for name, value in (("launch", self.launch), ("probe", lambda w: {"interactive_match": self.screen}),
                            ("stop", lambda ref: {})):
            patch = mock.patch(f"{HC}.{name}", side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)
        sleep = mock.patch("sa.preflight.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def launch(self, req) -> LaunchPlan:
        self.dirs = req.extra_dirs
        # By name alone Windows starts the WSL bash, which has no C: paths.
        return LaunchPlan(command=["true"] if self.screen else [shutil.which("bash"), req.prompt_file.with_suffix(".sh").as_posix()])

    def out(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.run_cli(*argv)
        return rc, buf.getvalue()

    def set_commands(self, **kinds: list[str]) -> None:
        cfg = self.repo.load_config()
        cfg["preflight"].update(kinds)
        self.repo.config.write_text(json.dumps(cfg), encoding="utf-8")

    def dispatch(self) -> tuple[int, str]:
        self.run_cli("set-role", "--stage", "s1", "--role", "impl", "--kind", "write", "--confirm")
        return self.out("dispatch", "--stage", "s1", "--role", "impl", "--dry-run")

    def test_unapproved_roles_fail_until_the_owner_confirms(self) -> None:
        rc, text = self.out("preflight")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL Owner approval", text)
        self.assertEqual(self.out("preflight", "--confirm")[0], 0)
        self.assertEqual(self.run_cli("stage-new", "--stage", "s2", "--goal", "g", "--base", "HEAD", "--with-default-roles"), 0)

    def test_a_command_that_fails_in_one_role_names_role_and_error(self) -> None:
        self.set_commands(review=["true", "echo no bus; exit 7"])
        rc, text = self.out("preflight", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("PASS write", text)
        self.assertIn("FAIL review", text)
        self.assertIn("exit=7: no bus", text)

    def test_a_dialog_fails_instead_of_waiting(self) -> None:
        self.screen = {"pattern": "trust_or_auth", "line": "Do you trust the files in this folder?"}
        rc, text = self.out("preflight", "--confirm")
        self.assertEqual(rc, 1)
        self.assertIn("waits for a person (trust_or_auth)", text)

    def test_dispatch_needs_a_pass_for_these_commands(self) -> None:
        rc, text = self.dispatch()
        self.assertEqual(rc, 1)
        self.assertIn("PREFLIGHT_REQUIRED", text)
        self.out("preflight", "--confirm")
        self.assertEqual(self.dispatch()[0], 0)
        self.set_commands(write=["true", "true"])
        self.assertIn("PREFLIGHT_REQUIRED", self.dispatch()[1])

    def test_workers_may_lock_heavy_but_not_write_other_stores(self) -> None:
        self.out("preflight", "--confirm")
        root = self.home / ".superagent"
        self.assertEqual({d.resolve() for d in self.dirs}, {self.repo.dir.resolve(), (root / "heavy").resolve()})

    def test_projects_without_the_key_dispatch_as_before(self) -> None:
        cfg = self.repo.load_config()
        del cfg["preflight"]
        self.repo.config.write_text(json.dumps(cfg), encoding="utf-8")
        self.assertEqual(self.dispatch()[0], 0)
        self.assertEqual(self.out("preflight")[0], 1)


if __name__ == "__main__":
    unittest.main()
