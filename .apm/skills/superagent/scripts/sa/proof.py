"""The engine lives here; a project only has VERIFY.yaml, or nothing when a language preset fits it.

The settings are always read from the default branch, so a change cannot rewrite the rules that judge it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .board import post_message
from .constants import ROUTER
from .store import Repo, emit, foreign_repo, iso_str, refuse_closed, run_cmd, stage_phase, utc_now
from .change import CASES, UsageError
from .engine_version import compare, local_version
from .engine import contract_section as engine_contract
from .packet import diff_text, proof_text, quoted_docs
from .verify_yaml import CONFIG, EXTRAS, settings, split_clauses
from .watch import check_report_marker

ENGINE = Path(__file__).resolve().parents[1] / "verify_engine.py"
REFERENCES = ENGINE.parents[1] / "references"
CONTRACT = REFERENCES / "PROOF_CONTRACT.template.md"
PROBE = REFERENCES / "BLIND_SPOT_PROBE.template.md"
REGISTER = "verification/replay.json"
CONTRACT_SECTION_RE = re.compile(r"^## Proof Contract[ \t]*$.*", re.M | re.S)
VERDICTS = "VERDICT: PASS|VERDICT: FAIL"
# The member that writes brief.md, and with it the contract, starts before there is one.
BRIEF_ROLE = "brief"


class FlowError(Exception):
    """The project's verification flow is missing or cannot run."""


