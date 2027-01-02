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
    "preset": "go",
    "fast_loop": ["test ! -f broken"],
    "contract_e2e": [{"run": "echo ok parser", "paths": ["parser/**"]}],
    "robust": ["echo ok robust"],
    "protected_tests": ["golden/**"],
    "high_risk_paths": ["auth/**", "ui/**"],
    "run_test": "sh {dir}/run.sh {name}",
    "did_not_build": "build failed",
    "fix_commits": "^fix[(:]",
    "ran_nothing": "no tests to run",
    "ran_something": "^ok ",
    "tamper_test_files": ["golden/**"],
    "tamper_assertions": ["t\\.Error"],
    "tamper_skips": ["t\\.Skip"],
}
CASE = {"id": "1-3", "pull_request": 1, "class": "deletes", "found": "review", "status": "fixed", "problem": "it deleted a file",
        "tests": [{"path": "a_test.go", "name": "TestReplay"}]}
REPLAY = {"version": 1, "classes": {"deletes": {"mistake": "it deletes what it did not write"}}, "cases": [CASE]}
RULE = {"paths": ["cmd/**"], "added_lines": "remove\\(", "ask": "How does it know the file is its own?"}
TEST = "func TestA(t) {\n\tt.Error(1)\n\tt.Error(2)\n}\n\nfunc TestB(t) {\n\tt.Error(3)\n}\n\nfunc TestReplay(t) {\n\twant := 1\n\tt.Error(want)\n}\n"
# The tests and the model that pull request 264 of apm-go changed, before it and after it.
ADOPTED = r'''func TestInstallUnmanaged_SameAdopted(t *testing.T) {
	files := map[string]string{}
	unmanagedPackage("claude, copilot", files)
	summaryProject(t, files)
	if _, code := runCLI86(t, "install"); code != 0 {
		t.Fatal("first install failed")
	}
	if err := os.Remove("apm.lock.yaml"); err != nil {
		t.Fatal(err)
	}
	runSummary(t, []summaryRun{
		{[]string{"install"}, " > Installing dependencies from apm.yml...\n" +
			" i Targets: claude, copilot  (source: apm.yml)\n" +
			"   + ./m (local)\n" +
			"  |-- 1 prompts adopted -> .github/prompts/\n" +
			"  |-- 2 agents adopted -> .claude/agents/, .github/agents/\n" +
			"  |-- 2 instruction(s) adopted -> .claude/rules/, .github/instructions/\n" +
			"  |-- 1 skill(s) integrated -> .agents/skills/, .claude/skills/\n" +
			"   ! 1 file skipped -- local files exist, not managed by APM\n" +
			"    Use 'apm-go install --force' to overwrite\n" +
			" + Installed 1 APM dependency in <t>s.\n"},
	})
	assertLockPaths(t, "install", ".agents/skills/sk", ".agents/skills/sk/SKILL.md",
		".claude/agents/ag.md", ".claude/rules/ru.md", ".claude/skills/sk", ".claude/skills/sk/SKILL.md",
		".github/agents/ag.agent.md", ".github/instructions/ru.instructions.md", ".github/prompts/pr.prompt.md")
}
'''
ADOPTED_AFTER = ADOPTED.replace(r'''			"  |-- 2 agents adopted -> .claude/agents/, .github/agents/\n" +
''', r'''			"  |-- 2 agents adopted -> .claude/agents/, .github/agents/\n" +
			"  |-- 1 commands adopted -> .claude/commands/\n" +
''').replace(r'''			"   ! 1 file skipped -- local files exist, not managed by APM\n" +
			"    Use 'apm-go install --force' to overwrite\n" +
''', r'''''').replace(r'''		".claude/agents/ag.md", ".claude/rules/ru.md", ".claude/skills/sk", ".claude/skills/sk/SKILL.md",
''', r'''		".claude/agents/ag.md", ".claude/commands/pr.md", ".claude/rules/ru.md", ".claude/skills/sk", ".claude/skills/sk/SKILL.md",
''')
MANAGED = r'''func TestSkillDirectoryIsManaged(t *testing.T) {
	const dir = ".claude/skills/sk"
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, filepath.FromSlash(dir)), 0o755); err != nil {
		t.Fatal(err)
	}
	_, err := os.Stat(filepath.Join(root, ".claude", "SKILLS"))
	folds := err == nil
	tests := []struct {
		record          string
		bundle, managed bool
	}{
		{dir, false, true},
		{dir, true, true},
		{dir + "/SKILL.md", false, true},
		{dir + "/ref/a.md", true, true},
		{dir + "2/SKILL.md", true, false},
		{".claude/skills/other/SKILL.md", true, false},
		{".claude/skills", true, false},
		{".claude/agents/sk.md", true, false},
		{".agents/skills/sk/SKILL.md", true, false},
		{".claude/SKILLS/sk/SKILL.md", true, folds},
		{".claude/skills/SK/SKILL.md", true, folds},
		{".claude/skills/SK/SKILL.md", false, false},
	}
	for _, tt := range tests {
		m := &Managed{Paths: map[string]bool{tt.record: true}, Bundle: map[string]bool{}, Root: root}
		if tt.bundle {
			m.Bundle[tt.record] = true
		}
		if got := newUnmanagedGuard(m).managedDir(dir); got != tt.managed {
			t.Errorf("the lock records %s (bundle: %v): managed %v, want %v", tt.record, tt.bundle, got, tt.managed)
		}
	}
}
'''
MANAGED_AFTER = MANAGED.replace(r'''		{".claude/skills/SK/SKILL.md", false, false},
''', r'''		{".claude/skills/SK/SKILL.md", false, folds},
''')
# Pull request 268 of apm-go: the last row stopped expecting a high risk, and rows of another package came before it.
LOOP_TABLE = r'''func TestCheckSH_OnlyARemovedNameIsHighRisk(t *testing.T) {
	parallelOnWindows(t)
	shPath := requireSH(t)
	repo, _, _, env := setupFakeCheckRepo(t, "main", "")
	command := "package main\n\nfunc f() {\n\tcmd.Flags().BoolVar(&all, \"all\", false, \"every one\")\n\tcheck(1)\n}\n"
	links := "package deploy\n\nfunc Link(a string) error {\n\treturn try(a, 1)\n}\n"
	files := map[string]string{"cmd/apm-go/list.go": command, "internal/deploy/link.go": links}
	for rel, text := range files {
		writeTextFile(t, filepath.Join(repo, filepath.FromSlash(rel)), text, 0o644)
	}
	useRealEngine(t, repo, env)
	for _, c := range []struct{ rel, old, new, reason string }{
		{"cmd/apm-go/list.go", "check(1)", "check(2)", ""},
		{"cmd/apm-go/list.go", "\"every one\"", "\"each one\"", ""},
		{"cmd/apm-go/list.go", "\"all\", false", "\"every\", false", "removed_lines: cmd/apm-go/list.go no longer has all"},
		{"internal/deploy/link.go", "(a, 1)", "(a, 2)", ""},
		{"internal/deploy/link.go", "Link(a string)", "Link(a, b string)", ""},
		{"internal/deploy/link.go", "Link(a string)", "Join(a string)", "removed_lines: internal/deploy/link.go no longer has Link"},
	} {
		full := filepath.Join(repo, filepath.FromSlash(c.rel))
		writeTextFile(t, full, strings.Replace(files[c.rel], c.old, c.new, 1), 0o644)
		_, _, outDir := runCheckSH(t, shPath, repo, env)
		triage := readFileOrEmpty(filepath.Join(outDir, "triage.log"))
		writeTextFile(t, full, files[c.rel], 0o644)
		tier := "risk_tier: low"
		if c.reason != "" {
			tier = "risk_tier: high"
		}
		if triageLine(triage, "risk_tier") != tier || c.reason != "" && !strings.Contains(triage, "risk_reason: "+c.reason) {
			t.Errorf("%s with %q got triage:\n%s", c.rel, c.new, triage)
		}
	}
}
'''
LOOP_TABLE_AFTER = LOOP_TABLE.replace('command, "internal', 'command, "deploy/link.go": links, "internal').replace(
    '''\t\t{"internal/deploy/link.go", "(a, 1)"''', '''\t\t{"deploy/link.go", "(a, 1)", "(a, 2)", ""},
\t\t{"deploy/link.go", "Link(a string)", "Link(a, b string)", ""},
\t\t{"deploy/link.go", "Link(a string)", "Join(a string)", "removed_lines: deploy/link.go no longer has Link"},
\t\t{"internal/deploy/link.go", "(a, 1)"''').replace('"removed_lines: internal/deploy/link.go no longer has Link"', '""')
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


