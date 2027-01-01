"""VERIFY.yaml: what the parser takes, which preset is chosen, and how a project's settings and clauses join the shared ones."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sa.change import UsageError, any_regex, split_inline, split_tests  # noqa: E402
from sa.tamper_guard import check_tamper  # noqa: E402
from sa.verify_yaml import detect, parse, settings, split_clauses  # noqa: E402

PRESETS = ("go", "python", "rust", "ts-bun", "ts-frontend")


def preset(name: str) -> dict:
    return settings(f"preset: {name}\n", [], "VERIFY.yaml")[0]


class Parser(unittest.TestCase):
    def fails(self, text: str, line: int, words: str) -> None:
        with self.assertRaises(UsageError) as caught:
            parse(text, "VERIFY.yaml")
        self.assertRegex(str(caught.exception), rf"^VERIFY\.yaml:{line}: ")
        self.assertIn(words, str(caught.exception))

    def test_an_unknown_key_is_named_with_its_line(self) -> None:
        self.fails("# note\npreset: go\n\nrisk: high\n", 4, "unknown key risk")

    def test_a_key_may_be_there_once(self) -> None:
        self.fails("preset: go\nfast_loop:\n  - 'a'\nfast_loop:\n  - 'b'\n", 4, "fast_loop is there twice")
        self.fails("preset: go\npreset: rust\n", 2, "preset is there twice")

    def test_what_it_does_not_support_is_an_error(self) -> None:
        for text, line, words in (("fast_loop: ['a']\n", 1, "is a list"), ("fast_loop:\n  - {a: b}\n", 2, "in quotes"), ("fast_loop:\n  - 'a' b\n", 2, "closing quote"),
                                  ("preset: 'go\n", 1, "closing quote"), ("fast_loop:\n  - 'a'\n    - 'b'\n", 3, "not under the one before"),
                                  ("  preset: go\n", 1, "cannot read"), ("- 'a'\n", 1, "cannot read"), ("protected_tests:\n  - run: 'a'\n", 2, "in quotes")):
            with self.subTest(text):
                self.fails(text, line, words)

    def test_quotes_comments_and_line_endings(self) -> None:
        self.assertEqual(parse("preset: go # one of five\r\nfast_loop:\r\n  # first\r\n  - 'it''s # 1'\r\n  - \"a\\tb\"\r\nrobust: []\r\n", "x"),
                         {"preset": "go", "fast_loop": ["it's # 1", "a\tb"], "robust": []})

    def test_a_command_can_have_paths(self) -> None:
        text = "contract_e2e:\n  - 'always'\n  - run: 'a: b'  # why\n    paths:\n      # both\n      - 'x/**'\n      - 'y/*.go'\n  - run: second\n    paths:\n      - z\nrobust:\n  - 'r'\n"
        self.assertEqual(parse(text, "x"), {"contract_e2e": ["always", {"run": "a: b", "paths": ["x/**", "y/*.go"]}, {"run": "second", "paths": ["z"]}], "robust": ["r"]})

    def test_a_half_written_condition_is_an_error(self) -> None:
        head = "contract_e2e:\n"
        for text, line, words in (("  - run: 'a'\n", 2, "needs `paths:`"), ("  - run: 'a'\n    paths:\n  - 'b'\n", 2, "needs `paths:`"), ("  - run: 'a'\n    paths:\nrobust: []\n", 2, "needs `paths:`"),
                                  ("  - run: 'a'\n    path:\n      - 'b'\n", 3, "unknown key path"), ("  - paths:\n      - 'b'\n", 2, "start an item with paths with `- run:`"),
                                  ("  - run:\n    paths:\n      - 'b'\n", 2, "has no value"), ("  - run: 'a'\n    paths: ['b']\n", 3, "paths is a list"),
                                  ("  - run: 'a'\n    paths:\n      - 'b'\n    paths:\n      - 'c'\n", 5, "paths is there twice"), ("  - 'a'\n    paths:\n      - 'b'\n", 3, "cannot read")):
            with self.subTest(text):
                self.fails(head + text, line, words)

    def test_a_removed_line_can_have_paths(self) -> None:
        self.assertEqual(parse("removed_lines:\n  - '^def (x)'\n  - pattern: 'json'\n    paths:\n      - 'lib/**'\n", "x"),
                         {"removed_lines": ["^def (x)", {"pattern": "json", "paths": ["lib/**"]}]})
        self.fails("removed_lines:\n  - run: 'a'\n    paths:\n      - 'b'\n", 2, "start an item with paths with `- pattern:`")
        with self.assertRaises(UsageError):
            settings("preset: go\nremoved_lines:\n  - '('\n", [], "VERIFY.yaml")

    def test_the_example_of_the_reference_can_be_read(self) -> None:
        text = (ROOT / "references" / "verify-yaml.md").read_text(encoding="utf-8").split("```yaml\n")[1].split("```")[0]
        cfg, _ = settings(text, [], "VERIFY.yaml")
        self.assertEqual([bool(e["paths"]) for e in cfg["contract_e2e"]], [False, True])


class Presets(unittest.TestCase):
    def test_the_files_in_the_root_choose_the_preset(self) -> None:
        for names, want in ((["go.mod"], "go"), (["Cargo.toml"], "rust"), (["pyproject.toml"], "python"), (["package.json"], "ts-frontend"),
                            (["package.json", "bun.lock"], "ts-bun"), (["package.json", "bun.lockb"], "ts-bun"), (["go.mod", "bun.lock"], "go")):
            with self.subTest(names):
                self.assertEqual(detect([*names, "README.md"]), want)

    def test_two_languages_or_none_stop(self) -> None:
        for names, words in ((["pyproject.toml", "package.json"], "fits python, ts-frontend"), (["README.md"], "has none of")):
            with self.subTest(names):
                with self.assertRaises(UsageError) as caught:
                    settings(None, names, "VERIFY.yaml")
                self.assertIn(words, str(caught.exception))
                self.assertIn("add VERIFY.yaml with a `preset:` line", str(caught.exception))
                self.assertEqual(settings("preset: go\n", names, "VERIFY.yaml")[0]["preset"], "go")

    def test_every_preset_can_be_used_as_it_is(self) -> None:
        for name in PRESETS:
            with self.subTest(name):
                cfg = preset(name)
                self.assertTrue(cfg["static_checks"] and cfg["run_test"] and cfg["fix_commits"])
                self.assertTrue(all(cfg["tamper"][k] for k in ("test_files", "source_files", "functions", "assertions", "skips", "suppressions")))
                self.assertEqual((cfg["max_probe_rounds"], cfg["own_paths"]), (1, []))

    def test_high_risk_is_only_logins_secrets_and_migrations(self) -> None:
        for name in PRESETS:
            with self.subTest(name):
                self.assertEqual(preset(name)["high_risk_paths"], ["**/auth/**", "**/auth.*", "**/credentials/**", "**/secrets/**", "**/migrations/**"])

    def test_a_project_adds_protected_tests_and_replaces_commands(self) -> None:
        text = "preset: go\nprotected_tests: []\ntamper_skips: []\nhigh_risk_paths:\n  - 'a/**'\ncontract_e2e:\n  - run: 'x'\n    paths:\n      - 'b/**'\n"
        cfg, _ = settings(text, [], "VERIFY.yaml")
        self.assertEqual(([e["path"] for e in cfg["protected_tests"]], cfg["tamper"]["skips"]), (["**/testdata/**"], preset("go")["tamper"]["skips"]))
        self.assertEqual((cfg["high_risk_paths"], cfg["contract_e2e"]), (["a/**"], [{"run": "x", "paths": ["b/**"]}]))
        self.assertEqual(cfg["static_checks"], preset("go")["static_checks"])
        self.assertEqual(cfg["own_paths"], ["a/**", "b/**"])
        more, _ = settings("preset: go\nprotected_tests:\n  - 'mine/**'\n", [], "VERIFY.yaml")
        self.assertEqual([e["path"] for e in more["protected_tests"]], ["**/testdata/**", "mine/**"])


    def test_what_each_runner_prints_is_understood(self) -> None:
        """Recorded from real runs of one test: it passed, it failed, there is none of that name, and the code does not build."""
        for name, passed, failed, nothing, broken in (
            ("go", "ok  \ttoy\t0.401s", "--- FAIL: TestDouble (0.00s)\nFAIL\ttoy\t0.4s", "testing: warning: no tests to run\nPASS\nok  \ttoy\t0.3s [no tests to run]", "FAIL\ttoy [build failed]"),
            ("rust", "running 1 test\ntest result: ok. 1 passed; 0 failed", "test result: FAILED. 0 passed; 1 failed\nerror: test failed, to rerun pass `--bin rs`",
             "running 0 tests\n\ntest result: ok. 0 passed; 0 failed", "error[E0425]: cannot find value `x`\nerror: could not compile `rs` (bin \"rs\")"),
            ("ts-frontend", "      Tests  1 passed (1)", "      Tests  1 failed (1)", " Test Files  1 skipped (1)\n      Tests  1 skipped (1)", "⎯ Failed Suites 1 ⎯\nError: Transform failed with 1 error:"),
            ("ts-bun", " 1 pass\n 0 fail", " 0 pass\n 1 fail", None, "error: Cannot find module '../lib/gone-file' from 'a.test.ts'"),
            ("python", "1 passed in 0.02s", "1 failed in 0.05s", "1 deselected in 0.01s\nno tests ran in 0.01s", "E   ImportError: cannot import name 'x'"),
        ):
            with self.subTest(name):
                cfg = preset(name)
                ran = [bool(re.search(cfg["ran_something"], t, re.M) or not re.search(cfg["ran_nothing"], t, re.M)) for t in (passed, nothing) if t]
                self.assertEqual(ran, [True, False][:len(ran)])
                self.assertEqual([bool(re.search(cfg["did_not_build"], t, re.M)) for t in (failed, broken)], [False, True])


    def test_what_each_preset_calls_public(self) -> None:
        """(a line that offers something, the name it has), and lines that offer nothing to others."""
        for name, public, private in (
            ("go", {"func Open() {": "Open", "func (c *Conn) Close() error {": "Conn.Close", "func Map[T any](x T) {": "Map", '\tc.Flags().StringVarP(&x, "limit", "l", "", "how many")': "limit",
                    '\tc.PersistentFlags().Bool("quiet", false, "")': "quiet", '\tUse:   "find [term]",': "find"}, ("func open() {", "func (c *conn) Close() {", "\tx.Open()")),
            ("rust", {"pub fn open() {": "open", "    pub async fn close(&self) {": "close", '    #[arg(long = "limit")]': "limit", 'Arg::new("quiet")': "quiet"}, ("fn open() {", "pub(crate) fn open() {")),
            ("python", {"def find(a):": "find", "async def find(a):": "find", 'p.add_argument("--limit", type=int)': "--limit", 'p.add_argument("-l", "--limit")': "--limit",
                        '@click.option("--limit", help="x")': "--limit"}, ("def _find(a):", "    def find(self):")),
            ("ts-bun", {"export function find(a: string) {": "find", "export default async function find() {": "find", "export const find = (a: string) => a": "find",
                        "export const find = async () => {": "find", ".option('-l, --limit <n>', 'how many')": "--limit"}, ("function find() {", "export const LIMIT = 3", "export type A = string")),
        ):
            patterns = [re.compile(e["pattern"]) for e in preset(name)["removed_lines"]]
            found = {line: [".".join(g for g in m.groups() if g) for rx in patterns if (m := rx.search(line))] for line in (*public, *private)}
            self.assertEqual(found, {**{k: [v] for k, v in public.items()}, **{k: [] for k in private}}, name)
        self.assertEqual(preset("ts-bun")["removed_lines"], preset("ts-frontend")["removed_lines"])


class Clauses(unittest.TestCase):
    def test_only_what_stands_before_the_first_heading_is_locked(self) -> None:
        text = "- **Limits**：<填寫：x>\n\n```sh\n# not a heading\n```\n\n## Before the PR\n\n- [ ] a\n\n### More\n"
        locked, later = split_clauses(text, "extra.md")
        self.assertTrue(locked.startswith("- **Limits**") and locked.endswith("```"))
        self.assertTrue(later.startswith("## Before the PR") and later.endswith("### More"))
        self.assertEqual(split_clauses("", "extra.md"), ("", ""))

    def test_a_clause_cannot_bring_a_second_block_or_section(self) -> None:
        for text, line, words in (("a\n\n```risk\nlow\n```\n", 3, "the block risk"), ("## X\n```scope\n**\n```\n", 2, "the block scope"), ("a\n## Proof Contract\n", 2, "already in the shared template")):
            with self.subTest(text):
                with self.assertRaises(UsageError) as caught:
                    split_clauses(text, "extra.md")
                self.assertIn(f"extra.md:{line}: ", str(caught.exception))
                self.assertIn(words, str(caught.exception))


RUST = '''use std::fs;

/// Adds. `#[cfg(test)]` in a comment is no test.
pub fn add(a: u64, _b: [u8; 4]) -> u64 { assert!(a < 9); let _ = '{'; a }

#[cfg(test)]
use std::io;

impl<'a> Name<'a> { fn inner() { panic!("{") } }

#[cfg(test)]
#[allow(unused)]
mod tests {
    use super::*;
    const JSON: &str = r#"
{
}
"#;

    #[test]
    fn adds() {
        // }
        assert_eq!(add(1, [0; 4]), 1, "}");
        assert!(true);
    }

    #[test]
    fn other() {
        assert!(true);
    }
}

pub fn last() { assert!(true); }
'''


class Tamper(unittest.TestCase):
    EMPTY = {"classes": {}, "cases": []}

    def flags(self, name: str, path: str, old: str | None, new: str | None) -> list[tuple[str, str]]:
        status = "A" if old is None else "D" if new is None else "M"
        change = SimpleNamespace(status={path: status}, old={} if old is None else {path: old}, new={} if new is None else {path: new})
        return [(f["kind"], f["detail"]) for f in check_tamper(change, preset(name), self.EMPTY, self.EMPTY)["flags"]]

    def test_the_tests_inside_a_rust_source_file_are_told_from_its_code(self) -> None:
        product, tests = split_inline("src/lib.rs", RUST, preset("rust")["tamper"])
        self.assertEqual([w in product for w in ("pub fn add", "impl<'a>", "pub fn last", "use std::io", "fn adds", "JSON")], [True, True, True, False, False, False])
        self.assertEqual([w in tests for w in ("use std::io", "JSON", "fn adds", "fn other", "fn last", "fn inner")], [True, True, True, True, False, False])
        self.assertEqual(split_inline("tests/a.rs", RUST, preset("rust")["tamper"]), ("", RUST))
        self.assertEqual(split_inline("a.go", "#[cfg(test)]\nx;\n", preset("go")["tamper"]), ("#[cfg(test)]\nx;\n", ""))

    def test_a_weakened_test_inside_a_rust_source_file_is_flagged(self) -> None:
        other = RUST[RUST.index("    #[test]\n    fn other"):RUST.index("}\n\npub fn last")]
        cases = (("added_skip", "adds", RUST.replace("    #[test]\n    fn adds", "    #[test]\n    #[ignore]\n    fn adds")),
                 ("removed_assertion", "adds: 2 assertion(s), now 1", RUST.replace("        assert!(true);\n    }\n\n", "    }\n\n", 1)),
                 ("removed_test", "other is gone with 1 assertion(s)", RUST.replace(other, "")))
        for kind, detail, new in cases:
            with self.subTest(kind):
                self.assertEqual(self.flags("rust", "src/lib.rs", RUST, new), [(kind, detail)])
        self.assertEqual({k for k, _ in self.flags("rust", "src/lib.rs", RUST, None)}, {"removed_test"})

    def test_product_code_of_a_rust_file_is_no_test(self) -> None:
        for new in (RUST.replace(" assert!(a < 9);", ""), RUST.replace("pub fn last() { assert!(true); }\n", ""), RUST.replace(' panic!("{") ', " ")):
            self.assertEqual(self.flags("rust", "src/lib.rs", RUST, new), [])

    def test_a_rust_test_that_moves_to_its_own_file_is_not_flagged(self) -> None:
        cut = RUST.index("#[cfg(test)]\n#[allow")
        body = RUST[cut:RUST.index("pub fn last")]
        change = SimpleNamespace(status={"src/lib.rs": "M", "src/tests.rs": "A"}, old={"src/lib.rs": RUST},
                                 new={"src/lib.rs": RUST.replace(body, "#[cfg(test)]\nmod tests;\n\n"), "src/tests.rs": body})
        self.assertEqual(check_tamper(change, preset("rust"), self.EMPTY, self.EMPTY)["flags"], [])

    def test_a_skip_above_a_test_belongs_to_that_test(self) -> None:
        rx = any_regex(preset("python")["tamper"]["functions"])
        blocks = split_tests("def test_a():\n    assert 1\n\n@pytest.mark.skip\n@other\ndef test_b():\n    assert 2\n", rx)
        self.assertNotIn("skip", blocks["test_a"])
        self.assertIn("skip", blocks["test_b"])
        old = "def test_a():\n    assert 1\n"
        self.assertEqual(self.flags("python", "tests/test_x.py", old, old + "\n@pytest.mark.skip\ndef test_b():\n    assert 2\n"), [])
        self.assertEqual(self.flags("python", "tests/test_x.py", old, "@pytest.mark.skip\n" + old), [("added_skip", "test_a")])

    def test_a_mock_or_a_dropped_error_in_an_existing_file_is_flagged(self) -> None:
        test = "it('loads', () => {\n  expect(load()).toBe(1)\n})\n"
        for name, path, old, line in (("ts-frontend", "src/a.test.ts", test, "vi.mock('./db')\n"), ("ts-frontend", "src/a.test.ts", test, "jest.mock('./db', () => ({}))\n"),
                                      ("ts-bun", "src/a.test.ts", test, "mock.module('./db', () => ({}))\n"), ("go", "a.go", "package a\n", "\t_ = err\n")):
            with self.subTest(line):
                self.assertEqual([k for k, _ in self.flags(name, path, old, old + line)], ["added_suppression"])
                self.assertEqual(self.flags(name, path, None, old + line), [])
        self.assertEqual(self.flags("go", "a.go", "package a\n", "package a\n\t_ = os.Remove(path)\n\t_ = errors.New\n"), [])


if __name__ == "__main__":
    unittest.main()
