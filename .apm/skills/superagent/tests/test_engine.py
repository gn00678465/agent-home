from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

VERIFY = Path(__file__).resolve().parents[1] / "scripts" / "verify_engine.py"

CONFIG = {
    "version": 1,
    "static_checks": [{"name": "syntax", "run": "test ! -f broken"}],
    "run_test": "sh {dir}/run.sh {name}",
    "did_not_build": "build failed",
    "fix_commits": "^fix[(:]",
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
CASE = {"id": "1-3", "pull_request": 1, "class": "deletes", "found": "review", "status": "fixed", "problem": "it deleted a file",
        "tests": [{"path": "a_test.go", "name": "TestReplay"}]}
REPLAY = {"version": 1, "classes": {"deletes": {"mistake": "it deletes what it did not write"}}, "cases": [CASE]}
RULE = {"paths": ["cmd/**"], "added_lines": "remove\\(", "ask": "How does it know the file is its own?", "run": "echo ok deletes"}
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


def as_yaml(text: str) -> str:
    """The settings of these tests were written for config.json; say the same in VERIFY.yaml as far as it can."""
    old = json.loads(text)
    new = {"preset": "go", "fast_loop": [s["run"] for s in old.get("static_checks", [])], "contract_e2e": [], "ci_jobs": old.get("ci_jobs", []),
           "robust": [e["run"] for e in old.get("required_proofs", [])], "protected_tests": [e["path"] for e in old.get("protected_tests", [])],
           "high_risk_paths": [p for r in old.get("risk", {}).values() for p in r.get("paths", [])],
           **{f"tamper_{k}": v for k, v in old.get("tamper", {}).items() if k in ("test_files", "source_files", "functions", "assertions", "skips", "suppressions")},
           **{k: str(old.get(k, "")) for k in ("run_test", "did_not_build", "fix_commits", "ran_nothing", "ran_something", "timeout_sec")}}
    return "".join(f"{k}:\n" + "".join(f"  - {json.dumps(x)}\n" for x in v) if isinstance(v, list) else f"{k}: {json.dumps(v)}\n" for k, v in new.items())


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
        self.write("parser/keep.txt", "")
        self.write("ui/keep.txt", "")
        self.commit("init")
        self.git("switch", "-q", "-c", "work")
        self.contract()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=self.root, env=self.env, check=True, capture_output=True).stdout.decode("utf-8").strip()

    def write(self, path: str, text: str) -> None:
        if path == "verification/config.json":
            path, text = "VERIFY.yaml", as_yaml(text)
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    def commit(self, message: str = "change") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def contract(self, commands: str = "echo ok demo", risk: str = "low", protected: str = "golden/**\n**/testdata/**") -> None:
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
        self.assertEqual((result["risk"]["categories"], result["rule_files"]), (["high_risk_paths"], ["VERIFY.yaml"]))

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
        self.assertEqual((rc, result["since"]["test_files"], result["since"]["cases"]), (1, ["b_test.go"], []))
        self.write("verification/replay.json", json.dumps({**REPLAY, "cases": [CASE, {**CASE, "id": "2-1", "class": "crash"}], "classes": {**REPLAY["classes"], "crash": {"mistake": "x"}}}))
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD", "--since", probed)
        self.assertEqual((rc, result["since"]["cases"]), (0, ["2-1"]))