def as_yaml(settings: dict) -> str:
    out = ""
    for key, value in settings.items():
        if not isinstance(value, list):
            out += f"{key}: {json.dumps(str(value), ensure_ascii=False)}\n"
            continue
        out += f"{key}:\n"
        for item in value:
            if isinstance(item, dict):
                first = next(iter(item))
                out += f"  - {first}: {json.dumps(item[first])}\n    paths:\n" + "".join(f"      - {json.dumps(p)}\n" for p in item["paths"])
            else:
                out += f"  - {json.dumps(item)}\n"
    return out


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
        self.write("VERIFY.yaml", as_yaml(CONFIG))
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
        self.assertEqual(self.kinds(result), ["changed_expectation", "protected_test"])
        self.assertIn("1-3", result["tamper_check"]["flags"][1]["detail"])

    def flagged(self, edits: dict[str, tuple[str, str]], preset: str = "go") -> dict[str, list[str]]:
        """What the engine says about each file that is on main as the first text and becomes the second."""
        self.write("VERIFY.yaml", f"preset: {preset}\n")
        for side in (0, 1):
            for path, texts in edits.items():
                self.write(path, texts[side])
            self.commit()
            if side == 0:
                self.git("branch", "-f", "main")
        _, self.result, _ = self.classify("--commit", "HEAD")
        found: dict[str, list[str]] = {}
        for f in self.result["tamper_check"]["flags"]:
            found.setdefault(f["path"], []).append(f["kind"])
        return found

    def test_an_existing_test_that_expects_another_value_is_flagged(self) -> None:
        found = self.flagged({"cmd/adopted_test.go": (ADOPTED, ADOPTED_AFTER), "deploy/managed_test.go": (MANAGED, MANAGED_AFTER)})
        self.assertEqual(found, {"cmd/adopted_test.go": ["changed_expectation"], "deploy/managed_test.go": ["changed_expectation"]})
        self.assertEqual((self.result["risk"]["tier"], self.result["probe"]["required"]), ("high", True))
        self.assertEqual(self.result["tamper_check"]["missing_reasons"], ["cmd/adopted_test.go", "deploy/managed_test.go"])

    def test_a_table_in_the_head_of_a_loop_that_expects_another_value_is_flagged(self) -> None:
        self.assertEqual(self.flagged({"tools/gate_test.go": (LOOP_TABLE, LOOP_TABLE_AFTER)}), {"tools/gate_test.go": ["changed_expectation"]})
        self.assertEqual((self.result["risk"]["tier"], self.result["probe"]["required"]), ("high", True))

    def test_only_what_the_loop_compares_is_an_expected_value(self) -> None:
        base = """func TestA(t *testing.T) {
	for _, c := range []struct{ in, out string; code int; run func() error }{
		{"a", "one", 1, func() error { return make("a") }},
		{"b", "two", 2, nil},
	} {
		if err := c.run(); err != nil {
			t.Fatal(err)
		}
		result := c.out
		if got, rc := f(c.in); got != result || rc != c.code {
			t.Errorf("%s: %s", c.in, got)
		}
	}
	for key, value := range map[string]string{"k1": "v1", "k2": "v2"} {
		if find(key) != value {
			t.Error(key)
		}
	}
	for _, line := range []string{"first", "second"} {
		if !strings.Contains(text, line) {
			t.Error(line)
		}
	}
	for _, k := range []Key{key("s", 1), key("s", 2)} {
		if got := read(k.Path); got != k.Skill {
			t.Error(got)
		}
	}
	for _, arg := range []string{"list", "tree"} {
		if got := run(arg); got != 0 {
			t.Error(got)
		}
	}
}
"""
        self.check_edits("go", "p/{}_test.go", base, [
            ('"one", 1', '"uno", 1'), ('"two", 2', '"two", 3'), ('{"b", "two", 2, nil},\n', ""), ('"one", 1', '"two", 1'), ('"k1": "v1"', '"k1": "v2"'), ('"k1": "v1", ', ""),
            ('"first", "second"', '"first", "other"'), (', "second"', ""), ('key("s", 2)', 'key("s", 3)')], [
            ('{"a", "one"', '{"z", "one"'), ('make("a")', 'make("z")'), ('{"b", "two", 2, nil},\n', '{"b", "two", 2, nil},\n\t\t{"c", "three", 3, nil},\n'),
            ('"k1": "v1"', '"k9": "v1"'), ('"k1": "v1"', '"k0": "v0", "k1": "v1"'), ('"first", ', '"first", "more", '), ('"list", "tree"', '"list", "other"'), ('"list", ', ""),
            ('{"a", "one", 1, func() error { return make("a") }},\n\t\t{"b", "two", 2, nil}', '{in: "b", out: "two", code: 2},\n\t\t{in: "a", code: 1, out: "one"}')])

    def test_a_value_that_is_only_handed_on_is_no_expected_value(self) -> None:
        self.check_edits("go", "p/{}_test.go", """func TestA(t *testing.T) {
	for _, c := range []struct{ ref, kind, out string }{
		{"HEAD", "git", "one"},
		{"main", "", "two"},
	} {
		cfg := &Config{Packages: []Entry{
			{Name: "tool", Ref: c.ref},
		}}
		want := Result{
			Text: c.out,
		}
		if got := build(cfg); fmt.Sprint(got) != fmt.Sprint(want) || !(&Dep{Kind: c.kind}).Holds() {
			t.Error(got)
		}
	}
	for _, rel := range []string{"apm.yml", "apm.lock"} {
		assertAbsent(t, filepath.Join(dir, filepath.FromSlash(rel)))
	}
}
""", [('"one"', '"uno"'), ('"two"', '"three"'), ('"apm.yml"', '"apm.json"')], [('"HEAD"', '"head"'), ('"git"', '"hg"')])

    def test_a_loop_table_that_is_written_differently_still_expects_the_same(self) -> None:
        old = """func TestA(t *testing.T) {
	for _, c := range []struct{ in, reason string }{
		{"a", "one"},
		{"b", ""},
	} {
		if got := f(c.in); got != c.reason {
			t.Error(got)
		}
	}
}
"""
        head, body = "for _, c := range []struct{ in, reason string }{", "\t} {\n\t\tif"
        named = old.replace(head, "cases := []struct{ in, reason string }{").replace(body, "\t}\n\tfor _, c := range cases {\n\t\tif")
        column = old.replace("in, reason string", "in, reason string; n int").replace('"one"}', '"one", 1}').replace('""}', '"", 2}').replace("f(c.in)", "f(c.in, c.n)")
        renamed = old.replace("_, c", "_, tt").replace("c.", "tt.")
        edits = {"named": named, "column": column, "renamed": renamed, "weaker": column.replace('"one", 1', '"two", 1')}
        self.assertEqual(self.flagged({f"p/{k}_test.go": (old, v) for k, v in edits.items()}), {"p/weaker_test.go": ["changed_expectation"]})

    def test_tables_in_the_loops_of_the_other_languages(self) -> None:
        self.check_edits("python", "tests/test_{}.py", """def test_a():
    for text, size in [
        ("a", 1),
        ("b", 2),
    ]:
        assert measure(text) == size
    for case in [{"in": "x", "out": "y"}, {"in": "p", "out": "q"}]:
        assert turn(case["in"]) == case["out"]
    for key, value in {"k1": 10, "k2": 20}.items():
        assert find(key) == value
""", [('("a", 1)', '("a", 2)'), ('"out": "y"', '"out": "z"'), ('"k1": 10', '"k1": 11')], [('"in": "x"', '"in": "z"'), ('"k1": 10', '"k9": 10'), ('("b", 2),', '("b", 2),\n        ("c", 3),')])
        self.check_edits("ts-bun", "tests/{}.test.ts", """it("a", () => {
  for (const [text, size] of [["a", 1], ["b", 2]]) {
    expect(measure(text)).toBe(size);
  }
  for (const { input, out } of [{ input: "x", out: "y" }, { input: "p", out: "q" }]) {
    expect(turn(input)).toBe(out);
  }
});
""", [('["a", 1]', '["a", 3]'), ('out: "y"', 'out: "z"')], [('["a", 1]', '["z", 1]'), ('input: "x"', 'input: "z"'), ('["b", 2]', '["b", 2], ["c", 3]')])
        self.check_edits("rust", "tests/{}.rs", """#[test]
fn a() {
    for (text, size) in [("a", 1), ("b", 2)] {
        assert_eq!(measure(text), size);
    }
}
""", [('("a", 1)', '("a", 3)')], [('("a", 1)', '("z", 1)'), ('("b", 2)', '("b", 2), ("c", 3)')])

    def check_edits(self, preset: str, ending: str, base: str, changes: list[tuple[str, str]], kept: list[tuple[str, str]], more: dict | None = None) -> None:
        edits = {}
        for kind, pairs in (("changed", changes), ("kept", kept)):
            for n, (old, new) in enumerate(pairs):
                self.assertEqual(base.count(old), 1, old)
                edits[ending.format(f"{kind}{n}")] = (base, base.replace(old, new))
        found = self.flagged({**edits, **(more or {})}, preset)
        self.assertEqual(found, {ending.format(f"changed{n}"): ["changed_expectation"] for n in range(len(changes))})

    def test_go_edits_of_an_existing_test(self) -> None:
        base = """func TestA(t *testing.T) {
	files := map[string]string{"a.txt": "one"}
	write(t, files)
	tests := []struct {
		in   string
		want error
	}{
		{"x", ErrOne},
		{"y", nil},
	}
	for _, tt := range tests {
		if got := load(tt.in); got != tt.want {
			t.Errorf("load %s: %v", tt.in, got)
		}
	}
	if got := read("a.txt"); got != "one" {
		t.Errorf("a.txt is %q", got)
	}
	want := `line one
line two
`
	checkText(t, "a.txt", want)
	assert.Equal(t, 3, size(files))
	if want := []string{first, second}; !slices.Equal(list(), want) {
		t.Error("list")
	}
	checkOutput(t, "one\\n"+
		"two\\n")
}
"""
        self.check_edits("go", "p/{}_test.go", base, [
            ('"x", ErrOne', '"x", ErrTwo'), ('\t\t{"y", nil},\n', ""), ('got != "one"', 'got != "two"'), ('got != "one"', 'got == "one"'),
            ('got != "one" {', 'got != "one" && !windows {'), ("line two", "line 2"), ("t, 3, size", "t, 4, size"), ('checkText(t, "a.txt"', 'checkText(t, "b.txt"'),
            ('\tif got := read("a.txt"); got != "one" {', '\tif got := read("a.txt"); windows {\n\t\tt.Log(got)\n\t} else if got != "one" {'),
            ("{first, second}", "{first, third}"), ('"x", ErrOne', '"x", ErrOne, "more"'), ('"one\\n"+\n', '"one\\n"+\n\t\t"one and a half\\n"+\n'),
            ('\tassert.Equal(t, 3, size(files))\n', '\tif !windows {\n\t\tassert.Equal(t, 3, size(files))\n\t}\n'),
        ], [
            ('"y", nil},\n', '"y", nil},\n\t\t{"z", ErrTwo},\n'), ("func TestA", "// TestA reads.\nfunc TestA"),
            ('"a.txt is %q"', '"a.txt reads %q"'), ('load(tt.in);', "load(ctx, tt.in, nil);"), ('"a.txt": "one"', '"a.txt": "one", "b.txt": "two"'),
            ("write(t, files)", "writeAll(t, files, 0o644)"), ("t, 3, size(files)", "t, 3, size(files, nil)"), ('got != "one"', 'got != "one" || more()'),
            ("\tassert.Equal(t, 3, size(files))\n", "\tassert.Equal(\n\t\tt,\n\t\t3,\n\t\tsize(files),\n\t)\n"),
            ("\tassert.Equal(t, 3, size(files))\n", "\tassert.Equal(t, 3, size(files)) // one each\n\tassert.Equal(t, 4, size(nil))\n"),
        ])

    def test_python_edits_of_an_existing_test(self) -> None:
        base = """class A(unittest.TestCase):
    def test_a(self):
        write("a.txt", "one")
        for folder in ("home", "project"):
            make(folder)
        for text, want in (
            ("x", 1),  # it's one
            ("y", 2),
        ):
            self.assertEqual(load(text), want)
        assert read("a.txt") == "one"
        with pytest.raises(ValueError):
            load("bad")
        if size() != 3:
            self.fail("size")
        self.assertEqual(show(), [
            "first",
            "second",
        ])
        self.assertEqual(text(), "one "
                         "two")
"""
        self.check_edits("python", "p/test_{}.py", base, [
            ('("x", 1)', '("x", 9)'), ('== "one"', '!= "one"'), ('== "one"', '== "one" or True'), ("(ValueError)", "(Exception)"), ("size() != 3", "size() != 4"),
            ("size() != 3", "size() != 3 and strict"), ('            "second",\n', ""), ("self.assertEqual(show()", "self.assertIn(show()"),
            ('"one "\n', '"one "\n                         "and a half "\n'),
        ], [
            ('("home", "project")', '("house", "project")'), ("# it's one", "# one"), ('write("a.txt", "one")', 'write("a.txt", "one and more")'), ('load("bad")', 'load("worse")'), ('self.fail("size")', 'self.fail("the size")'),
            ('"one "\n                         "two"', '"one " "two"'), ("load(text), want", "load(text, None), want"), ('            ("y", 2),\n', '            ("y", 2),\n            ("z", 3),\n'),
        ])

    def test_typescript_edits_of_an_existing_test(self) -> None:
        base = """describe("expected sums", () => {
  it("adds", () => {
    const input = make("one");
    expect(sum(1, 2)).toBe(3);
    expect(list(input)).toEqual({
      name: 'one',
      size: 1,
    });
    expect(page)
      .toHaveText("done");
  });
});
"""
        for preset in ("ts-bun", "ts-frontend"):
            with self.subTest(preset):
                self.check_edits(preset, "p/{}.test.ts", base, [("toBe(3)", "toBe(4)"), ("size: 1", "size: 2"), ('"done"', '"ready"'), ("toBe(3)", "toBeDefined()")], [
                    ('make("one")', 'make("one", "two")'), ('make("one")', 'make("two")'), ("expect(sum(1, 2))", "expect(sum(1, 2, 0))"), ("      size: 1,\n", "      size: 1,\n      kind: 2,\n")])

    def test_rust_edits_of_an_existing_test(self) -> None:
        base = """#[test]
fn adds<'a>() {
    let input = make("one");
    assert_eq!(sum(1, 2), 3);
    let want = vec![
        'x',
        'y',
    ];
    assert_eq!(list(&input), want);
}
"""
        self.check_edits("rust", "tests/{}.rs", base, [("2), 3)", "2), 4)"), ("        'y',\n", "")], [
            ('make("one")', 'make("two")'), ("sum(1, 2)", "sum(1, 2, 0)"), ("        'y',\n", "        'y',\n        'z',\n")])

    def check_lines(self, preset: str, path: str, test: str, changed: list[tuple[str, str]], kept: list[tuple[str, str]]) -> None:
        """Each pair is one line of a test before and after."""
        edits = {path.format(f"{kind}{n}"): (test.format(old), test.format(new))
                 for kind, pairs in (("changed", changed), ("kept", kept)) for n, (old, new) in enumerate(pairs)}
        found = self.flagged(edits, preset)
        names = {path.format(f"{kind}{n}"): pair for kind, pairs in (("changed", changed), ("kept", kept)) for n, pair in enumerate(pairs)}
        self.assertEqual([names[p] for p in names if p in found], changed)

    def test_an_edit_that_keeps_every_word_can_still_change_the_result(self) -> None:
        self.check_lines("python", "p/test_{}.py", "def test_value(x):\n    {}\n", [
            ("assert x == -1", "assert x == 1"), ("assert x == 1", "assert x == -1"), ("assert x == [1, 2]", "assert x == [2, 1]"), ("assert x in [1, 2]", "assert x not in [1, 2]"),
            ("assert x is None", "assert x is not None"), ("assert ok(x)", "assert not ok(x)"), ("assert x == 3", "assert x == 3 + 1"), ("assert x == 2 * 3", "assert x == 2 + 3"),
            ("assert x == [1, 2]", "assert x == [1, 2, 3]"), ("assert x == {'a': 1}", "assert x == {'a': 1, 'b': 2}"), ("self.assertEqual(x, 1)", "self.assertEqual(x, -1)"),
            ("self.assertEqual(x, 'a', 'bad')", "self.assertEqual(x, 'b', 'bad')"), ("assert x == 'a'", "assert x == 'a' + 'b'"),
        ], [])

    def test_a_message_or_an_argument_is_not_an_expected_value(self) -> None:
        self.check_lines("python", "p/test_{}.py", "def test_value(x):\n    {}\n", [], [
            ('assert x == 1, "bad"', 'assert x == 1, "wrong value"'), ("assert x == 1", 'assert x == 1, "wrong value"'), ('assert x == 1, "bad"', "assert x == 1, f'got {x}'"),
            ('assert int("1") == 1', 'assert int("1", base=10) == 1'), ('assert str(x).strip() == "a"', 'assert str(x).strip(" ") == "a"'),
            ('self.assertEqual(x, 1, "bad")', 'self.assertEqual(x, 1, "wrong")'), ('self.assertEqual(x, 1, msg="bad")', 'self.assertEqual(x, 1, msg="wrong")'), ('self.assertTrue(x, "bad")', 'self.assertTrue(x, "wrong")'),
            ("self.assertEqual(f(x), 1)", "self.assertEqual(f(x, -2, 'y'), 1)"), ("assert x == 1", "assert x == 1 and y != -2"), ("assert x == 1", "assert (x == 1)"),
        ])

    def test_signs_order_and_messages_in_the_other_languages(self) -> None:
        go = [("got != -1", "got != 1"), ("got != 1", "got != -1"), ("ok", "!ok"), ("got != 3", "got != 3+1")], [("f(1) != 2", 'f(1, -1, "x") != 2'), ("got != 1", 'got != 1 || !has(out, "b")')]
        self.check_lines("go", "p/{}_test.go", "func TestA(t *testing.T) {{\n\tif {} {{\n\t\tt.Error(1)\n\t}}\n}}\n", *go)
        self.check_lines("go", "r/{}_test.go", "func TestA(t *testing.T) {{\n\tt.Run(name, func(t *testing.T) {{\n\t\tif {} {{\n\t\t\tt.Error(1)\n\t\t}}\n\t}})\n}}\n", *go)
        self.check_lines("go", "q/{}_test.go", "func TestA(t *testing.T) {{\n\t{}\n}}\n", [
            ("assert.Equal(t, []int{1, 2}, got)", "assert.Equal(t, []int{2, 1}, got)"), ('assert.EqualError(t, err, "a")', 'assert.EqualError(t, err, "b")'), ('assertPaths(t, "a")', 'assertPaths(t, "a", "b")'),
            ("assert.True(t, ok)", "assert.True(t, !ok)")], [
            ('assert.Equal(t, 1, got, "bad")', 'assert.Equal(t, 1, got, "wrong")'), ('assert.True(t, ok, "bad")', 'assert.True(t, ok, "wrong")')])
        self.check_lines("rust", "tests/{}.rs", "#[test]\nfn a() {{\n    {}\n}}\n", [
            ("assert_eq!(x, -1);", "assert_eq!(x, 1);"), ("assert!(ok);", "assert!(!ok);"), ("assert_eq!(x, vec![1, 2]);", "assert_eq!(x, vec![2, 1]);")], [
            ('assert!(ok, "bad");', 'assert!(ok, "wrong");'), ('assert_eq!(x, 1, "bad {}", y);', 'assert_eq!(x, 1, "wrong {}", y);')])
        self.check_lines("ts-bun", "p/{}.test.ts", 'it("a", () => {{\n  {}\n}});\n', [
            ("expect(x).toBe(-1);", "expect(x).toBe(1);"), ("expect(x).toBe(1);", "expect(x).not.toBe(1);"), ("expect(x).toEqual([1, 2]);", "expect(x).toEqual([2, 1]);"), ("expect(x).toEqual([1]);", "expect(x).toEqual([1, 2]);")], [
            ('assert(ok, "bad");', 'assert(ok, "wrong");'), ('expect(f(1)).toBe(2);', 'expect(f(1, "x")).toBe(2);')])

    def test_a_renamed_name_is_not_another_expectation(self) -> None:
        old = "func TestA(t *testing.T) {\n\twant := 1\n\tif got := 2; got != want {\n\t\tt.Error(got)\n\t}\n\tassert.Equal(t, lib.Open(1), StatusOK)\n}\n"
        self.assertEqual(self.flagged({
            "lib/api.go": ("package lib\n\nfunc open() {}\n\nfunc Open() {}\n", "package lib\n\nfunc open() {}\n\nfunc Start() {}\n"),
            "p/a_test.go": (old, old.replace("want", "expected").replace("lib.Open", "lib.Start")),
            "p/b_test.go": (old, old.replace("lib.Open", "lib.Start").replace("StatusOK", "StatusGone")),
        }), {"p/b_test.go": ["changed_expectation"]})

    def test_a_test_that_expects_another_value_after_a_move_is_flagged(self) -> None:
        text = "func TestA(t *testing.T) {\n\tif got := f(); got != 1 {\n\t\tt.Error(got)\n\t}\n}\n"
        self.assertEqual(self.flagged({"p/a_test.go": (text, "package p\n"), "p/b_test.go": ("package p\n", text.replace("!= 1", "!= 2")),
                                       "q/c_test.go": (text.replace("TestA", "TestC"), "package q\n"), "q/d_test.go": ("package q\n", text.replace("TestA", "TestC"))}),
                         {"p/b_test.go": ["changed_expectation"]})

    def test_a_changed_model_is_flagged(self) -> None:
        # Pull request 264 of apm-go changed this line in three copies of its model of who owns a deployed file.
        path = "skills/verify-deploy-ownership/model/DeployOwnership.tla"
        old = 'Placement(k, b) ==\n  ELSE IF k = "verbatim" /\\ b.project.disk = b.project.package\n       THEN "adopt"\n       ELSE "skip"\n'
        new = old.replace('k = "verbatim" /\\ ', "")
        for preset in ("go", "python", "rust", "ts-bun", "ts-frontend"):
            with self.subTest(preset):
                found = self.flagged({**{f"{root}/{path}": (old, new) for root in (".apm", ".agents", ".claude")}, "model/New.tla": ("", "")}, preset)
                self.assertEqual(found, {f"{root}/{path}": ["changed_model"] for root in (".apm", ".agents", ".claude")})
                self.assertEqual((self.result["risk"]["tier"], self.result["probe"]["required"]), ("high", True))
        self.write("model/Other.tla", "new\n")
        self.git("branch", "-f", "main")
        self.assertEqual(self.classify()[1]["tamper_check"]["flags"], [])

    def test_a_deleted_test_file_is_flagged(self) -> None:
        (self.root / "a_test.go").unlink()
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result)), (1, ["protected_test", "removed_test"]))

    def test_a_table_in_the_head_of_a_loop_may_get_more_rows(self) -> None:
        table = 'func TestKey(t) {\n\tfor key, want := range map[string]string{"": "", "a/b": "a/b"} {\n\t\tif key(key) != want {\n\t\t\tt.Error(1)\n\t\t}\n\t}\n}\n'
        start = self.git("rev-parse", "HEAD")
        for after, want in ((table.replace('"a/b": "a/b"}', '"a//b": "a//b", "a/b": "a/b"}'), {}),
                            (table.replace('"a/b": "a/b"}', '"a/b": "b"}'), {"k_test.go": ["changed_expectation"]}),
                            (table.replace('"": "", ', ""), {"k_test.go": ["changed_expectation"]})):
            with self.subTest(after):
                self.assertEqual(self.flagged({"k_test.go": (table, after)}), want)
                self.git("reset", "-q", "--hard", start)

    def test_additions_and_moves_are_not_flagged(self) -> None:
        moved = "func TestB(t) {\n\tt.Error(3)\n}\n"
        self.write("a_test.go", TEST.replace(moved, "") + "\nfunc TestC(t) {\n\tt.Skip()\n}\n")
        self.write("b_test.go", moved)
        self.write("golden/new.txt", "new\n")
        rc, result, out = self.classify()
        self.assertEqual((rc, self.kinds(result), result["risk"]["tier"]), (0, [], "low"))
        self.assertIn("new test with a skip: a_test.go TestC", out)

    def test_a_test_that_is_switched_off_while_it_moves_is_flagged(self) -> None:
        moved = "func TestB(t) {\n\tt.Error(3)\n}\n"
        for kind, text in {"added_skip": moved.replace("\tt.Error", "\tt.Skip()\n\tt.Error"), "added_skip ": "var _ = t.Skip()\n" + moved,
                           "added_suppression": moved.replace("(3)", "(3) //nolint")}.items():
            with self.subTest(text):
                self.git("checkout", "-q", "--", ".")
                self.write("a_test.go", TEST.replace(moved, ""))
                self.write("b_test.go", text)
                rc, result, _ = self.classify()
                self.assertEqual((rc, self.kinds(result), result["risk"]["tier"], result["probe"]["required"]), (1, [kind.strip()], "high", True))
                self.assertEqual(result["tamper_check"]["missing_reasons"], ["b_test.go"])

    def test_a_test_that_was_off_already_may_move(self) -> None:
        moved = "func TestB(t) {\n\tt.Skip() //nolint\n\tt.Error(3)\n}\n"
        self.write("a_test.go", TEST.replace("func TestB(t) {\n\tt.Error(3)\n}\n", moved))
        self.commit()
        self.git("branch", "-f", "main")
        self.write("a_test.go", TEST.replace("func TestB(t) {\n\tt.Error(3)\n}\n", ""))
        self.write("b_test.go", moved)
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result)), (0, []))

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


