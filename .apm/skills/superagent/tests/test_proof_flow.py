"""The project's verification flow inside a stage: contract before work, proof per commit, and the last cross-model check."""

from __future__ import annotations

import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "scripts"), str(Path(__file__).resolve().parent)]

import flow  # noqa: E402
from sa import metrics  # noqa: E402
from sa.engine_version import local_version  # noqa: E402
from sa.proof import same_model  # noqa: E402
from sa.store import iso_str, utc_now  # noqa: E402
from test_superagent import Base  # noqa: E402

OK = {"ok": True, "returncode": 0, "stdout": "started\n", "stderr": "", "elapsed_sec": 0.0}


class FlowBase(Base):
    auto_proof = False

    def setUp(self) -> None:
        super().setUp()
        # Launching a member is the only thing commands.py runs here; git in the other modules stays real.
        launch = mock.patch("sa.commands.run_cmd", return_value=OK)
        launch.start()
        self.addCleanup(launch.stop)
        self.sdir = self.repo.stage_dir("s1")
        self.brief = self.sdir / "brief.md"
        self.report = self.sdir / "report-impl.md"
        self.edit_brief("```scope\n```", "```scope\n**\n```")

    def edit_brief(self, old: str, new: str) -> None:
        text = self.brief.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.brief.write_text(text.replace(old, new), encoding="utf-8")

    def cli(self, *argv: str) -> tuple[int, dict]:
        out = Path(self.tmp.name) / "out.json"
        out.unlink(missing_ok=True)
        code = self.run_cli(*argv, "--output", str(out))
        return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    def stage(self) -> dict[str, Any]:
        return self.repo.load_state()["stages"]["s1"]

    def approve_roles(self) -> None:
        self.assertEqual(self.cli("stage-new", "--stage", "s1", "--goal", "g", "--base", "main", "--with-default-roles", "--confirm")[0], 0)

    def start_writer(self) -> None:
        self.approve_roles()
        self.assertEqual(self.cli("dispatch", "--stage", "s1", "--role", "impl")[0], 0)
        self.report.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        flow.git(self.proj, "checkout", "-q", "-b", "feat/s1")

    def commit(self, files: dict[str, str], message: str = "change") -> str:
        for name, text in files.items():
            (self.proj / name).parent.mkdir(parents=True, exist_ok=True)
            (self.proj / name).write_text(text, encoding="utf-8")
        flow.git(self.proj, "add", "-A")
        flow.git(self.proj, "commit", "-q", "-m", message)
        return flow.git(self.proj, "rev-parse", "HEAD")

    def gate(self, commit: str, *extra: str) -> tuple[int, dict[str, dict]]:
        code, res = self.cli("verify-gate", "--stage", "s1", "--report", str(self.report), "--marker", "IMPL DONE", "--commit", commit, *extra)
        return code, {c["name"]: c for c in res["checks"]}

    def check_done(self, wid: str, verdict: str) -> None:
        """The cross-model checker reports and ends."""
        worker = self.repo.load_members()["workers"][wid]
        Path(worker["report_path"]).write_text(f"## 擋合併的問題\n\n1. x\n\nVERDICT: {verdict}\n", encoding="utf-8")
        self.assertEqual(self.run_cli("close-worker", "--worker", wid, "--skip-backend"), 0)