class Register(Case):
    """What keeps a mistake from coming back: every problem is registered, and a second one of a kind needs a rule."""

    def put(self, *cases: dict, rule: dict | None = None, **classes: dict) -> None:
        deletes = {"mistake": "it deletes what it did not write", **({"rule": rule} if rule else {})}
        self.write("verification/replay.json", json.dumps({"version": 1, "classes": {"deletes": deletes, **classes}, "cases": list(cases)}))

    def on_main(self, *cases: dict, rule: dict | None = None) -> None:
        self.put(*cases, rule=rule)
        self.commit()
        self.git("branch", "-f", "main")

    def test_a_second_case_of_a_class_needs_a_rule(self) -> None:
        again = {**CASE, "id": "2-1", "pull_request": 2}
        self.put(CASE, again)
        rc, _, out = self.classify()
        self.assertEqual(rc, 1)
        self.assertIn("class deletes has 2 cases; give it a rule", out)
        self.put(CASE, {**again, "pull_request": 1, "status": "open", "tests": []})
        self.assertIn("class deletes has 2 cases", self.classify()[2])
        self.put(CASE, again, rule=RULE)
        self.assertEqual(self.classify()[0], 0)
        self.write("verification/proof-contract.md", "```recurring-mistakes\n```\n")
        self.assertIn('has no line "deletes:"', self.classify()[2])
        self.write("verification/proof-contract.md", "```recurring-mistakes\ndeletes: <填寫：答案>\n```\n")
        self.assertEqual(self.classify()[0], 0)
        self.put(CASE, again, rule={**RULE, "run": ""})
        self.assertIn("the rule of class deletes needs run", self.classify()[2])

    def test_an_incomplete_case_fails(self) -> None:
        for change, text in (({"class": "new"}, "no class new"), ({"tests": []}, "names no test"), ({"found": "somewhere"}, "found must be"),
                             ({"tests": [{"path": "a_test.go", "name": "TestGone"}]}, "has no TestGone"), ({"pull_request": None}, "needs pull_request"),
                             ({"status": "accepted"}, "without a note")):
            with self.subTest(text):
                self.put(CASE, {**CASE, "id": "2-1", **change}, rule=RULE)
                rc, _, out = self.classify()
                self.assertEqual(rc, 1)
                self.assertIn(text, out)

    def test_a_case_or_a_rule_cannot_disappear_in_silence(self) -> None:
        self.on_main(CASE, rule=RULE)
        self.put(rule=RULE)
        self.assertEqual((self.classify()[0], self.kinds(self.classify()[1])), (1, ["forgotten_case"]))
        self.put(CASE, rule={**RULE, "added_lines": "never"})
        self.assertEqual((self.classify()[0], self.kinds(self.classify()[1])), (1, ["changed_rule"]))

    def test_a_similar_change_is_stopped_until_it_shows_a_test(self) -> None:
        self.on_main(CASE, rule=RULE)
        self.write("cmd/clean.go", "package cmd\nremove(x)\n")
        self.commit()
        rc, result, out = self.classify("--commit", "HEAD")
        self.assertEqual((rc, result["recurring"][0]["class"], result["risk"]["tier"]), (1, "deletes", "low"))
        self.assertIn(RULE["ask"], out)
        self.write("b_test.go", "func TestKeeps(t) {\n\tt.Error(1)\n}\n")
        self.write("run.sh", "echo ok $1\n")
        self.commit("test\n\nRecurrence-Check: deletes -- TestKeeps")
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, result["recurring"][0]["test"], result["probe"]["required"]), (0, {"path": "b_test.go", "name": "TestKeeps"}, False))
        self.contract_with("deletes: only its own files")
        rc, proof, _ = self.prove()
        self.assertEqual((rc, [s["run"] for s in proof["contract_e2e"]["steps"]]), (0, ["echo ok deletes", "sh ./run.sh TestKeeps", "echo ok demo"]))

    def test_an_answer_without_a_test_gets_a_second_look(self) -> None:
        self.on_main(CASE, rule=RULE)
        self.write("cmd/clean.go", "package cmd\nremove(x)\n")
        self.commit("x\n\nRecurrence-Check: deletes -- it only removes the folder it just made")
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, result["risk"]["tier"], result["probe"]["required"]), (0, "low", True))

    def test_a_file_that_decides_counts_whatever_the_line(self) -> None:
        self.on_main(CASE, rule={**RULE, "always": ["cmd/owner.go"]})
        self.write("cmd/other.go", "package cmd\n")
        self.assertEqual(self.classify()[1]["recurring"], [])
        self.write("cmd/owner.go", "package cmd\n")
        self.assertEqual([h["evidence"] for h in self.classify()[1]["recurring"]], ["cmd/owner.go"])

    def test_a_moved_line_and_a_test_are_not_similar_changes(self) -> None:
        self.write("cmd/clean.go", "package cmd\nremove(x)\n")
        self.on_main(CASE, rule=RULE)
        self.write("cmd/clean.go", "package cmd\n")
        self.write("cmd/other.go", "package cmd\n\tremove(x)\n")
        self.write("cmd/b_test.go", "remove(y)\n")
        self.assertEqual((self.classify()[0], self.classify()[1]["recurring"]), (0, []))

    def test_the_change_cannot_drop_the_rule_that_judges_it(self) -> None:
        self.on_main(CASE, rule=RULE)
        self.put(CASE)
        self.write("cmd/clean.go", "package cmd\nremove(x)\n")
        self.commit("x\n\nTest-Change-Reason: verification/replay.json -- not needed")
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, len(result["recurring"])), (1, 1))

    def test_a_fix_names_the_problem_it_fixes(self) -> None:
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 2\n")
        self.commit("fix: y")
        rc, _, out = self.classify("--commit", "HEAD")
        self.assertEqual(rc, 1)
        self.assertIn("this change fixes something (fix: y)", out)
        for trailer, want in (("Escaped: none", 1), ("Escaped: 9-9", 1), ("Escaped: none -- found before the merge", 0), ("Escaped: 1-3", 0)):
            with self.subTest(trailer):
                self.git("commit", "-q", "--amend", "-m", f"fix: y\n\n{trailer}")
                self.assertEqual(self.classify("--commit", "HEAD")[0], want)
        self.git("commit", "-q", "--amend", "-m", "fix: y")
        self.put(CASE, {**CASE, "id": "2-1", "class": "crash"}, crash={"mistake": "it crashes"})
        self.commit("test: register it")
        self.assertEqual(self.classify("--commit", "HEAD")[0], 0)

    def contract_with(self, answers: str) -> None:
        text = CONTRACT.format(commands="echo ok demo", risk="low", protected="golden/**\n**/testdata/**")
        self.brief.write_text(text.replace("## Scope", f"```recurring-mistakes\n{answers}\n```\n\n## Scope"), encoding="utf-8")

    def test_the_contract_answers_every_class_with_a_rule(self) -> None:
        self.on_main(CASE, rule=RULE)
        rc, _, out = self.run_verify("contract", "--contract", str(self.brief))
        self.assertEqual(rc, 1)
        self.assertIn(f'lacks a line "deletes: <answer>" ({RULE["ask"]})', out)
        for answers, want in (("deletes: <填寫：答案>", 1), ("deletes:", 1), ("deletes: 這次不刪檔", 0)):
            with self.subTest(answers):
                self.contract_with(answers)
                self.assertEqual(self.run_verify("contract", "--contract", str(self.brief))[0], want)