class Announced(Case):
    """A change of an existing test that the contract named before work is no surprise. Everything else still is."""

    TABLE = "func TestTable(t) {\n\ttests := []row{\n\t\t{\"a\", 1},\n\t\t{\"b\", 2},\n\t}\n\tt.Error(tests)\n}\n"

    def setUp(self) -> None:
        super().setUp()
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "protected_tests": ["golden/**", "kept/**"]}))
        self.write("cmd/a_test.go", MANAGED)
        self.write("kept/table_test.go", self.TABLE)
        self.write("model/m.tla", "x = 1\n")
        self.commit()
        self.git("branch", "-f", "main")

    def announce(self, *lines: str) -> None:
        text = CONTRACT.format(commands="echo ok demo", risk="low", protected="golden/**\n**/testdata/**\nkept/**")
        self.brief.write_text(text.replace("## Scope", "```expected-test-changes\n" + "".join(f"{x}\n" for x in lines) + "```\n\n## Scope"), encoding="utf-8")

    def tier(self) -> tuple[str, bool]:
        _, result, _ = self.classify("--contract", str(self.brief))
        return result["risk"]["tier"], result["probe"]["required"]

    def test_an_announced_value_or_model_is_low_and_an_unannounced_one_is_high(self) -> None:
        self.write("cmd/a_test.go", MANAGED_AFTER)
        self.write("model/m.tla", "x = 2\n")
        self.announce()
        self.assertEqual(self.tier(), ("high", True))
        self.announce("cmd/a_test.go: TestSkillDirectoryIsManaged -- a name in another case is the same folder on Windows")
        self.assertEqual(self.tier(), ("high", True))
        self.announce("cmd/a_test.go: TestSkillDirectoryIsManaged -- a name in another case is the same folder on Windows", "model/m.tla -- the rule about x")
        self.assertEqual(self.tier(), ("low", False))
        rc, result, out = self.classify("--contract", str(self.brief))
        # It is still shown and still needs its reason in the commit, which is what CI sees.
        self.assertEqual((rc, self.kinds(result), result["tamper_check"]["missing_reasons"]), (1, ["changed_expectation", "changed_model"], ["cmd/a_test.go", "model/m.tla"]))
        self.assertIn("announced before work: the rule about x", out)
        self.assertEqual(self.classify()[1]["risk"]["tier"], "high")
        self.assertIn("note: pass --contract to apply what it announced before work", self.classify()[2])

    def test_only_the_named_test_is_covered(self) -> None:
        self.write("cmd/a_test.go", MANAGED_AFTER + "")
        for line in ("cmd/a_test.go: TestOther -- x", "cmd/a_test.go -- x", "cmd/b_test.go: TestSkillDirectoryIsManaged -- x"):
            with self.subTest(line):
                self.announce(line)
                self.assertEqual(self.tier(), ("high", True))

    def test_a_removed_or_switched_off_test_cannot_be_announced(self) -> None:
        for path, old, new in (("a_test.go", "func TestB(t) {\n\tt.Error(3)\n}\n", ""), ("a_test.go", "\tt.Error(3)\n", "\tt.Skip()\n\tt.Error(3)\n"),
                               ("a_test.go", "\tt.Error(2)\n", "")):
            with self.subTest(new):
                self.git("checkout", "-q", "--", ".")
                self.write(path, TEST.replace(old, new))
                self.announce("a_test.go: TestA -- x", "a_test.go: TestB -- x")
                self.assertEqual(self.tier(), ("high", True))

    def test_a_test_may_go_with_the_function_it_tested(self) -> None:
        gone = "func archivePath(dir, name string) string {\n\tname = clean(name)\n\treturn join(dir, name + suffix)\n}\n"
        other = "func keep() {\n\tstay()\n}\n"
        test = "func TestArchivePath_Zip(t) {\n\tif archivePath(a, b) != c {\n\t\tt.Error(1)\n\t}\n}\n"
        renamed = gone.replace("archivePath(", "archiveName(")
        self.write("lib/p.go", other + gone)
        self.write("lib/p_test.go", TEST + test)
        self.commit()
        self.git("branch", "-f", "main")
        for product, tests, announced, want in (
            (other, TEST, True, "low"),
            (other, TEST, False, "high"),  # it can have been a check that was needed
            (other + gone, TEST, True, "high"),
            (other + renamed, TEST, True, "high"),  # the same code under another name, and nothing tests it
            (other + renamed, TEST + test.replace("archivePath", "archiveName").replace("ArchivePath", "ArchiveName"), True, "low"),
        ):
            with self.subTest(product=product, tests=tests, announced=announced):
                self.write("lib/p.go", product)
                self.write("lib/p_test.go", tests)
                self.announce(*(["lib/p_test.go: TestArchivePath_Zip -- archivePath is no longer needed"] if announced else []))
                self.assertEqual(self.tier()[0], want)

    def test_a_protected_file_that_only_grew(self) -> None:
        path, row = "kept/table_test.go", "\t\t{\"c\", 3},\n"
        grown = self.TABLE.replace("\t}\n", row + "\t}\n")
        for text, announced, want in (
            (self.TABLE + "\nfunc TestMore(t) {\n\tt.Error(1)\n}\n", False, "low"),  # a new test beside the others
            (grown, False, "high"), (grown, True, "low"),
            (self.TABLE.replace('{"b", 2}', '{"b", 3}') + row, True, "high"),  # a line of it changed
            (self.TABLE.replace("\ttests :=", "\tt.Skip()\n\ttests :="), True, "high"),
            (self.TABLE.replace("\ttests :=", "\treturn\n\ttests :="), True, "high"),
            (self.TABLE + "\nfunc TestMain(m) {\n\tos.Exit(0)\n}\n", False, "high"),
        ):
            with self.subTest(text):
                self.write(path, text)
                self.announce(*([f"{path} -- rows for the new flag"] if announced else []))
                self.assertEqual(self.tier()[0], want)
        self.write(path, self.TABLE)
        self.write("golden/out.txt", "hello\nmore\n")
        self.announce("golden/out.txt -- one more line")
        self.assertEqual(self.tier()[0], "low")

    def test_the_proof_reads_the_same_contract(self) -> None:
        self.write("cmd/a_test.go", MANAGED_AFTER)
        self.commit("x\n\nTest-Change-Reason: cmd/a_test.go -- the same folder")
        self.announce("cmd/a_test.go: TestSkillDirectoryIsManaged -- the same folder")
        for _ in range(2):  # an announced change in an earlier proof is no mark against the next one
            rc, proof, out = self.prove()
            self.assertEqual((rc, proof["risk"]["tier"], proof["probe"]["required"]), (0, "low", False), out)

    def test_an_announcement_has_to_name_something_that_exists(self) -> None:
        for line, problem in (("cmd/a_test.go: TestGone -- x", "main has no TestGone in cmd/a_test.go"), ("gone_test.go: TestA -- x", "main has no gone_test.go"),
                              ("cmd/*_test.go: TestA -- x", "main has no cmd/*_test.go"), ("cmd/a_test.go: TestSkillDirectoryIsManaged", "has no reason")):
            with self.subTest(line):
                self.announce(line)
                rc, _, out = self.run_verify("contract", "--contract", str(self.brief))
                self.assertEqual(rc, 1)
                self.assertIn(problem, out)