def rules_ref(project: Path) -> str:
    """The default branch; the remote's copy first, because a local one can be behind or hold unreviewed commits."""
    head = run_cmd(["git", "-C", str(project), "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], timeout=5.0)
    for ref in (head["stdout"].strip() if head["ok"] else "", "origin/main", "origin/master", "main", "master"):
        if ref and run_cmd(["git", "-C", str(project), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], timeout=5.0)["ok"]:
            return ref
    raise FlowError(f"{project} has no main or master branch to read {CONFIG} from")


def show(project: Path, ref: str, path: str) -> str | None:
    res = run_cmd(["git", "-C", str(project), "show", f"{ref}:{path}"], timeout=10.0)
    return res["stdout"] if res["ok"] else None


def workflows(project: Path, commit: str) -> dict[str, str]:
    """The workflow files CI ran for this commit."""
    listing = run_cmd(["git", "-C", str(project), "ls-tree", "-r", "--name-only", commit, "--", ".github/workflows"], timeout=10.0)
    return {p: show(project, commit, p) or "" for p in listing["stdout"].splitlines() if p.endswith((".yml", ".yaml"))}


def read_flow(project: Path) -> dict[str, Any]:
    """The project's VERIFY.yaml on its preset, or the preset its files point to, and the class rules of its register."""
    ref = rules_ref(project)
    listing = run_cmd(["git", "-C", str(project), "ls-tree", "--name-only", ref], timeout=10.0)
    try:
        cfg, source = settings(show(project, ref, CONFIG), listing["stdout"].splitlines(), f"{ref}:{CONFIG}")
        register = json.loads(show(project, ref, REGISTER) or "{}")
        extras = {k: show(project, ref, cfg[k]) if cfg[k] else "" for k in EXTRAS}
        if gone := [cfg[k] for k, text in extras.items() if text is None]:
            raise UsageError(f"{CONFIG} names {', '.join(gone)}, and {ref} has no such file")
        locked, later = split_clauses(extras["contract_extra"], cfg["contract_extra"])
    except (UsageError, ValueError) as exc:
        raise FlowError(f"{project}: {exc}") from None
    return {"ref": ref, "config": cfg, "source": source, "contract": CONTRACT.read_text(encoding="utf-8"), "probe": PROBE.read_text(encoding="utf-8"),
            "locked": locked, "later": later, "probe_extra": extras["probe_extra"].strip(),
            "asks": {name: c["rule"]["ask"] for name, c in register.get("classes", {}).items() if c.get("rule")}}


def probe_limit(project: Path) -> int:
    try:
        return read_flow(project)["config"]["max_probe_rounds"]
    except FlowError:
        return 1


def contract_section(flow: dict[str, Any]) -> str:
    """The template's `## Proof Contract`, filled with what the project's settings and register already say."""
    cfg = flow["config"]
    blocks = {
        "proof-commands": [e["run"] for e in cfg["contract_e2e"] if not e["paths"]],
        "conditional-commands": [f"{', '.join(e['paths'])} => {e['run']}" for e in cfg["contract_e2e"] if e["paths"]],
        "risk": ["low"],
        "protected-tests": [e["path"] for e in cfg["protected_tests"]],
        "high-risk-paths": cfg["high_risk_paths"],
        "recurring-mistakes": [f"{name}: <填寫：{ask}>" for name, ask in flow["asks"].items()],
    }
    text = CONTRACT_SECTION_RE.search(flow["contract"]).group(0)
    for name, lines in blocks.items():
        if lines:
            text = re.sub(rf"^```{name}[ \t]*\n.*?^```", lambda _, n=name, body=lines: "\n".join([f"```{n}", *body, "```"]), text, flags=re.M | re.S)
    if not blocks["conditional-commands"]:
        text = re.sub(r"^```conditional-commands\n```\n\n", "", text, flags=re.M)
    if flow["locked"]:
        text = text.replace("\n```proof-commands\n", f"\n{flow['locked']}\n\n```proof-commands\n", 1)
    return text.rstrip() + "\n" + (f"\n{flow['later']}\n" if flow["later"] else "")


def run_verify(project: Path, ref: str, *argv: str) -> dict[str, Any]:
    """Run the engine in `project`, judged by the settings on `ref`; `data` is its JSON result."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.json"
        res = run_cmd([sys.executable, str(ENGINE), argv[0], "--base", ref, "--json", str(out), *argv[1:]], cwd=project, timeout=180.0)
        if res["returncode"] not in (0, 1) or not out.is_file():
            raise FlowError(f"{ENGINE.name} {argv[0]} could not run: {(res['stderr'] or res['stdout']).strip()[-600:]}")
        return {"pass": res["ok"], "data": json.loads(out.read_text(encoding="utf-8")),
                "lines": [ln for ln in res["stdout"].splitlines() if ln.startswith(("contract:", "tamper:", "recurring:", "fix:"))]}


def brief_path(repo: Repo, rec: dict[str, Any]) -> Path:
    return Path(rec.get("brief_path") or repo.stage_dir(rec["stage"]) / "brief.md")


def check_contract(repo: Repo, rec: dict[str, Any], *, accept_change: bool = False) -> tuple[str | None, list[str]]:
    """(hash of the contract, what keeps work from starting). Once work started the hash must stay the same."""
    brief = brief_path(repo, rec)
    if not brief.is_file():
        return None, [f"{brief} does not exist"]
    locked = None if accept_change else rec.get("contract_sha256")
    res = run_verify(repo.project, rules_ref(repo.project), "contract", "--contract", str(brief),
                     *(["--contract-sha256", locked] if locked else []))
    # An announcement tells what was known before the work. Once a contract was locked, neither an amendment nor a redo adds one.
    known = rec.get("announced_tests", [] if rec.get("contract_history") else None)
    late = [] if known is None else [f"{key} was not announced before work started; leave it out, and the change gets the cross-model check"
                                     for key in announced(res["data"]) if key not in known]
    return res["data"]["sha256"], [*res["data"]["problems"], *late]


def announced(contract: dict[str, Any]) -> list[str]:
    return [f"{e['path']}: {e['test']}" if e["test"] else e["path"] for e in contract.get("expected") or []]


def lock_contract(repo: Repo, rec: dict[str, Any], sha: str, **entry: Any) -> None:
    """Call with the store's lock held, right after `check_contract` gave this hash."""
    rec.setdefault("contract_history", []).append({"at": iso_str(utc_now()), "sha256": sha, **entry})
    rec["contract_sha256"] = sha
    if "announced_tests" not in rec:
        rec["announced_tests"] = announced(run_verify(repo.project, rules_ref(repo.project), "contract", "--contract", str(brief_path(repo, rec)))["data"])


def cmd_amend_contract(args: argparse.Namespace) -> int:
    """Take a decision of the Owner into a locked contract while the members keep their work."""
    repo, ack = Repo(args.project), args.owner_ack.strip()

    def refuse(error: str, text: str, **more: Any) -> int:
        return emit(args, {"ok": False, "error_code": error, "stage": args.stage, **more}, [f"Error [{error}]: {text}"], exit_code=1)

    if not ack:
        return refuse("OWNER_ACK_REQUIRED", "--owner-ack must hold the Owner's words.")
    with repo.lock():
        state = repo.load_state()
        phase = stage_phase(repo, state, args.stage)
        if phase == "closed":
            return refuse_closed(args, args.stage)
        if phase != "open":
            return refuse("STAGE_NOT_FOUND", f"stage '{args.stage}' not found.")
        rec = state["stages"][args.stage]
        workers = repo.load_members().get("workers") or {}
        if not rec.get("contract_sha256"):
            return refuse("CONTRACT_NOT_LOCKED", "no writing member was dispatched yet, so edit brief.md as you like.")
        if wid := running_probe(rec, workers):
            return refuse("PROBE_RUNNING", f"{wid} is checking against the contract as it is; wait for its report.")
        try:
            sha, problems = check_contract(repo, rec, accept_change=True)
        except FlowError as exc:
            return refuse("PROJECT_FLOW_MISSING", f"{exc}.")
        if problems:
            return refuse("CONTRACT_INCOMPLETE", f"`## Proof Contract` in {brief_path(repo, rec)}:\n" + "\n".join(f"  - {p}" for p in problems), problems=problems)
        if sha == rec["contract_sha256"]:
            return refuse("CONTRACT_UNCHANGED", f"`## Proof Contract` in {brief_path(repo, rec)} is what was locked; write the decision there first.")
        lock_contract(repo, rec, sha, owner_ack=ack)
        for key in ("last_gate", "probe_ready"):
            rec.pop(key, None)
        repo.save_state(state)
    writers = [wid for wid, w in workers.items() if w.get("stage") == args.stage and w.get("kind") == "write" and w.get("status") in ("active", "ready")]
    if writers:
        post_message(repo, ROUTER, writers, "ruling", f"驗收條件改了，重讀 {brief_path(repo, rec)} 的 `## Proof Contract`。之前的證明作廢，改完再跑一次 `verify-proof`。",
                     stage=args.stage, owner_ack=ack)
    return emit(args, {"ok": True, "stage": args.stage, "contract_sha256": sha, "told": writers},
                [f"Contract of '{args.stage}' is locked again; earlier proofs no longer count.", f"Told: {', '.join(writers) or 'nobody is at work'}."])


def proof_dir(repo: Repo, stage: str) -> Path:
    return repo.stage_dir(stage) / "proof"


def read_proofs(folder: Path) -> list[dict[str, Any]]:
    """Every readable proof in the order it was made; one still being written has no finished_at."""
    out = []
    for path in sorted(folder.glob("proof-*.json")):
        try:
            out.append({**json.loads(path.read_text(encoding="utf-8")), "path": str(path)})
        except (OSError, ValueError):
            continue
    return out


def write_bundle(proof: dict[str, Any], ui_evidence: dict[str, Any] | None) -> None:
    """proof_bundle.json is the newest proof; the numbered ones stay, because a flag in an earlier one never goes away."""
    made = {**proof, "ui_evidence": ui_evidence}
    Path(proof["path"]).with_name("proof_bundle.json").write_text(json.dumps(made, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def cmd_verify_proof(args: argparse.Namespace) -> int:
    """Run the project's `prove` in the member's worktree; the proof stays in the stage folder."""
    repo = Repo(args.project)
    workdir = Path(args.worktree or os.getcwd()).resolve()
    if other := foreign_repo(repo.project, workdir):
        return emit(args, {"ok": False, "error_code": "FOREIGN_WORKTREE", "workdir": str(workdir), "belongs_to": str(other)},
                    [f"Error [FOREIGN_WORKTREE]: {workdir} belongs to {other}, not to {repo.project}."], exit_code=2)
    state = repo.load_state()
    phase = stage_phase(repo, state, args.stage)
    if phase == "closed":
        return refuse_closed(args, args.stage)
    if phase != "open":
        print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
        return 2
    rec = state["stages"][args.stage]
    if not rec.get("contract_sha256"):
        return emit(args, {"ok": False, "error_code": "CONTRACT_NOT_LOCKED", "stage": args.stage},
                    [f"Error [CONTRACT_NOT_LOCKED]: no writing member was dispatched for '{args.stage}' yet."], exit_code=2)
    folder = proof_dir(repo, args.stage)
    try:
        ref = rules_ref(repo.project)
    except FlowError as exc:
        return emit(args, {"ok": False, "error_code": "PROJECT_FLOW_MISSING"}, [f"Error [PROJECT_FLOW_MISSING]: {exc}."], exit_code=2)
    # Not captured: the checks run for minutes and the member needs to see which one it is on.
    code = subprocess.run([sys.executable, str(ENGINE), "prove", "--base", ref, "--contract", str(brief_path(repo, rec)),
                           "--contract-sha256", rec["contract_sha256"], "--out", str(folder), *(["--probe"] if args.probe else [])], cwd=workdir).returncode
    made = read_proofs(folder)
    if made:
        write_bundle(made[-1], None)
    return emit(args, {"ok": code == 0, "stage": args.stage, "proof": made[-1] if made else None}, [], exit_code=code)


def check_verification(repo: Repo, rec: dict[str, Any], stage: str, commit: str, sha: str | None) -> dict[str, Any]:
    """The contract is untouched, no test was weakened in silence, and this very commit has a passing proof."""
    out: dict[str, Any] = {"name": "project_verification", "pass": False, "commit": sha or commit}
    locked = rec.get("contract_sha256")
    if not sha:
        return {**out, "hint": [f"unknown commit {commit}"]}
    if not locked:
        return {**out, "hint": ["the contract was never locked: no writing member was dispatched for this stage"]}
    try:
        ref = rules_ref(repo.project)
        _, problems = check_contract(repo, rec)
        # Judged again here: the member's own proof is not the source for risk and weakened tests.
        # With the contract, because a test change it announced before work is no surprise.
        judged = run_verify(repo.project, ref, "classify", "--commit", sha, "--contract", str(brief_path(repo, rec)), "--contract-sha256", locked)
    except FlowError as exc:
        return {**out, "hint": [str(exc)]}
    mine = [p for p in read_proofs(proof_dir(repo, stage))
            if p.get("commit") == sha and not p.get("dirty") and (p.get("contract") or {}).get("sha256") == locked]
    proof = mine[-1] if mine else None
    hint = [f"contract: {p}" for p in problems] + ([] if judged["pass"] else judged["lines"])
    if proof is None:
        hint.append(f"no proof of {sha}: run `verify-proof --stage {stage}` in the worktree after the commit")
    elif not proof.get("pass"):
        hint.append(f"the last proof of this commit did not pass: {proof['path']}")
    data = judged["data"]
    reasons = list(dict.fromkeys([*data["probe"]["reasons"], *((proof or {}).get("probe") or {}).get("reasons", [])]))
    versions = compare(workflows(repo.project, sha), (proof or {}).get("engine") or local_version())
    notes = [f"warning: {w}" for w in [*(data.get("drift") or {}).get("warnings", []), *versions]]
    return {**out, "pass": not hint, "rules": ref, "hint": hint, "notes": notes, "proof": proof["path"] if proof else None,
            "risk_tier": "high" if "high" in (data["risk"]["tier"], ((proof or {}).get("risk") or {}).get("tier")) else "low",
            "tamper_flags": len(data["tamper_check"]["flags"]), "probe_reasons": reasons}


def finished_probes(rec: dict[str, Any]) -> list[dict[str, Any]]:
    """The cross-model checks that gave a verdict. One that died without a report used nothing up."""
    out = []
    for p in rec.get("probes") or []:
        ok, verdict = check_report_marker(Path(p["report"]), VERDICTS)
        if ok:
            out.append({**p, "verdict": "PASS" if verdict == "VERDICT: PASS" else "FAIL"})
    return out


def running_probe(rec: dict[str, Any], workers: dict[str, Any]) -> str | None:
    done = {p["worker_id"] for p in finished_probes(rec)}
    return next((wid for wid, w in workers.items() if w.get("stage") == rec["stage"] and w.get("probe")
                 and w.get("status") in ("active", "ready") and wid not in done), None)


def same_change(project: Path, ref: str, a: str, b: str) -> bool:
    """Both commits carry the same diff against the default branch, as after merging it in without a conflict."""
    if a == b:
        return True
    ids = []
    for commit in (a, b):
        diff = subprocess.run(["git", "-C", str(project), "diff", "--no-ext-diff", "--binary", f"{ref}...{commit}"], capture_output=True)
        found = subprocess.run(["git", "-C", str(project), "patch-id", "--verbatim"], input=diff.stdout, capture_output=True)
        if diff.returncode or found.returncode or not found.stdout:
            return False
        ids.append(found.stdout.split()[0])
    return ids[0] == ids[1]


def unreproduced_log(path: str) -> tuple[bool, str]:
    log = Path(path).resolve()
    lines = [ln.strip() for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()] if log.is_file() else []
    if len(lines) < 2 or lines[-1] != "exit=0":
        return False, f"{log} must hold the output of the reported tests and end with exit=0"
    return True, str(log)


def check_probe(repo: Repo, rec: dict[str, Any], workers: dict[str, Any], judged: dict[str, Any], sha: str | None,
                unreproduced: str | None, owner_ack: str | None) -> dict[str, Any]:
    """Whether the one-shot cross-model check lets this commit through. Only its FAIL, a data loss, security or contract
    problem with a failing test, blocks; the count never restarts, or redoing the stage would lift the limit."""
    done, limit = finished_probes(rec), probe_limit(repo.project)
    out: dict[str, Any] = {"name": "cross_model_check", "pass": False, "count": len(done), "limit": limit}
    if wid := running_probe(rec, workers):
        return {**out, "hint": [f"{wid} is still checking"]}
    if owner_ack:
        return {**out, "pass": True, "owner_ack": owner_ack, "notes": [f"owner-ack: {owner_ack}"]}
    reasons = judged.get("probe_reasons") or []
    if not done:
        if reasons:
            return {**out, "needed": True, "hint": [*(f"needed: {r}" for r in reasons),
                                                     "when every other check passes, dispatch the `review` role without --brief"]}
        return {**out, "pass": bool(judged["pass"]), "notes": ["READY_TO_SHIP: low risk and no weakened test"] if judged["pass"] else [],
                "hint": ["unknown until project_verification passes"]}
    last = done[-1]
    try:
        same = bool(sha) and same_change(repo.project, rules_ref(repo.project), last["commit"], str(sha))
    except FlowError as exc:
        return {**out, "hint": [str(exc)]}
    out.update(verdict=last["verdict"], report=last["report"], checked_commit=last["commit"])
    ask = "ask the Owner, then rerun with --probe-ack \"<裁定>\""
    if last["verdict"] == "PASS":
        if same or not reasons:
            return {**out, "pass": True, "notes": [f"passed on {last['commit'][:9]}: {last['report']}"]}
        return {**out, "hint": [f"the change is different from the one that passed ({last['commit'][:9]}); {ask}"]}
    if same:
        if unreproduced:
            ok, text = unreproduced_log(unreproduced)
            return {**out, "pass": ok, "unreproduced": text if ok else None, "hint": [text],
                    "notes": [f"the reported tests do not fail on this commit: {text}"] if ok else []}
        fix = "fix it with `next-round`" if len(done) < limit else f"all {limit} cross-model check(s) are used. Fix it with `next-round`, then {ask}"
        return {**out, "hint": [f"{last['report']} reports a blocking problem. Run its tests on {last['commit'][:9]}: if they pass, "
                                f"rerun with --probe-unreproduced <log>; if they fail, {fix}"]}
    if len(done) < limit:
        return {**out, "needed": True, "hint": ["the fix needs another cross-model check; when every other check "
                                                "passes, dispatch the `review` role without --brief"]}
    return {**out, "hint": [f"all {limit} cross-model check(s) are used and the change is different since; {ask}"]}


def same_model(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """`opus` and `claude-opus-5-6` are one model; an unpinned model is whatever its CLI defaults to."""
    x, y = (str(r.get("model") or "").lower() for r in (a, b))
    if not x or not y:
        return a.get("cli") == b.get("cli")
    return x in y or y in x


def probe_blocker(repo: Repo, rec: dict[str, Any], workers: dict[str, Any], role: dict[str, Any]) -> tuple[str, str] | None:
    """Why the cross-model check may not start: (error code, reason)."""
    ready = rec.get("probe_ready") or {}
    if (ready.get("attempt"), ready.get("round")) != (int(rec.get("attempt", 1)), int(rec.get("round", 1))):
        return "PROBE_TOO_EARLY", "it is the last step: `proof-gate --commit` must pass everything else for the current round first"
    if wid := running_probe(rec, workers):
        return "PROBE_RUNNING", f"{wid} is still checking"
    writers = [w for w in workers.values() if w.get("stage") == rec["stage"] and w.get("kind") == "write" and w.get("role") != BRIEF_ROLE]
    writers = writers or [r for n, r in (rec.get("roles") or {}).items() if r.get("kind") == "write" and n != BRIEF_ROLE]
    if any(same_model(role, w) for w in writers):
        return "PROBE_SAME_MODEL", f"model {role.get('model')} wrote this change; the check needs a different one (`set-role`)"
    done, limit = finished_probes(rec), probe_limit(repo.project)
    if not done:
        return None
    if len(done) >= limit:
        return "PROBE_LIMIT", f"every check is used ({limit} in total, redoing the stage included); ask the Owner"
    if done[-1]["verdict"] == "PASS":
        return "PROBE_LIMIT", "only a check that found a blocking problem is followed by a second one"
    since = run_verify(repo.project, rules_ref(repo.project), "classify", "--commit", ready["commit"], "--since", done[-1]["commit"])
    if not since["data"]["since"]["test_files"]:
        return "PROBE_NEEDS_TEST", f"no test changed since {done[-1]['commit'][:9]}; add the one that reproduces the problem"
    if not since["data"]["since"]["cases"]:
        return "PROBE_NEEDS_CASE", f"{CASES} has no new case since {done[-1]['commit'][:9]}; register the problem with its class"
    return None


def write_probe_brief(repo: Repo, rec: dict[str, Any], brief: Path) -> None:
    """The project's instructions and the change itself, in two files. No ruling and no report of the writer: a fresh look."""
    flow = read_flow(repo.project)
    commit, ref, done = rec["probe_ready"]["commit"], flow["ref"], finished_probes(rec)
    git = f"git -C {repo.project.as_posix()}"
    again = (f"- **這是再次檢查**。上一次的報告：`{done[-1]['report']}`\n"
             f"- **只看這些修正**。整個改動是 `{git} diff {ref}...{commit}`\n" if done else "")
    section = CONTRACT_SECTION_RE.search(brief_path(repo, rec).read_text(encoding="utf-8").replace("\r\n", "\n"))
    contract = engine_contract(section.group(0)) if section else ""
    diff = brief.with_suffix(".diff")
    span = f"{done[-1]['commit']}..{commit}" if done else f"{ref}...{commit}"  # a second check looks at the fix alone
    try:
        quoted = quoted_docs(repo.project, commit, contract)
        diff.write_text(diff_text(repo.project, span, flow["config"]["tamper"]["test_files"]), encoding="utf-8", newline="\n")
    except UsageError as exc:
        raise FlowError(f"{repo.project}: {exc}") from None
    text = (f"# 階段 {rec['stage']}：跨模型檢查（第 {len(done) + 1} 次，總共最多 {flow['config']['max_probe_rounds']} 次）\n\n"
            f"- **改動**：`{diff}`。很長的行只留下改到的地方，寫成 `[-拿掉-]{{+加上+}}`；只有行號變的地方不列。完整的是 `{git} diff {span}`\n"
            f"- **驗收條件、證明摘要、引用的文件**：附在本檔最後。完整的證明檔是 `{rec['probe_ready']['proof']}`\n"
            "- **不要整份讀專案根目錄的文件**，它們可能比你能讀的還長。要查時搜尋關鍵字，只讀找到的那一段\n"
            f"{again}\n"
            "這是唯讀的工作：不改檔案，不 commit，不 push。報告路徑和回報指令在你的 prompt 檔。\n\n"
            + flow["probe"].strip().replace("\n## 報告\n", f"\n## 這個專案另外要看的\n\n{flow['probe_extra']}\n\n## 報告\n" if flow["probe_extra"] else "\n## 報告\n", 1)
            + f"\n\n# 附件\n\n## 驗收條件（Proof Contract）\n\n{contract}\n\n## 證明摘要\n\n{proof_text(rec['probe_ready']['proof'])}\n"
            + (f"\n## 驗收條件引用的文件\n\n{quoted}" if quoted else ""))
    brief.write_text(text, encoding="utf-8")