class Contract(FlowBase):
    def test_a_project_without_the_flow_cannot_open_a_stage(self) -> None:
        flow.git(self.proj, "rm", "-q", "VERIFY.yaml")
        flow.git(self.proj, "commit", "-q", "-m", "drop")
        code, res = self.cli("stage-new", "--stage", "s2", "--goal", "g")
        self.assertEqual((code, res["error_code"]), (1, "PROJECT_FLOW_MISSING"))
        self.assertFalse(self.repo.stage_dir("s2").exists())
        self.assertNotIn("s2", self.repo.load_state()["stages"])

    def test_the_brief_is_filled_from_the_default_branch_only(self) -> None:
        flow.git(self.proj, "checkout", "-q", "-b", "feat/x")
        self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "ci_jobs": ["unit"], "protected_tests": []})})
        self.assertEqual(self.cli("stage-new", "--stage", "s2", "--goal", "g")[0], 0)
        self.assertIn("```protected-tests\n**/snapshots/**\ncontract/**\n```", (self.repo.stage_dir("s2") / "brief.md").read_text(encoding="utf-8"))
        flow.git(self.proj, "checkout", "-q", "main")
        flow.git(self.proj, "merge", "-q", "--ff-only", "feat/x")
        self.assertEqual(self.cli("stage-new", "--stage", "s3", "--goal", "g")[0], 0)
        text = (self.repo.stage_dir("s3") / "brief.md").read_text(encoding="utf-8")
        self.assertIn("```ci\nunit\n```", text)
        self.assertIn("```protected-tests\n**/snapshots/**\n```", text)

    EXTRA = "- **Limits**：<填寫：不處理什麼>\n\n## 開 PR 前\n\n- [ ] release notes\n"

    def test_the_contract_names_the_commands_of_the_project(self) -> None:
        self.assertNotIn("conditional-commands", self.brief.read_text(encoding="utf-8"))
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "contract_e2e": ["echo all", {"run": "echo login", "paths": ["auth/**", "contract/**"]}]})})
        self.assertEqual(self.cli("stage-new", "--stage", "s2", "--goal", "g")[0], 0)
        text = (self.repo.stage_dir("s2") / "brief.md").read_text(encoding="utf-8")
        self.assertIn("```proof-commands\necho all\n```", text)
        self.assertIn("```conditional-commands\nauth/**, contract/** => echo login\n```", text)
        self.assertIn("```risk\nlow\n```", text)

    def test_the_clauses_of_the_project_join_the_contract_and_cannot_be_dropped(self) -> None:
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "contract_extra": "verification/extra.md"}), "verification/extra.md": self.EXTRA})
        flow.git(self.proj, "checkout", "-q", "-b", "lax")
        self.commit({"verification/extra.md": "nothing\n"})
        self.assertEqual(self.cli("stage-new", "--stage", "s1", "--goal", "g", "--force", "--with-default-roles", "--confirm")[0], 0)
        text = self.brief.read_text(encoding="utf-8")
        contract = text[text.index("## Proof Contract"):text.index("## 開 PR 前")]
        for part in ("- **輸入和輸出**：", "- **錯誤**：", "- **Limits**：", "```proof-commands", "```protected-tests"):
            self.assertIn(part, contract)
        self.assertLess(text.index("- [ ] release notes"), text.index("## CI 負責的檢查"))
        flow.fill_contract(self.brief)
        filled = self.brief.read_text(encoding="utf-8")
        for broken, words in ((filled.replace("- **Limits**：", ""), "a clause of this project is gone: - **Limits**："),
                              (filled.replace("- **Limits**：", "- **Limits**：<填寫：不處理什麼>"), "still to fill in")):
            self.brief.write_text(broken, encoding="utf-8")
            code, res = self.cli("dispatch", "--stage", "s1", "--role", "impl")
            self.assertEqual((code, res["error_code"]), (1, "CONTRACT_INCOMPLETE"))
            self.assertIn(words, json.dumps(res, ensure_ascii=False))
        self.brief.write_text(filled, encoding="utf-8")
        self.assertEqual(self.cli("dispatch", "--stage", "s1", "--role", "impl")[0], 0)
        # What comes after the first heading is filled before the pull request, so it is not locked.
        self.edit_brief("- [ ] release notes", "- [x] release notes")
        self.report.write_text("ok\nIMPL DONE\n", encoding="utf-8")
        sha = self.commit({"src/a.py": "x = 1\n"}, "change\n\nTest-Change-Reason: none -- x")
        self.assertNotIn("contract:", " ".join(self.gate(sha)[1]["project_verification"]["hint"]))

    def test_a_named_file_that_is_not_there_stops(self) -> None:
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "probe_extra": "verification/gone.md"})})
        code, res = self.cli("stage-new", "--stage", "s2", "--goal", "g")
        self.assertEqual((code, res["error_code"]), (1, "PROJECT_FLOW_MISSING"))

    def test_work_cannot_start_until_the_contract_is_filled(self) -> None:
        self.approve_roles()
        filled = self.brief.read_text(encoding="utf-8")
        for part in ("```risk\nlow\n```", "contract/**\n", "true\n"):
            self.assertIn(part, filled)
            self.brief.write_text(filled.replace(part, ""), encoding="utf-8")
            code, res = self.cli("dispatch", "--stage", "s1", "--role", "impl")
            self.assertEqual((part, code, res["error_code"]), (part, 1, "CONTRACT_INCOMPLETE"))
        self.assertEqual(self.repo.load_members()["workers"], {})
        self.assertNotIn("contract_sha256", self.stage())
        # The member that writes the brief is the one exception.
        self.run_cli("set-role", "--stage", "s1", "--role", "brief", "--kind", "write", "--confirm")
        self.assertEqual(self.cli("dispatch", "--stage", "s1", "--role", "brief")[0], 0)
        self.assertNotIn("contract_sha256", self.stage())

    def test_the_contract_is_fixed_once_work_starts(self) -> None:
        self.start_writer()
        sha = self.commit({"a.py": "x = 1\n"})
        flow.give_proof(self.repo, "s1", sha)
        self.assertEqual(self.gate(sha)[0], 0)
        first = self.stage()["contract_sha256"]
        self.edit_brief("```proof-commands\ntrue", "```proof-commands\ntrue # easier")
        code, checks = self.gate(sha)
        self.assertEqual(code, 1)
        self.assertIn("changed after work started", " ".join(checks["project_verification"]["hint"]))
        again = ("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-2")
        self.assertEqual(self.cli(*again)[1]["error_code"], "CONTRACT_INCOMPLETE")
        self.assertEqual(self.cli("stage-new", "--stage", "s1", "--goal", "g", "--force")[1]["error_code"], "CONTRACT_LOCKED")
        self.assertEqual(self.cli(*again, "--contract-ack", "負責人同意")[0], 0)
        rec = self.stage()
        self.assertNotEqual(rec["contract_sha256"], first)
        self.assertEqual(rec["contract_history"][-1]["owner_ack"], "負責人同意")
        # A proof of the old contract is not a proof of the new one.
        self.assertIn("no proof of", " ".join(self.gate(sha)[1]["project_verification"]["hint"]))

    def test_a_decision_made_during_the_work_goes_into_the_contract(self) -> None:
        amend = ("amend-contract", "--stage", "s1", "--owner-ack", "負責人同意多寫一個檔案")
        self.assertEqual(self.cli(*amend)[1]["error_code"], "CONTRACT_NOT_LOCKED")
        self.start_writer()
        first = self.stage()["contract_sha256"]
        sha = self.commit({"a.py": "x = 1\n"})
        flow.give_proof(self.repo, "s1", sha)
        self.assertEqual(self.gate(sha)[0], 0)
        self.assertEqual(self.cli(*amend)[1]["error_code"], "CONTRACT_UNCHANGED")
        self.edit_brief("例如 2 得到 4。", "例如 2 得到 4。另外寫出 b.txt。")
        code, res = self.cli(*amend)
        self.assertEqual(code, 0, res)
        rec = self.stage()
        self.assertNotEqual(rec["contract_sha256"], first)
        self.assertEqual(rec["contract_history"][-1]["owner_ack"], "負責人同意多寫一個檔案")
        self.assertNotIn("last_gate", rec)
        # The member keeps its work and is told; what was proved before is proved again.
        post = self.repo.read_board()[-1]
        self.assertEqual((post["to"], post["kind"], post["owner_ack"]), (["impl-s1"], "ruling", "負責人同意多寫一個檔案"))
        self.assertEqual(self.repo.load_members()["workers"]["impl-s1"]["status"], "active")
        self.assertIn("no proof of", " ".join(self.gate(sha)[1]["project_verification"]["hint"]))
        flow.give_proof(self.repo, "s1", sha)
        self.assertEqual(self.gate(sha)[0], 0)
        self.edit_brief("```proof-commands\ntrue", "```proof-commands\n")
        self.assertEqual(self.cli(*amend)[1]["error_code"], "CONTRACT_INCOMPLETE")


