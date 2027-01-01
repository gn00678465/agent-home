from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "verification"
VERIFY = ASSETS / "verify.py"

CONFIG = {
    "version": 1,
    "static_checks": [{"name": "syntax", "run": "test ! -f broken"}],
    "ran_nothing": "no tests to run",
    "ran_something": "^ok ",
    "protected_tests": [{"path": "golden/**", "why": "recorded output"}],
    "required_proofs": [{"paths": ["parser/**"], "run": "echo ok parser", "why": "it crashed before"}],
    "risk": {
        "security": {"paths": ["auth/**"], "why": "secrets"},
        "schema": {"none": True, "why": "no stored data"},
        "cross_module": {"removed_lines": [{"paths": ["lib/**"], "pattern": "^func [A-Z]"}], "why": "used by others"},
        "public_api": {"removed_lines": [{"paths": ["cmd/**"], "pattern": "Flags\\(\\)"}], "why": "flags"},
        "core_ui": {"paths": ["ui/**"], "why": "screens"},
    },
    "tamper": {
        "test_files": ["**/*_test.go", "golden/**"],
        "source_files": ["**/*.go"],
        "functions": ["^func (\\w+)\\("],
        "assertions": ["t\\.Error"],
        "skips": ["t\\.Skip"],
        "suppressions": ["//nolint"],
    },
}
REPLAY = {"version": 1, "cases": [{"id": "1-3", "problem": "it deleted a file", "tests": [{"path": "a_test.go", "name": "TestReplay"}]}]}
TEST = "func TestA(t) {\n\tt.Error(1)\n\tt.Error(2)\n}\n\nfunc TestB(t) {\n\tt.Error(3)\n}\n\nfunc TestReplay(t) {\n\twant := 1\n\tt.Error(want)\n}\n"
CONTRACT = """# Brief

## Proof Contract

- **輸入和輸出**：輸入 `demo a`，印出 `a` 並以結束碼 0 結束；沒有參數時結束碼 2。

```proof-commands
{commands}
```

```risk
{risk}
```

```protected-tests
{protected}
```

## Scope

anything
"""


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.proofs = Path(tmp.name) / "proofs"
        self.brief = Path(tmp.name) / "brief.md"
        self.root.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self.git("init", "-q", "-b", "main")
        self.write("verification/config.json", json.dumps(CONFIG))
        self.write("verification/replay.json", json.dumps(REPLAY))
        self.write("a_test.go", TEST)
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 1\n")
        self.write("lib/api.go", "func Open() {}\nfunc inner() {}\n")
        self.write("auth/key.go", "package auth\n")
        self.write("golden/out.txt", "hello\n")
        self.commit("init")
        self.git("switch", "-q", "-c", "work")
        self.contract()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=self.root, env=self.env, check=True, capture_output=True).stdout.decode("utf-8").strip()

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    def commit(self, message: str = "change") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def contract(self, commands: str = "echo ok demo", risk: str = "low", protected: str = "golden/**") -> None:
        self.brief.write_text(CONTRACT.format(commands=commands, risk=risk, protected=protected), encoding="utf-8")

    def run_verify(self, *args: str) -> tuple[int, dict, str]:
        out = self.root.parent / "result.json"
        out.unlink(missing_ok=True)
        done = subprocess.run([sys.executable, str(VERIFY), args[0], "--base", "main", "--json", str(out), *args[1:]], cwd=self.root, env=self.env,
                              capture_output=True)
        text = (done.stdout + done.stderr).decode("utf-8")
        return done.returncode, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}, text

    def classify(self, *args: str) -> tuple[int, dict, str]:
        return self.run_verify("classify", *args)

    def prove(self, *args: str) -> tuple[int, dict, str]:
        return self.run_verify("prove", "--contract", str(self.brief), "--out", str(self.proofs), *args)

    def kinds(self, result: dict) -> list[str]:
        return sorted({f["kind"] for f in result["tamper_check"]["flags"]})