class Risk(Case):
    def test_an_inner_change_with_a_new_test_is_low(self) -> None:
        self.write("cmd/run.go", "package cmd\nc.Flags().Bool(x)\nvar y = 2\n")
        self.write("b_test.go", "func TestNew(t) {\n\tt.Error(1)\n}\n")
        rc, result, _ = self.classify()
        self.assertEqual((rc, result["risk"]["tier"], result["probe"]["required"]), (0, "low", False))
        self.assertIn("risk_tier: low\nprobe: not required\nresult: PASS\n", self.classify()[2])

    def test_a_high_risk_path_is_high_and_runs_the_deep_tests(self) -> None:
        for path, text in (("auth/key.go", "package auth\n\nvar k = 1\n"), ("ui/new.go", "package ui\n")):
            with self.subTest(path):
                self.git("checkout", "-q", "--", ".")
                self.git("clean", "-fdq")
                self.write(path, text)
                rc, result, _ = self.classify()
                self.assertEqual((rc, result["risk"]["categories"], result["risk"]["tier"], result["probe"]["required"]), (0, ["high_risk_paths"], "high", True))
                self.assertIn("echo ok robust", [s["run"] for s in self.prove()[1]["contract_e2e"]["steps"]])

    API = "// Open opens.\nfunc Open() {}\n\nfunc (c *Conn) Close(now bool) error {\n}\n\nfunc (c *conn) Close() {}\n\nfunc inner() {}\n"
    CLI = "package cmd\nc.Flags().StringVar(&x, \"limit\", \"\", \"how many\")\nflag.Bool(\"v\", false, \"more\")\nUse: \"find [term]\",\n"

    def removed(self, path: str, old: str, new: str) -> list[str]:
        self.git("checkout", "-q", "--", ".")
        text = {"lib/api.go": self.API, "cmd/run.go": self.CLI}[path]
        self.assertIn(old, text)
        self.write(path, text.replace(old, new))
        _, result, _ = self.classify()
        self.assertEqual(result["risk"]["tier"], "high" if result["risk"]["categories"] else "low")
        return [r.removeprefix("removed_lines: ") for r in result["probe"]["reasons"]]

    def test_a_removed_function_flag_or_command_is_high(self) -> None:
        self.write("lib/api.go", self.API)
        self.write("cmd/run.go", self.CLI)
        self.commit()
        self.git("branch", "-f", "main")
        for path, old, new, name in (("lib/api.go", "func Open() {}\n", "", "Open"), ("lib/api.go", "func Open()", "func Start()", "Open"),
                                     ("lib/api.go", "func Open()", "func open()", "Open"), ("lib/api.go", "func (c *Conn) Close(now bool) error {\n}\n", "", "Conn.Close"),
                                     ("cmd/run.go", '"limit"', '"max"', "limit"), ("cmd/run.go", 'flag.Bool("v", false, "more")\n', "", "v"),
                                     ("cmd/run.go", '"find [term]"', '"search [term]"', "find")):
            with self.subTest(name):
                self.assertEqual(self.removed(path, old, new), [f"{path} no longer has {name}"])
        self.git("checkout", "-q", "--", ".")
        (self.root / "lib/api.go").unlink()
        self.assertEqual(len(self.classify()[1]["risk"]["categories"]), 2)

    def test_what_is_added_moved_or_described_differently_is_not_removed(self) -> None:
        self.write("lib/api.go", self.API)
        self.write("cmd/run.go", self.CLI)
        self.commit()
        self.git("branch", "-f", "main")
        for path, old, new in (("cmd/run.go", '"how many"', '"how many results"'), ("cmd/run.go", '"find [term]"', '"find [term] [path]"'), ("lib/api.go", "// Open opens.", "// Open starts."),
                               ("lib/api.go", "Close(now bool)", "Close(force bool)"), ("lib/api.go", "func inner() {}\n", "func More() {}\n"), ("lib/api.go", "func (c *conn) Close() {}\n", "")):
            with self.subTest(new):
                self.assertEqual(self.removed(path, old, new), [])

    def test_a_project_can_say_what_counts_as_removed(self) -> None:
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "removed_lines": [{"pattern": "json:\"([^\",]+)", "paths": ["lib/**"]}]}))
        self.write("lib/api.go", self.API + '\tName string `json:"name"`\n')
        self.write("cmd/run.go", self.CLI + '\tName string `json:"name"`\n')
        self.commit()
        self.git("branch", "-f", "main")
        self.assertEqual(self.removed("lib/api.go", "func Open() {}\n", ""), ["lib/api.go no longer has name"])
        self.assertEqual(self.removed("cmd/run.go", "flag.Bool", "x.Bool"), [])

    def test_nothing_outside_the_module_can_use_an_internal_go_package(self) -> None:
        self.write("VERIFY.yaml", "preset: go\n")
        for folder in ("lib", "internal/lib", "cmd/app/internal"):
            self.write(f"{folder}/api.go", self.API)
        self.write("internal/lib/cli.go", self.CLI)
        self.commit()
        self.git("branch", "-f", "main")
        for folder in ("lib", "internal/lib", "cmd/app/internal"):
            self.write(f"{folder}/api.go", self.API.replace("func Open() {}\n", ""))
        self.write("internal/lib/cli.go", self.CLI.replace('"limit"', '"max"'))
        self.assertEqual(self.classify()[1]["risk"]["reasons"],
                         ["removed_lines: lib/api.go no longer has Open", "removed_lines: internal/lib/cli.go no longer has limit"])

    def test_a_test_under_a_high_risk_path_is_low(self) -> None:
        self.write("auth/key_test.go", "func TestKey(t) {\n\tt.Error(1)\n}\n")
        self.assertEqual(self.classify()[1]["risk"]["tier"], "low")

    def test_a_line_moved_inside_the_package_is_low(self) -> None:
        self.write("lib/api.go", "func inner() {}\n")
        self.write("lib/open.go", "func Open() {}\n")
        self.assertEqual(self.classify()[1]["risk"]["tier"], "low")

    def test_the_change_cannot_rewrite_the_rules_that_judge_it(self) -> None:
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "high_risk_paths": ["lib/**"]}))
        self.write("auth/key.go", "package auth\n\nvar k = 1\n")
        self.commit()
        _, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((result["risk"]["categories"], result["rule_files"]), (["high_risk_paths"], ["VERIFY.yaml"]))

    def test_a_workflow_that_picks_the_engine_is_for_a_person(self) -> None:
        self.write(".github/workflows/ci.yml", "jobs: {}\n")
        self.write(".github/workflows/gate.yml", "  - uses: actions/checkout@v4\n    with:\n      path: .verify-engine\n")
        self.assertEqual(self.classify()[1]["rule_files"], [".github/workflows/gate.yml"])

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
        self.put(CASE, again, rule={**RULE, "ask": ""})
        self.assertIn("the rule of class deletes needs ask", self.classify()[2])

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

    def put_case(self, case: dict, name: str | None = None) -> None:
        self.write(f"verification/cases/{name or case['id']}.json", json.dumps(case))

    def test_two_branches_that_each_register_a_case_merge_without_a_conflict(self) -> None:
        self.on_main(CASE, rule=RULE)
        for branch, pr in (("one", 2), ("two", 3)):
            self.git("switch", "-q", "-C", branch, "main")
            self.put_case({**CASE, "id": f"{pr}-1", "pull_request": pr})
            self.commit()
            self.assertEqual(self.classify()[0], 0)
        self.git("merge", "-q", "--no-edit", "one")  # fails on a conflict
        rc, _, out = self.run_verify("register")
        self.assertEqual(rc, 0, out)
        self.assertIn("class: deletes: 3 case(s) (3 fixed)", out)

    def test_a_case_in_its_own_file_counts_like_one_in_the_register(self) -> None:
        self.put_case({**CASE, "id": "2-1", "pull_request": 2})
        self.assertIn("class deletes has 2 cases; give it a rule", self.classify()[2])
        for text, want in (("[]", "holds no case"), (json.dumps({**CASE, "id": "9-9"}), "holds case 9-9; name the file after it")):
            self.write("verification/cases/2-1.json", text)
            self.assertIn(want, self.classify()[2])
        # Once it is on main, taking it away is as visible as in the register.
        self.put(CASE, rule=RULE)
        self.put_case({**CASE, "id": "2-1", "pull_request": 2})
        self.commit()
        self.git("branch", "-f", "main")
        (self.root / "verification" / "cases" / "2-1.json").unlink()
        rc, data, _ = self.classify()
        self.assertEqual((rc, [(f["kind"], f["path"]) for f in data["tamper_check"]["flags"]]), (1, [("forgotten_case", "verification/cases/2-1.json")]))

    def test_a_case_that_main_got_later_is_not_one_this_branch_removed(self) -> None:
        self.git("switch", "-q", "main")
        later = {**CASE, "id": "2-1", "class": "crash"}
        self.write("verification/replay.json", json.dumps({**REPLAY, "cases": [CASE, later], "classes": {**REPLAY["classes"], "crash": {"mistake": "x"}}}))
        self.commit()
        self.git("switch", "-q", "work")
        self.write("lib/more.go", "package lib\n")
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, self.kinds(result), result["risk"]["tier"]), (0, [], "low"))
        self.git("merge", "-q", "--no-edit", "main")
        self.write("verification/replay.json", json.dumps(REPLAY))
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, self.kinds(result), result["risk"]["tier"]), (1, ["forgotten_case"], "high"))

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
        self.assertEqual((rc, [s["run"] for s in proof["contract_e2e"]["steps"]]), (0, ["sh ./run.sh TestReplay", "sh ./run.sh TestKeeps", "echo ok demo"]))

    def test_a_similar_change_runs_only_the_tests_that_guard_its_class(self) -> None:
        self.write("run.sh", "echo ok $1\n")
        self.write("sub/run.sh", "echo ok $1\n")
        for path, name in (("b_test.go", "TestSecond"), ("sub/c_test.go", "TestThird"), ("b_test.go", "TestOfAnotherClass")):
            self.write(path, ((self.root / path).read_text(encoding="utf-8") if (self.root / path).exists() else "") + f"func {name}(t) {{\n\tt.Error(1)\n}}\n")
        cases = [CASE, {**CASE, "id": "2-1", "tests": [{"path": "b_test.go", "name": "TestSecond"}]},
                 {**CASE, "id": "3-1", "tests": [{"path": "sub/c_test.go", "name": "TestThird"}, {"path": "a_test.go", "name": "TestReplay"}]},
                 {**CASE, "id": "4-1", "status": "open", "tests": []},
                 {**CASE, "id": "5-1", "class": "crash", "tests": [{"path": "b_test.go", "name": "TestOfAnotherClass"}]}]
        self.put(*cases, rule={**RULE, "run": "echo ok the whole package"}, crash={"mistake": "it crashes"})
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "run_tests": "sh {dir}/run.sh '{names}'"}))
        self.commit()
        self.git("branch", "-f", "main")
        self.write("cmd/clean.go", "package cmd\nremove(x)\n")
        self.commit("x\n\nRecurrence-Check: deletes -- TestSecond")
        self.contract_with("deletes: only its own files")
        rc, proof, out = self.prove()
        self.assertEqual((rc, [s["run"] for s in proof["contract_e2e"]["steps"]]),
                         (0, ["sh ./run.sh 'TestReplay|TestSecond'", "sh sub/run.sh 'TestThird'", "echo ok demo"]), out)
        self.assertIn("warn: verification/replay.json: the rule of class deletes has `run`, which nothing reads", out)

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


