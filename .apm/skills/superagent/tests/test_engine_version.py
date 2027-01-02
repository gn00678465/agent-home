"""The version of the engine: the same for the same files, in the proof, and compared with the one a project's CI pins."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SKILL / "scripts"), str(SKILL / "tests")]

import flow  # noqa: E402
from sa.engine_version import FILES, SOURCE, compare, digest_at, local_version, pins  # noqa: E402

SHA = "a" * 40
STEP = """      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Get the engine
        uses: actions/checkout@v4
        with:
          repository: o/agent-home
          ref: {ref}  # agent-home main
          path: .verify-engine
      - run: python3 .verify-engine/x.py
"""


class Version(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.source = self.home / SOURCE
        for pattern in (*FILES, "scripts/sa/__init__.py"):
            for path in SKILL.glob(pattern):
                target = self.source / path.relative_to(SKILL)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        flow.git(self.home.parent, "init", "-q", "home")
        self.first = self.save()

    def save(self) -> str:
        flow.git(self.home, "add", "-A")
        flow.git(self.home, "commit", "-q", "--allow-empty", "-m", "x")
        return flow.git(self.home, "rev-parse", "HEAD")

    def of(self, skill: Path) -> dict:
        """What a copy of the engine says about itself."""
        code = "import json; from sa.engine_version import local_version; print(json.dumps(local_version()))"
        return json.loads(subprocess.run([sys.executable, "-c", code], cwd=skill / "scripts", check=True, capture_output=True, text=True).stdout)

    def test_a_copy_has_the_version_of_the_commit_it_was_made_from(self) -> None:
        here = local_version()["digest"]
        self.assertEqual(digest_at(self.first, self.home), here)
        self.assertEqual(self.of(self.source), {"digest": here, "commit": self.first})
        installed = self.home / ".claude/skills/superagent"
        shutil.copytree(self.source, installed)
        path = installed / "scripts/sa/engine.py"
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.of(installed), {"digest": here, "commit": self.first})

    def test_every_module_the_engine_runs_is_part_of_its_version(self) -> None:
        code = "import sys, sa.engine; print(*(m.removeprefix('sa.') for m in sys.modules if m.startswith('sa.')))"
        used = subprocess.run([sys.executable, "-c", code], cwd=SKILL / "scripts", check=True, capture_output=True, text=True).stdout.split()
        self.assertEqual([m for m in used if f"scripts/sa/{m}.py" not in FILES], [])

    def test_a_change_of_the_engine_or_a_preset_is_another_version_and_other_files_are_not(self) -> None:
        (self.source / "SKILL.md").write_text("x", encoding="utf-8")
        self.assertEqual(digest_at(self.save(), self.home), local_version()["digest"])
        seen = {local_version()["digest"]}
        for name in ("scripts/sa/tamper_guard.py", "references/presets/go.yaml"):
            with (self.source / name).open("a", encoding="utf-8") as out:
                out.write("# x\n")
            self.assertIsNone(self.of(self.source)["commit"])
            seen.add(digest_at(self.save(), self.home))
        self.assertEqual(len(seen), 3)

    def test_the_pin_is_read_from_the_step_that_checks_the_engine_out(self) -> None:
        self.assertEqual(pins({"ci.yml": STEP.format(ref=SHA), "other.yml": STEP.replace(".verify-engine", "elsewhere")}), {"ci.yml:4": SHA})

    def test_only_what_a_person_should_know_is_said(self) -> None:
        used = local_version()
        self.assertEqual(compare({"ci.yml": STEP.format(ref=self.first)}, used, self.home), [])
        self.assertEqual(compare({"ci.yml": "jobs: {}\n"}, used, self.home), [])
        with (self.source / "scripts/sa/change.py").open("a", encoding="utf-8") as out:
            out.write("# x\n")
        later = self.save()
        for refs, words in (([later], ["another version of the engine"]), ([self.first, later], ["pin 2 versions", "another version"]),
                            (["main"], ["does not pin the engine to a full commit SHA"]), ([SHA], ["not on this machine"])):
            with self.subTest(refs):
                notes = compare({f"{i}.yml": STEP.format(ref=r) for i, r in enumerate(refs)}, used, self.home)
                self.assertEqual(len(notes), len(words), notes)
                for note, word in zip(notes, words):
                    self.assertIn(word, note)


if __name__ == "__main__":
    unittest.main()