class Proof(FlowBase):
    def prove_now(self) -> tuple[int, dict]:
        return self.cli("verify-proof", "--stage", "s1", "--worktree", str(self.proj))

    def test_verify_proof_runs_the_projects_checks_and_the_gate_takes_it_for_that_commit_only(self) -> None:
        self.assertEqual(self.prove_now()[1]["error_code"], "CONTRACT_NOT_LOCKED")
        self.start_writer()
        sha = self.commit({"a.py": "x = 1\n"})
        code, res = self.prove_now()
        self.assertEqual((code, res["proof"]["pass"], res["proof"]["dirty"]), (0, True, False))
        code, checks = self.gate(sha)
        self.assertEqual(code, 0, checks)
        self.assertEqual(checks["cross_model_check"]["notes"], ["READY_TO_SHIP: low risk and no weakened test"])
        self.assertEqual((self.stage()["last_gate"]["risk_tier"], self.stage()["last_gate"]["tamper_flags"]), ("low", 0))
        later = self.commit({"a.py": "x = 2\n"})
        self.assertIn(f"no proof of {later}", self.gate(later)[1]["project_verification"]["hint"][0])

    def test_a_failing_check_or_uncommitted_work_is_no_proof(self) -> None:
        self.edit_brief("```proof-commands\ntrue", "```proof-commands\ntest -f b.py")
        self.start_writer()
        sha = self.commit({"a.py": "x = 1\n"})
        self.assertEqual(self.prove_now()[0], 1)
        self.assertIn("did not pass", " ".join(self.gate(sha)[1]["project_verification"]["hint"]))
        (self.proj / "b.py").write_text("y = 1\n", encoding="utf-8")
        code, res = self.prove_now()
        self.assertEqual((code, res["proof"]["dirty"]), (0, True))
        self.assertEqual(self.gate(sha)[0], 1)

    def test_the_gate_judges_the_commit_itself(self) -> None:
        self.commit({"tests/t.py": "def test_a():\n    assert 1\n    assert 2\n"})
        self.start_writer()
        sha = self.commit({"tests/t.py": "def test_a():\n    assert 1\n"})
        flow.give_proof(self.repo, "s1", sha)  # claims low risk and no weakened test
        code, checks = self.gate(sha)
        self.assertEqual((code, checks["project_verification"]["tamper_flags"]), (1, 1))
        self.assertIn("Test-Change-Reason", " ".join(checks["project_verification"]["hint"]))
        flow.git(self.proj, "commit", "-q", "--amend", "-m", "x\n\nTest-Change-Reason: tests/t.py -- 第二個條件不再成立")
        sha = flow.git(self.proj, "rev-parse", "HEAD")
        flow.give_proof(self.repo, "s1", sha)
        code, checks = self.gate(sha)
        self.assertTrue(checks["project_verification"]["pass"])
        # A reason lets the change through the commands, and then a second model looks at it.
        self.assertEqual((code, checks["cross_model_check"]["pass"], checks["cross_model_check"]["needed"]), (1, False, True))

    def risk_of_a_changed_expectation(self, announced: str) -> tuple[int, str]:
        self.commit({"tests/t.py": "def test_a():\n    assert double(1) == 1\n"})
        self.edit_brief("```expected-test-changes\n```", f"```expected-test-changes\n{announced}```")
        self.start_writer()
        sha = self.commit({"tests/t.py": "def test_a():\n    assert double(1) == 2\n"}, "x\n\nTest-Change-Reason: tests/t.py -- 現在回傳兩倍")
        flow.give_proof(self.repo, "s1", sha)
        code, checks = self.gate(sha)
        self.assertEqual(checks["project_verification"]["tamper_flags"], 1)
        return code, checks["project_verification"]["risk_tier"]

    def test_the_gate_sees_that_the_contract_announced_a_changed_expectation(self) -> None:
        self.assertEqual(self.risk_of_a_changed_expectation("tests/t.py: test_a -- 現在回傳兩倍\n"), (0, "low"))

    def test_a_changed_expectation_nobody_announced_is_high_and_stays_so(self) -> None:
        self.assertEqual(self.risk_of_a_changed_expectation(""), (1, "high"))
        # Announcing it now would only describe what the work already did.
        self.edit_brief("```expected-test-changes\n```", "```expected-test-changes\ntests/t.py: test_a -- 現在回傳兩倍\n```")
        for command in (("amend-contract", "--stage", "s1", "--owner-ack", "同意"),
                        ("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-2", "--contract-ack", "同意")):
            code, res = self.cli(*command)
            self.assertEqual((code, res["error_code"]), (1, "CONTRACT_INCOMPLETE"))
            self.assertIn("tests/t.py: test_a was not announced before work started", " ".join(res["problems"]))
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap"), 0)
        self.assertEqual(self.cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-2")[1]["error_code"], "CONTRACT_INCOMPLETE")

    def test_the_gate_says_when_ci_used_another_engine(self) -> None:
        self.start_writer()
        step = "      - uses: actions/checkout@v4\n        with:\n          ref: " + "a" * 40 + "\n          path: .verify-engine\n"
        sha = self.commit({"a.py": "x = 1\n", ".github/workflows/ci.yml": step})
        _, res = self.prove_now()
        self.assertEqual(res["proof"]["engine"]["digest"], local_version()["digest"])
        code, checks = self.gate(sha)
        self.assertEqual(code, 0)
        self.assertIn("warning: CI uses the engine of commit aaaaaaaaaaaa, which is not on this machine", " ".join(checks["project_verification"]["notes"]))

    def test_the_gate_stops_settings_that_match_nothing(self) -> None:
        self.start_writer()
        sha = self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "high_risk_paths": ["pkg/old/**"]})})
        check = self.gate(sha)[1]["project_verification"]
        self.assertFalse(check["pass"])
        self.assertIn("names pkg/old/**, and no file matches it", " ".join(check["hint"]))