class Replay(Case):
    """The test of a registered problem has to fail without the fix."""

    def setUp(self) -> None:
        super().setUp()
        self.write("run.sh", 'grep -q "func $1(" ./*_test.go || { echo no tests to run; exit 0; }\ngrep -q needs_new b_test.go && ! grep -q new_name cmd/run.go && echo build failed && exit 1\n'
                             'case $1 in TestCatches) grep -q fixed cmd/run.go;; *) true;; esac && echo ok\n')
        self.commit()
        self.git("branch", "-f", "main")

    def fix(self, name: str = "TestCatches", body: str = "t.Error(1)", code: str = "fixed", **case: object) -> None:
        self.write("cmd/run.go", f"package cmd\nc.Flags().Bool(x)\nvar y = {code}\n")
        self.write("b_test.go", f"func {name}(t) {{\n\t{body}\n}}\n")
        entry = {**CASE, "id": "2-1", "class": "crash", "tests": [{"path": "b_test.go", "name": name}], **case}
        self.write("verification/replay.json", json.dumps({**REPLAY, "classes": {**REPLAY["classes"], "crash": {"mistake": "it crashes"}}, "cases": [CASE, entry]}))
        self.commit("fix: y")

    def test_a_test_that_fails_without_the_fix_passes(self) -> None:
        self.fix()
        rc, result, out = self.run_verify("replay", "--new")
        self.assertEqual((rc, [c["id"] for c in result["cases"]]), (0, ["2-1"]), out)
        rc, proof, _ = self.prove()
        self.assertEqual((rc, proof["replay"]["pass"], len(proof["replay"]["cases"])), (0, True, 1))
        self.assertEqual(self.git("worktree", "list").count("\n"), 0)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_what_proves_nothing_fails(self) -> None:
        for args, text in (({"name": "TestAlways"}, "passes without the fix"), ({"body": "t.Error(needs_new)", "code": "fixed + new_name"}, "cannot run without the fix"),
                           ({"code": "wrong"}, "fails with the fix too")):
            with self.subTest(text):
                self.fix(**args)
                rc, _, out = self.run_verify("replay", "--new")
                self.assertEqual(rc, 1)
                self.assertIn(text, out)
                self.git("reset", "-q", "--hard", "HEAD^")

    def test_another_test_that_needs_the_fix_does_not_hide_this_one(self) -> None:
        self.write("run.sh", (self.root / "run.sh").read_text(encoding="utf-8").replace("needs_new b_test.go", "needs_new ./*_test.go"))
        self.write("c_test.go", "func TestOther(t) {\n\tt.Error(needs_new)\n}\n")
        self.fix(code="fixed + new_name")
        rc, _, out = self.run_verify("replay", "--case", "2-1")
        self.assertEqual(rc, 0, out)

    def test_a_merged_fix_is_replayed_from_the_commit_that_brought_it(self) -> None:
        self.fix(status="open", tests=[])
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge the record", "work")
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 1\n")
        self.commit("still broken")
        self.git("switch", "-q", "-c", "repair")
        self.fix()
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge the fix", "repair")
        self.git("switch", "-q", "-c", "later")
        self.write("lib/api.go", "func Open() {}\n")
        self.commit("later")
        rc, _, out = self.run_verify("replay", "--case", "2-1")
        self.assertEqual(rc, 0, out)

    def test_an_older_problem_names_its_commits(self) -> None:
        self.fix()
        fixed = self.git("rev-parse", "HEAD")
        broken = self.git("rev-parse", "HEAD^")
        self.write("cmd/run.go", "package cmd\nrewritten fixed\n")
        self.fix(fixed_commit=fixed, broken_commit=broken)
        self.assertEqual(self.run_verify("replay", "--case", "2-1")[0], 0)