class InlineTests(Case):
    """A language that keeps its unit tests in the source file: that part is a test everywhere, the rest is product code."""

    CODE = "package cmd\nvar y = {0}\n\n#[cfg(test)]\nmod tests {{\nfunc TestOld(t) {{\n\tt.Error(1)\n}}\n{1}}}\n"
    NEW = "func TestInner(t) {\n\tt.Error(remove(1))\n}\n"

    def setUp(self) -> None:
        super().setUp()
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "tamper_inline_tests": "^#\\[cfg\\(test\\)\\]"}))
        self.write("cmd/inner.go", self.CODE.format("broken", ""))
        self.write("run.sh", "true\n")
        self.write("cmd/run.sh", 'grep -q "func $1(" cmd/inner.go || { echo no tests to run; exit 0; }\ngrep -q "y = fixed" cmd/inner.go && echo ok\n')
        self.commit()
        self.git("branch", "-f", "main")

    def test_a_fix_and_its_test_in_one_file_are_replayed(self) -> None:
        self.write("cmd/inner.go", self.CODE.format("fixed", self.NEW))
        entry = {**CASE, "id": "2-1", "class": "crash", "tests": [{"path": "cmd/inner.go", "name": "TestInner"}]}
        self.write("verification/replay.json", json.dumps({**REPLAY, "classes": {**REPLAY["classes"], "crash": {"mistake": "it crashes"}}, "cases": [CASE, entry]}))
        self.commit("fix: y")
        rc, _, out = self.run_verify("replay", "--new")
        self.assertEqual(rc, 0, out)

    def test_a_new_test_in_a_source_file_counts_as_the_test_of_a_fix(self) -> None:
        probed = self.git("rev-parse", "HEAD")
        self.write("cmd/inner.go", self.CODE.format("fixed", ""))
        self.commit()
        self.assertEqual(self.classify("--commit", "HEAD", "--since", probed)[1]["since"]["test_files"], [])
        self.write("cmd/inner.go", self.CODE.format("fixed", self.NEW))
        self.commit()
        self.assertEqual(self.classify("--commit", "HEAD", "--since", probed)[1]["since"]["test_files"], ["cmd/inner.go"])

    def test_a_class_rule_looks_at_the_product_code_only_and_takes_an_inline_test_as_the_answer(self) -> None:
        self.write("verification/replay.json", json.dumps({**REPLAY, "classes": {"deletes": {"mistake": "x", "rule": RULE}}}))
        self.commit()
        self.git("branch", "-f", "main")
        self.write("cmd/inner.go", self.CODE.format("fixed", self.NEW))
        self.assertEqual(self.classify()[1]["recurring"], [])
        self.write("cmd/inner.go", self.CODE.format("remove(x)", self.NEW))
        self.commit("x\n\nRecurrence-Check: deletes -- TestInner")
        self.assertEqual(self.classify("--commit", "HEAD")[1]["recurring"][0]["test"], {"path": "cmd/inner.go", "name": "TestInner"})