class CrossModelCheck(FlowBase):
    def risky(self, text: str = "x = 1\n", **more: str) -> str:
        sha = self.commit({"auth/login.py": text, **{k.replace("__", "/") + ".py": v for k, v in more.items()}})
        flow.give_proof(self.repo, "s1", sha)
        return sha

    def probe(self, *extra: str) -> tuple[int, dict]:
        return self.cli("dispatch", "--stage", "s1", "--role", "review", *extra)

    def test_it_is_the_last_step_and_survives_its_own_dispatch(self) -> None:
        self.start_writer()
        self.assertNotIn("review", self.stage()["roles"])
        sha = self.commit({"auth/login.py": "x = 1\n"})
        self.assertEqual(self.gate(sha)[0], 1)  # no proof yet
        self.assertEqual(self.probe()[1]["error_code"], "PROBE_TOO_EARLY")
        flow.give_proof(self.repo, "s1", sha)
        code, checks = self.gate(sha)
        self.assertEqual((code, [n for n, c in checks.items() if not c["pass"]]), (1, ["cross_model_check"]))
        code, res = self.probe()
        self.assertEqual(code, 0, res)
        text = Path(res["worker"]["brief_path"]).read_text(encoding="utf-8")
        for part in (f"diff main...{sha}", "Proof Contract", "proof-0001.json", "VERDICT: FAIL", "第 1 次，總共最多 2 次"):
            self.assertIn(part, text)
        self.assertNotIn("last_gate", self.stage())
        self.assertEqual(self.probe("--name", "other")[1]["error_code"], "PROBE_RUNNING")
        self.assertIn("is still checking", self.gate(sha)[1]["cross_model_check"]["hint"][0])
        self.check_done("review-s1", "PASS")
        self.assertEqual(self.gate(sha)[0], 0)
        self.assertEqual(self.stage()["last_gate"]["risk_tier"], "high")

    def test_a_blocking_problem_needs_a_test_then_one_more_check_and_no_third(self) -> None:
        self.start_writer()
        first = self.risky()
        self.gate(first)
        self.assertEqual(self.probe()[0], 0)
        self.check_done("review-s1", "FAIL")
        code, checks = self.gate(first)
        self.assertEqual((code, checks["cross_model_check"]["verdict"]), (1, "FAIL"))
        self.gate(self.risky("x = 2\n"))
        self.assertEqual(self.probe("--name", "p2")[1]["error_code"], "PROBE_NEEDS_TEST")
        self.gate(self.risky("x = 3\n", tests__login="def test_login():\n    assert 1\n"))
        self.assertEqual(self.probe("--name", "p2")[1]["error_code"], "PROBE_NEEDS_CASE")
        case = {"id": "7-1", "pull_request": 7, "class": "open-door", "found": "review", "status": "fixed", "problem": "anyone can log in",
                "tests": [{"path": "tests/login.py", "name": "test_login"}]}
        fixed = self.commit({"verification/replay.json": json.dumps({"classes": {"open-door": {"mistake": "no check"}}, "cases": [case]})})
        flow.give_proof(self.repo, "s1", fixed, risk={"tier": "high", "reasons": []}, probe={"required": True, "reasons": []})
        self.gate(fixed)
        code, res = self.probe("--name", "p2")
        self.assertEqual(code, 0, res)
        text = Path(res["worker"]["brief_path"]).read_text(encoding="utf-8")
        self.assertIn(f"diff {first}..{fixed}", text)
        self.assertIn("這是再次檢查", text)
        self.check_done("p2", "FAIL")
        self.assertIn("ask the Owner", self.gate(fixed)[1]["cross_model_check"]["hint"][0])
        # Redoing the stage opens the contract again but gives no further check.
        self.assertEqual(self.run_cli("reset-stage", "--stage", "s1", "--reason", "gap"), 0)
        rec = self.stage()
        self.assertEqual((len(rec["probes"]), "contract_sha256" in rec), (2, False))
        self.assertEqual(self.cli("dispatch", "--stage", "s1", "--role", "impl", "--name", "impl-2")[0], 0)
        redone = self.risky("x = 4\n")
        self.assertIn("all 2 cross-model check(s) are used", self.gate(redone)[1]["cross_model_check"]["hint"][0])
        self.assertEqual(self.probe("--name", "p3")[1]["error_code"], "PROBE_LIMIT")
        code, _ = self.gate(redone, "--probe-ack", "負責人接受")
        self.assertEqual((code, self.stage()["last_gate"]["probe_owner_ack"]), (0, "負責人接受"))

    def test_the_project_adds_to_what_the_checker_reads(self) -> None:
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"VERIFY.yaml": flow.yaml({**flow.CONFIG, "probe_extra": "verification/probe.md"}), "verification/probe.md": "- Oracle 不同不算問題\n"})
        flow.git(self.proj, "checkout", "-q", "-B", "work")
        self.start_writer()
        self.gate(self.risky(verification__probe="nothing"))
        code, res = self.probe()
        self.assertEqual(code, 0, res)
        text = Path(res["worker"]["brief_path"]).read_text(encoding="utf-8")
        at = [text.index(w) for w in ("## 什麼要擋", "## 這個專案另外要看的\n\n- Oracle 不同不算問題\n", "## 報告", "VERDICT: PASS")]
        self.assertEqual(at, sorted(at))
        self.assertIn("錯誤被吞掉", text)

    def test_the_checker_gets_what_it_needs_and_not_the_whole_documents(self) -> None:
        flow.git(self.proj, "checkout", "-q", "main")
        filler = "Nothing about this change is said here. " * 4000
        rule = "- Logging in: " + filler + "A wrong password ends the command with exit 1. " + filler
        doc = f"# Product\n\n- Interrupts: one line about Ctrl+C.\n{rule}\n- Packing: {filler}\n"
        self.commit({"PRODUCT.md": doc, "auth/login.py": "x = 0\n", "copy/a.txt": "1\n", "copy/b.txt": "1\n"})
        flow.git(self.proj, "checkout", "-q", "-B", "work")
        self.edit_brief("例如 2 得到 4。", "例如 2 得到 4。依據 `PRODUCT.md`「Interrupts」，和「A wrong password ends the command」。")
        self.start_writer()
        sha = self.commit({"auth/login.py": "x = 1\n", "PRODUCT.md": doc.replace("with exit 1", "with exit 2"), "copy/a.txt": "2\n", "copy/b.txt": "2\n",
                           "big.txt": "a line of data\n" * 30000})
        flow.give_proof(self.repo, "s1", sha, recurring=[{"class": "open-door", "evidence": "auth/login.py: x = 1", "answer": "test_login", "test": None}],
                        contract_e2e={"pass": True, "seconds": 3, "steps": [{"name": "run the login tests", "seconds": 3, "pass": True}]})
        self.gate(sha)
        self.run_cli("set-role", "--stage", "s1", "--role", "review", "--kind", "review", "--cli", "claude", "--model", "haiku", "--confirm")
        code, res = self.probe()
        self.assertEqual(code, 0, res)
        worker = res["worker"]
        text = Path(worker["brief_path"]).read_text(encoding="utf-8")
        for part in ("例如 2 得到 4", "Interrupts: one line about Ctrl+C.", "run the login tests", "open-door", "test_login"):
            self.assertIn(part, text)
        diff = Path(worker["brief_path"]).with_suffix(".diff").read_text(encoding="utf-8")
        for part in ("+x = 1", "exit [-1.-]{+2.+}", "copy/b.txt", "big.txt"):
            self.assertIn(part, diff)
        self.assertEqual(diff.count("+2\n"), 1)  # the second copy of one change is only named
        self.assertIn(f"git -C {self.proj.as_posix()} diff main...{sha} -- big.txt", diff)
        self.assertLess(len(text) + len(diff), 30000)
        settings = json.loads(Path(worker["prompt_path"]).with_name("review-s1.settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["claudeMdExcludes"], [f"{Path(worker['workdir']).as_posix()}/**"])
        self.assertIn("Stop", settings["hooks"])

    def test_one_check_unless_the_project_asks_for_more(self) -> None:
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"VERIFY.yaml": flow.yaml({k: v for k, v in flow.CONFIG.items() if k != "max_probe_rounds"})})
        flow.git(self.proj, "checkout", "-q", "-B", "work")
        self.start_writer()
        self.gate(self.risky())
        self.assertEqual(self.probe()[0], 0)
        self.check_done("review-s1", "FAIL")
        _, checks = self.gate(self.risky("x = 2\n", tests__login="def test_login():\n    assert 1\n"))
        self.assertEqual((checks["cross_model_check"]["count"], checks["cross_model_check"]["limit"]), (1, 1))
        self.assertEqual(self.probe("--name", "p2")[1]["error_code"], "PROBE_LIMIT")

    def test_a_report_whose_tests_pass_does_not_block(self) -> None:
        self.start_writer()
        sha = self.risky()
        self.gate(sha)
        self.probe()
        self.check_done("review-s1", "FAIL")
        log = self.sdir / "probe.log"
        for text, want in (("FAIL\nexit=1\n", 1), ("exit=0\n", 1), ("ok 1 test\nexit=0\n", 0)):
            log.write_text(text, encoding="utf-8")
            self.assertEqual((text, self.gate(sha, "--probe-unreproduced", str(log))[0]), (text, want))

    def test_a_pass_covers_the_change_it_saw(self) -> None:
        self.start_writer()
        sha = self.risky()
        self.gate(sha)
        self.probe()
        self.check_done("review-s1", "PASS")
        flow.git(self.proj, "checkout", "-q", "main")
        self.commit({"docs.md": "x\n"})
        flow.git(self.proj, "checkout", "-q", "feat/s1")
        flow.git(self.proj, "merge", "-q", "--no-edit", "main")
        merged = flow.git(self.proj, "rev-parse", "HEAD")
        flow.give_proof(self.repo, "s1", merged)
        code, checks = self.gate(merged)
        self.assertTrue(checks["cross_model_check"]["pass"], checks)
        changed = self.risky("x = 9\n")
        self.assertIn("different from the one that passed", self.gate(changed)[1]["cross_model_check"]["hint"][0])
        self.assertIn(self.probe("--name", "p2")[1]["error_code"], ("PROBE_LIMIT", "PROBE_TOO_EARLY"))

    def test_a_checker_that_died_used_nothing_up(self) -> None:
        self.start_writer()
        sha = self.risky()
        self.gate(sha)
        self.probe()
        self.run_cli("close-worker", "--worker", "review-s1", "--skip-backend")
        self.assertIn("needed", self.gate(sha)[1]["cross_model_check"]["hint"][0])
        self.assertEqual(self.probe("--name", "p2")[0], 0)

    def test_the_checker_runs_another_model_than_the_writer(self) -> None:
        self.start_writer()
        self.gate(self.risky())
        self.run_cli("set-role", "--stage", "s1", "--role", "review", "--kind", "review", "--cli", "claude", "--model", "claude-opus-5-6", "--confirm")
        self.assertEqual(self.probe()[1]["error_code"], "PROBE_SAME_MODEL")
        for a, b, same in (("opus", "claude-opus-5-6", True), ("opus", "gpt-6.1-terra", False), ("gpt-6.1-terra", "gpt-6.3-astra", False)):
            self.assertEqual((a, b, same_model({"model": a}, {"model": b})), (a, b, same))

    def test_other_read_only_work_is_not_the_check(self) -> None:
        self.start_writer()
        brief = self.sdir / "brief-explore.md"
        brief.write_text("# look around\n", encoding="utf-8")
        self.assertEqual(self.probe("--brief", str(brief))[0], 0)
        self.assertNotIn("probes", self.stage())


class Metrics(FlowBase):
    PR: dict[str, Any] | None = {"number": 7, "merged_at": "2099-01-02T00:00:00Z", "merge_commit_sha": "f" * 40}

    def setUp(self) -> None:
        super().setUp()
        self.file = Path(self.tmp.name) / "notes" / "metrics.jsonl"
        (self.home / ".superagent" / "machine.json").write_text(json.dumps({"metrics_file": str(self.file)}), encoding="utf-8")
        gh = mock.patch("sa.metrics._gh", side_effect=self.gh)
        gh.start()
        self.addCleanup(gh.stop)
        self.down = False
        self.start_writer()
        self.run_cli("post", "--as", "impl-s1", "--to", "router", "--kind", "done", "--file", str(self.report), "--no-push", "--skip-check")
        sha = self.commit({"a.py": "x = 1\n"})
        flow.give_proof(self.repo, "s1", sha)
        self.assertEqual(self.gate(sha)[0], 0)
        self.run_cli("close-worker", "--worker", "impl-s1", "--skip-backend")

    def gh(self, path: str, jq: str) -> list[Any]:
        if self.down:
            raise RuntimeError("no network")
        if path.endswith("/pulls"):
            return [self.PR] if self.PR else []
        if "check-runs" in path:
            return [{"started_at": "2026-01-01T00:00:00Z", "completed_at": "2026-01-01T00:10:00Z"}]
        return []

    def rows(self) -> list[dict]:
        return [json.loads(ln) for ln in self.file.read_text(encoding="utf-8").splitlines()] if self.file.exists() else []

    def test_one_line_per_merged_pr_in_the_baseline_fields(self) -> None:
        self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        row, = self.rows()
        self.assertEqual(list(row), ["pr_id", "mode", "risk_tier", "timing", "cross_model", "quality_and_human", "extra"])
        self.assertEqual((row["pr_id"], row["mode"], row["risk_tier"]), ("own/demo#7", "proof_driven", "low"))
        self.assertEqual((row["timing"]["t_loop_sec"], row["timing"]["t_ci_sec"]), (30, 600.0))
        self.assertGreater(row["timing"]["t_merge_min"], 0)
        self.assertEqual((row["cross_model"]["rounds"], row["quality_and_human"]["reverted_within_7d"]), (0, None))

    def test_a_check_that_was_given_its_own_brief_is_counted(self) -> None:
        """The gate called the change low, and the Coordinator had it checked all the same."""
        brief = self.sdir / "brief-check.md"
        brief.write_text("# 用另一個模型檢查\n", encoding="utf-8")
        look = self.sdir / "brief-look.md"
        look.write_text("# 找出相關檔案\n", encoding="utf-8")
        for name, text in (("check", brief), ("look", look)):
            code, res = self.cli("dispatch", "--stage", "s1", "--role", "review", "--name", name, "--brief", str(text))
            self.assertEqual(code, 0, res)
            marker = "VERDICT: FAIL" if name == "check" else "LOOK DONE"
            Path(res["worker"]["report_path"]).write_text(f"## 擋合併的問題\n\n### 一\n\n### 二\n\n{marker}\n", encoding="utf-8")
            self.run_cli("close-worker", "--worker", name, "--skip-backend")
        self.assertEqual(self.gate(flow.git(self.proj, "rev-parse", "HEAD"))[0], 0)
        self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        row, = self.rows()
        self.assertEqual((row["risk_tier"], row["cross_model"]["rounds"], row["cross_model"]["p0_found"]), ("high", 1, 2))

    def test_a_failure_does_not_keep_the_stage_open_and_a_rerun_writes_it(self) -> None:
        self.down = True
        code, res = self.cli("stage-close", "--stage", "s1")
        self.assertEqual(code, 0)
        self.assertIn("not written (no network)", " ".join(res["notes"]))
        self.assertTrue(self.repo.archive_dir("s1").is_dir())
        self.down = False
        self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        self.assertEqual(len(self.rows()), 1)

    def test_nothing_is_written_without_a_merged_pr(self) -> None:
        with mock.patch.object(Metrics, "PR", None):
            self.assertEqual(self.cli("stage-close", "--stage", "s1")[0], 0)
        self.assertEqual(self.rows(), [])

    def test_older_rows_learn_whether_they_were_reverted(self) -> None:
        kept, undone = "a" * 40, "b" * 40
        now = utc_now()
        self.commit({"z.md": "z\n"}, f'Revert "x"\n\nThis reverts commit {undone}.')
        flow.git(self.proj, "branch", "-f", "main", "HEAD")

        def row(n: int, merge: str, days: float, slug: str = "own/demo") -> dict:
            return {"pr_id": f"{slug}#{n}", "mode": "proof_driven", "quality_and_human": {"reverted_within_7d": None},
                    "extra": {"merge_commit": merge, "merged": iso_str(now - timedelta(days=days))}}

        # Reverted just now: inside seven days for the one merged at 6.9 days, outside for the one at 8.
        rows = [row(1, kept, 8), row(2, undone, 8), row(3, undone, 6.9), row(4, undone, 8, "own/other")]
        self.assertEqual(metrics.backfill(rows, self.proj, "own/demo", now + timedelta(hours=1)), 3)
        self.assertEqual(metrics.backfill(rows, self.proj, "own/demo", now + timedelta(hours=1)), 0)
        self.assertEqual([r["quality_and_human"]["reverted_within_7d"] for r in rows], [False, False, None, None])
        metrics.backfill(rows, self.proj, "own/demo", now + timedelta(days=1))
        self.assertEqual([r["quality_and_human"]["reverted_within_7d"] for r in rows], [False, False, True, None])

    def test_rows_count_the_problems_found_after_the_merge(self) -> None:
        cases = [{"pull_request": 1, "found": "user"}, {"pull_request": 1, "found": "later_work"}, {"pull_request": 1, "found": "review"},
                 {"pull_request": "unknown", "found": "user"}]
        self.commit({"verification/replay.json": json.dumps({"cases": cases})})
        flow.git(self.proj, "branch", "-f", "main", "HEAD")
        merged = iso_str(utc_now())
        rows = [{"pr_id": f"own/demo#{n}", "mode": "proof_driven", "quality_and_human": {"reverted_within_7d": None}, "extra": {"merged": merged}} for n in (1, 2)]
        metrics.backfill(rows, self.proj, "own/demo", utc_now())
        self.assertEqual([r["quality_and_human"]["escaped_bugs"] for r in rows], [2, 0])


if __name__ == "__main__":
    unittest.main()