class Drift(Case):
    """Settings that no longer match the project protect nothing, so they stop the change that leaves them behind."""

    def rules(self, **changes: object) -> None:
        self.write("verification/config.json", json.dumps({**CONFIG, **changes}))

    def test_a_moved_module_takes_its_settings_along(self) -> None:
        (self.root / "auth").rename(self.root / "login")
        rc, result, out = self.classify()
        self.assertEqual((rc, result["risk"]["categories"]), (1, ["security"]))
        self.assertIn("risk.security names auth/**, and no file matches it", out)
        self.rules(risk={**CONFIG["risk"], "security": {"paths": ["login/**"], "why": "secrets"}})
        self.assertEqual(self.classify()[0], 0)
        self.commit("move")
        self.assertEqual(self.classify("--commit", "HEAD")[0], 0)

    def test_every_kind_of_path_is_checked(self) -> None:
        gone = ["gone/**"]
        cases = {
            "protected_tests": {"protected_tests": [{"path": "gone/**", "why": "x"}]},
            "required_proofs": {"required_proofs": [{"paths": gone, "run": "true", "why": "x"}]},
            "low_risk": {"low_risk": [{"paths": gone, "why": "x"}]},
            "risk.cross_module": {"risk": {**CONFIG["risk"], "cross_module": {"removed_lines": [{"paths": gone, "pattern": "x"}], "why": "x"}}},
        }
        for where, changes in cases.items():
            with self.subTest(where):
                self.rules(**changes)
                self.assertIn(f"{where} names gone/**", self.classify()[2])
        self.rules(tamper={**CONFIG["tamper"], "test_files": gone})
        self.assertIn("tamper.test_files matches no file", self.classify()[2])
        self.rules(protected_tests=[{"path": "gone/**", "why": "x", "may_be_empty": True}])
        self.assertEqual(self.classify()[1]["drift"]["problems"], [])
        self.rules()
        classes = {"deletes": {"mistake": "x", "rule": {**RULE, "always": ["cmd/gone.go"]}}}
        self.write("verification/replay.json", json.dumps({**REPLAY, "classes": classes}))
        self.assertIn("the rule of class deletes names cmd/gone.go", self.classify()[2])

    def test_a_new_module_nobody_sorted_is_a_warning(self) -> None:
        self.rules(modules=["*"], low_risk=[{"paths": ["lib/**", "cmd/**", "parser/**", "verification/**"], "why": "inner code"}])
        self.assertEqual(self.classify()[1]["drift"], {"problems": [], "warnings": []})
        self.write("billing/pay.go", "package billing\n")
        rc, result, out = self.classify()
        self.assertEqual((rc, len(result["drift"]["warnings"])), (0, 1))
        self.assertIn("warn: billing is in no risk category", out)

    def test_the_contract_template_lists_the_protected_tests(self) -> None:
        for lines, text in (("", "has golden/**, but"), ("golden/**\nold/**\n", "lists old/**, but"), ("golden/**\n", ""), ("<填寫：路徑>\n", "")):
            with self.subTest(lines):
                self.write("verification/proof-contract.md", f"```protected-tests\n{lines}```\n")
                rc, _, out = self.classify()
                self.assertEqual(rc, 1 if text else 0)
                self.assertIn(text, out)

    def test_settings_that_cannot_be_read_are_a_setup_error(self) -> None:
        self.write("verification/config.json", "{}")
        self.assertEqual(self.classify()[0], 2)
        (self.root / "verification/config.json").unlink()
        self.assertEqual(self.classify()[0], 1)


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