class Drift(Case):
    """Settings that no longer match the project protect nothing, so they stop the change that leaves them behind."""

    def rules(self, **changes: object) -> None:
        self.write("VERIFY.yaml", as_yaml({**CONFIG, **changes}))

    def test_a_moved_module_takes_its_settings_along(self) -> None:
        (self.root / "auth").rename(self.root / "login")
        rc, result, out = self.classify()
        self.assertEqual((rc, result["risk"]["categories"]), (1, ["high_risk_paths"]))
        self.assertIn("VERIFY.yaml names auth/**, and no file matches it", out)
        self.rules(high_risk_paths=["login/**", "ui/**"])
        self.assertEqual(self.classify()[0], 0)
        self.commit("move")
        self.assertEqual(self.classify("--commit", "HEAD")[0], 0)

    def test_every_kind_of_path_is_checked(self) -> None:
        cases = {
            "protected_tests": {"protected_tests": ["gone/**"]},
            "high_risk_paths": {"high_risk_paths": ["gone/**"]},
            "contract_e2e": {"contract_e2e": ["echo ok", {"run": "echo ok", "paths": ["parser/**", "gone/**"]}]},
            "removed_lines": {"removed_lines": ["x", {"pattern": "x", "paths": ["gone/**"]}]},
            "contract_extra": {"contract_extra": "gone/**"},
            "probe_extra": {"probe_extra": "gone/**"},
        }
        for where, changes in cases.items():
            with self.subTest(where):
                self.rules(**changes)
                rc, result, _ = self.classify()
                self.assertEqual((rc, len(result["drift"]["problems"])), (1, 1))
                self.assertIn("VERIFY.yaml names gone/**", result["drift"]["problems"][0])
        self.rules()
        classes = {"deletes": {"mistake": "x", "rule": {**RULE, "always": ["cmd/gone.go"]}}}
        self.write("verification/replay.json", json.dumps({**REPLAY, "classes": classes}))
        self.assertIn("the rule of class deletes names cmd/gone.go", self.classify()[2])

    def test_a_path_of_the_preset_that_matches_nothing_is_normal(self) -> None:
        self.assertNotIn("testdata", "".join(self.classify()[1]["drift"]["problems"]))

    def test_a_project_without_a_file_the_preset_calls_a_test_is_a_warning(self) -> None:
        for name in ("a_test.go", "golden/out.txt"):
            (self.root / name).unlink()
        self.assertIn("weakened tests cannot be found", self.classify()[1]["drift"]["warnings"][0])

    def test_tests_inside_the_source_files_are_tests(self) -> None:
        for name in ("a_test.go", "golden/out.txt"):
            (self.root / name).unlink()
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "tamper_inline_tests": "^#\\[cfg\\(test\\)\\]"}))
        self.commit()
        self.git("branch", "-f", "main")
        self.assertEqual(len(self.classify()[1]["drift"]["warnings"]), 1)
        self.write("lib/api.go", "func Open() {}\n\n#[cfg(test)]\nmod tests {\nfunc TestOpen(t) {\n\tt.Error(1)\n}\n}\n")
        self.assertEqual(self.classify()[1]["drift"]["warnings"], [])

    def test_settings_that_cannot_be_read_are_a_setup_error(self) -> None:
        self.write("VERIFY.yaml", "preset: go\nrisk: high\n")
        rc, _, out = self.classify()
        self.assertEqual(rc, 2)
        self.assertIn("VERIFY.yaml:2: unknown key risk", out)

    def test_a_change_cannot_escape_by_removing_the_settings(self) -> None:
        (self.root / "VERIFY.yaml").unlink()
        self.write("golden/out.txt", "changed\n")
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result), result["rule_files"]), (1, ["protected_test"], ["VERIFY.yaml"]))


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
        self.assertEqual(proof["contract_e2e"]["skipped"], [])

    def test_a_command_with_paths_runs_only_when_one_of_them_changed(self) -> None:
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "contract_e2e": ["echo ok always", *CONFIG["contract_e2e"], {"run": "echo ok both", "paths": ["lib/**", "cmd/**"]}]}))
        self.commit()
        self.git("branch", "-f", "main")
        for path, text, want in (("lib/api.go", "func Open() {}\n", ["echo ok always", "echo ok both"]), ("other/a.go", "package other\n", ["echo ok always"]),
                                 ("parser/keep.txt", None, ["echo ok always", "echo ok parser"])):
            with self.subTest(path):
                self.git("reset", "-q", "--hard", "main")
                if text is None:
                    self.write("parser/other.txt", "")
                    (self.root / path).unlink()
                else:
                    self.write(path, text)
                self.commit()
                _, proof, out = self.prove()
                self.assertEqual([s["run"] for s in proof["contract_e2e"]["steps"]], [*want, "echo ok demo"])
                self.assertEqual(len(want) + len(proof["contract_e2e"]["skipped"]), 3)
                self.assertEqual(out.count("skip  "), 3 - len(want))

    def test_a_command_can_ask_what_the_change_started_from(self) -> None:
        self.write("lib/api.go", "func Open() {}\n")
        self.commit()
        self.contract(commands='test "$VERIFY_BASE" = "$(git rev-parse main)"')
        self.assertEqual(self.prove()[0], 0)

    def test_the_checks_run_at_the_same_time(self) -> None:
        # Each waits for the other, so one after another never ends well.
        meet = "touch ../{0}; for i in $(seq 100); do test -f ../{1} && echo ok && exit 0; sleep 0.1; done; exit 1"
        self.contract(commands=meet.format("a", "b") + "\n" + meet.format("b", "a"))
        rc, proof, out = self.prove()
        self.assertEqual(rc, 0, out)
        self.assertLess(proof["contract_e2e"]["seconds"], sum(s["seconds"] for s in proof["contract_e2e"]["steps"]))
        self.assertGreaterEqual(proof["seconds"], proof["contract_e2e"]["seconds"])

    def test_a_slow_command_is_named_but_does_not_fail(self) -> None:
        self.write("VERIFY.yaml", as_yaml({**CONFIG, "target_sec": 1}))
        self.commit()
        self.git("branch", "-f", "main")
        self.contract(commands="sleep 2; echo ok slow\necho ok fast")
        rc, _, out = self.prove()
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"slow: these checks took \d+ seconds, and the target is 1: sleep 2; echo ok slow \(\d")
        self.assertNotIn("echo ok fast (", out.partition("slow: ")[2])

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
        self.write("VERIFY.yaml", as_yaml(rules))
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
    def without_settings(self, *markers: str) -> None:
        self.git("switch", "-q", "main")
        self.git("rm", "-q", "-r", "verification", "VERIFY.yaml")
        for name in markers:
            self.write(name, "")
        self.commit()
        self.git("switch", "-q", "-c", "install")

    def test_a_project_no_preset_fits_is_a_setup_error(self) -> None:
        self.without_settings()
        rc, _, out = self.classify("--commit", "HEAD")
        self.assertEqual(rc, 2)
        self.assertIn("has none of go.mod, Cargo.toml, pyproject.toml, package.json in its root", out)

    def test_a_project_without_settings_gets_the_preset_of_its_language(self) -> None:
        self.without_settings("go.mod")
        self.write("a_test.go", TEST.replace("func TestB(t) {\n", "func TestB(t) {\n\tt.Skip()\n"))
        rc, result, _ = self.classify()
        self.assertEqual((rc, self.kinds(result), result["rules"]), (1, ["added_skip"], "preset go (no VERIFY.yaml)"))

    def test_the_change_that_adds_settings_uses_its_own_only_where_no_preset_fits(self) -> None:
        self.without_settings()
        self.write("VERIFY.yaml", as_yaml(CONFIG))
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual(rc, 0)
        self.assertIn("has none yet", result["rules"])

    def test_the_change_that_adds_settings_cannot_loosen_the_preset(self) -> None:
        self.without_settings("go.mod")
        self.write("VERIFY.yaml", as_yaml({"preset": "python"}))
        self.write("a_test.go", TEST.replace("func TestB(t) {\n", "func TestB(t) {\n\tt.Skip()\n"))
        self.commit()
        rc, result, _ = self.classify("--commit", "HEAD")
        self.assertEqual((rc, self.kinds(result), result["rules"]), (1, ["added_skip"], "preset go (no VERIFY.yaml)"))

    def test_a_wrong_setting_is_named(self) -> None:
        for changes, text in (({"preset": "cobol"}, "there is no preset cobol"), ({"risk": "high"}, "unknown key risk"),
                              ({"tamper_skips": ["("]}, "is not a regular expression"), ({"timeout_sec": "soon"}, "timeout_sec must be a whole number")):
            with self.subTest(text):
                bad = self.root.parent / "bad.yaml"
                bad.write_text(as_yaml({**CONFIG, **changes}), encoding="utf-8")
                rc, _, out = self.classify("--config", str(bad))
                self.assertEqual(rc, 2)
                self.assertIn(text, out)


if __name__ == "__main__":
    unittest.main()