class Tamper(Case):
    def test_a_removed_assertion_fails_and_raises_the_risk(self) -> None:
        self.write("a_test.go", TEST.replace("\tt.Error(2)\n", ""))
        self.commit()
        rc, result, out = self.classify("--commit", "HEAD")
        self.assertEqual((rc, self.kinds(result), result["risk"]["tier"], result["probe"]["required"]), (1, ["removed_assertion"], "high", True))
        self.assertIn("Test-Change-Reason: a_test.go", out)

    def test_a_reason_in_a_commit_passes_but_the_risk_stays_high(self) -> None:
        self.write("a_test.go", TEST.replace("\tt.Error(2)\n", ""))
        self.commit("change\n\nTest-Change-Reason: a_test.go — the second case no longer exists")
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, result["risk"]["tier"], result["tamper_check"]["flags"][0]["reason"]), (0, "high", "the second case no longer exists"))

    def test_a_reason_covers_only_the_path_it_names(self) -> None:
        self.write("a_test.go", TEST.replace("\tt.Error(2)\n", ""))
        self.write("golden/out.txt", "changed\n")
        self.commit("change\n\nTest-Change-Reason: a_test.go -- gone")
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, result["tamper_check"]["missing_reasons"]), (1, ["golden/out.txt"]))

    def test_what_is_flagged(self) -> None:
        cases = {
            "added_skip": ("a_test.go", TEST.replace("func TestB(t) {\n", "func TestB(t) {\n\tt.Skip()\n")),
            "removed_test": ("a_test.go", TEST.replace("func TestB(t) {\n\tt.Error(3)\n}\n", "")),
            "added_suppression": ("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 1 //nolint\n"),
            "protected_test": ("golden/out.txt", "bye\n"),
        }
        for kind, (path, text) in cases.items():
            with self.subTest(kind):
                self.git("checkout", "-q", "--", ".")
                self.write(path, text)
                rc, result, _ = self.classify()
                self.assertEqual((rc, self.kinds(result)), (1, [kind]))

    def test_a_changed_expectation_in_a_replay_test_is_flagged(self) -> None:
        self.write("a_test.go", TEST.replace("want := 1", "want := 2"))
        _, result, _ = self.classify()
        self.assertEqual(self.kinds(result), ["protected_test"])
        self.assertIn("1-3", result["tamper_check"]["flags"][0]["detail"])

    def test_a_deleted_test_file_is_flagged(self) -> None:
        (self.root / "a_test.go").unlink()
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result)), (1, ["protected_test", "removed_test"]))

    def test_additions_and_moves_are_not_flagged(self) -> None:
        moved = "func TestB(t) {\n\tt.Error(3)\n}\n"
        self.write("a_test.go", TEST.replace(moved, "") + "\nfunc TestC(t) {\n\tt.Skip()\n}\n")
        self.write("b_test.go", moved)
        self.write("golden/new.txt", "new\n")
        rc, result, out = self.classify()
        self.assertEqual((rc, self.kinds(result), result["risk"]["tier"]), (0, [], "low"))
        self.assertIn("new test with a skip: a_test.go TestC", out)

    def test_line_endings_alone_are_not_a_change_of_a_test(self) -> None:
        self.write("a_test.go", TEST.replace("\n", "\r\n"))
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result)), (0, []))

    def test_names_git_would_quote(self) -> None:
        self.write("golden/模型 二.txt", "a\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        self.git("branch", "-f", "main")
        self.write("golden/模型 二.txt", "b\n")
        _, result, _ = self.classify()
        self.assertEqual([f["path"] for f in result["tamper_check"]["flags"]], ["golden/模型 二.txt"])


class Risk(Case):
    def test_an_inner_change_with_a_new_test_is_low(self) -> None:
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 2\n")
        self.write("b_test.go", "func TestNew(t) {\n\tt.Error(1)\n}\n")
        rc, result, _ = self.classify()
        self.assertEqual((rc, result["risk"]["tier"], result["probe"]["required"]), (0, "low", False))
        self.assertIn("risk_tier: low\nprobe: not required\nresult: PASS\n", self.classify()[2])

    def test_what_is_high(self) -> None:
        cases = {"security": ("auth/key.go", "package auth\n\nvar k = 1\n"), "core_ui": ("ui/new.go", "package ui\n"),
                 "public_api": ("cmd/run.go", "package cmd\nvar y = 1\n"), "cross_module": ("lib/api.go", "func inner() {}\n")}
        for category, (path, text) in cases.items():
            with self.subTest(category):
                self.git("checkout", "-q", "--", ".")
                self.git("clean", "-fdq")
                self.write(path, text)
                rc, result, _ = self.classify()
                self.assertEqual((rc, result["risk"]["categories"], result["probe"]["required"]), (0, [category], True))

    def test_a_line_moved_inside_the_package_is_low(self) -> None:
        self.write("lib/api.go", "func inner() {}\n")
        self.write("lib/open.go", "func Open() {}\n")
        self.assertEqual(self.classify()[1]["risk"]["tier"], "low")

    def test_the_change_cannot_rewrite_the_rules_that_judge_it(self) -> None:
        rules = json.loads(json.dumps(CONFIG))
        rules["risk"]["security"] = {"none": True, "why": "nothing to see"}
        self.write("verification/config.json", json.dumps(rules))
        self.write("auth/key.go", "package auth\n\nvar k = 1\n")
        self.commit()
        _, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((result["risk"]["categories"], result["rule_files"]), (["security"], ["verification/config.json"]))

    def test_the_probe_can_be_asked_for(self) -> None:
        _, result, _ = self.classify("--probe")
        self.assertEqual((result["risk"]["tier"], result["probe"]["required"]), ("low", True))

    def test_a_fix_needs_a_changed_test(self) -> None:
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 2\n")
        probed = self.commit()
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 3\n")
        self.commit()
        self.assertEqual(self.classify("--commit", "HEAD", "--since", probed)[0], 1)
        self.write("b_test.go", "func TestNew(t) {\n\tt.Error(1)\n}\n")
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD", "--since", probed)
        self.assertEqual((rc, result["since"]["test_files"]), (0, ["b_test.go"]))


class Contract(Case):
    def check(self, *args: str) -> tuple[int, str]:
        rc, _, out = self.run_verify("contract", "--contract", str(self.brief), *args)
        return rc, out

    def test_a_complete_contract_passes(self) -> None:
        self.assertEqual(self.check()[0], 0)

    def test_each_missing_part_fails(self) -> None:
        full = self.brief.read_text(encoding="utf-8")
        cases = {
            "section": full.replace("## Proof Contract", "## Other"),
            "inputs": full.replace(full[full.index("- **輸入"):full.index("```proof")], ""),
            "placeholder": full.replace("印出 `a`", "<填寫：輸出>"),
            "commands": full.replace("echo ok demo\n", ""),
            "risk": full.replace("```risk\nlow\n", "```risk\n"),
            "protected": full.replace("golden/**\n", ""),
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.brief.write_text(text, encoding="utf-8")
                self.assertEqual(self.check()[0], 1)

    def test_a_later_edit_is_found_by_its_hash(self) -> None:
        _, result, _ = self.run_verify("contract", "--contract", str(self.brief))
        self.assertEqual(self.check("--contract-sha256", result["sha256"])[0], 0)
        self.contract(commands="true")
        rc, out = self.check("--contract-sha256", result["sha256"])
        self.assertEqual(rc, 1)
        self.assertIn("changed after work started", out)


class Prove(Case):
    def test_a_clean_commit_gets_a_proof_of_that_commit(self) -> None:
        self.write("parser/p.go", "package parser\n")
        head = self.commit()
        rc, proof, _ = self.prove()
        self.assertEqual((rc, proof["pass"], proof["commit"], proof["dirty"]), (0, True, head, False))
        self.assertEqual([s["run"] for s in proof["contract_e2e"]["steps"]], ["echo ok parser", "echo ok demo"])

    def test_each_failure_fails_the_proof(self) -> None:
        for name, commands in {"exit": "exit 3", "nothing ran": "echo no tests to run"}.items():
            with self.subTest(name):
                self.contract(commands=commands)
                rc, proof, _ = self.prove()
                self.assertEqual((rc, proof["contract_e2e"]["pass"]), (1, False))
        self.contract()
        self.write("broken", "x")
        rc, proof, _ = self.prove()
        self.assertEqual((rc, proof["static_check"]["pass"]), (1, False))

    def test_the_risk_stays_high_after_the_test_is_put_back(self) -> None:
        self.write("a_test.go", TEST.replace("\tt.Error(2)\n", ""))
        self.assertEqual(self.prove()[0], 1)
        self.write("a_test.go", TEST)
        rc, proof, _ = self.prove()
        self.assertEqual((rc, proof["tamper_check"]["flags"], proof["risk"]["tier"], proof["probe"]["required"]), (0, [], "high", True))

    def test_the_contract_can_only_raise_the_risk(self) -> None:
        self.contract(risk="high")
        self.assertEqual(self.prove()[1]["risk"]["tier"], "high")
        self.contract(risk="low")
        self.write("auth/key.go", "package auth\n\nvar k = 1\n")
        self.assertEqual(self.prove()[1]["risk"]["tier"], "high")

    def test_a_path_named_only_in_the_contract_is_protected(self) -> None:
        self.contract(protected="golden/**\na_test.go")
        self.write("a_test.go", TEST + "\n")
        self.assertEqual(self.kinds(self.prove()[1]), ["protected_test"])

    def test_a_check_that_edits_the_tree_fails(self) -> None:
        self.contract(commands="echo x >> cmd/run.go")
        self.assertEqual(self.prove()[0], 1)

    def test_a_command_that_never_ends_is_stopped(self) -> None:
        rules = {**CONFIG, "timeout_sec": 1}
        self.write("verification/config.json", json.dumps(rules))
        self.commit()
        self.git("branch", "-f", "main")
        self.contract(commands="sleep 60")
        rc, proof, _ = self.prove()
        self.assertEqual((rc, proof["contract_e2e"]["steps"][0]["error"]), (1, "no result after 1 seconds"))

    def test_every_run_keeps_its_own_proof(self) -> None:
        self.prove()
        self.prove()
        self.assertEqual([p.name for p in sorted(self.proofs.glob("proof-*.json"))], ["proof-0001.json", "proof-0002.json"])


class Setup(Case):
    def test_a_project_without_the_flow_is_a_setup_error(self) -> None:
        self.git("switch", "-q", "main")
        self.git("rm", "-q", "-r", "verification")
        self.commit()
        rc, _, out = self.classify("--commit", "HEAD")
        self.assertEqual(rc, 2)
        self.assertIn("set up the verification flow first", out)

    def test_the_change_that_adds_the_flow_uses_its_own_rules(self) -> None:
        self.git("switch", "-q", "main")
        self.git("rm", "-q", "-r", "verification")
        self.commit()
        self.git("switch", "-q", "-c", "install")
        self.write("verification/config.json", json.dumps(CONFIG))
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual(rc, 0)
        self.assertIn("has none yet", result["rules"])

    def test_a_wrong_setting_is_named(self) -> None:
        for key, value, text in (("version", 2, "version"), ("risk", {"security": {}}, "risk must hold exactly")):
            with self.subTest(key):
                bad = self.root.parent / "bad.json"
                bad.write_text(json.dumps({**CONFIG, key: value}), encoding="utf-8")
                rc, _, out = self.classify("--config", str(bad))
                self.assertEqual(rc, 2)
                self.assertIn(text, out)


if __name__ == "__main__":
    unittest.main()
