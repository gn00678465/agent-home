"""Stage lifecycle: brief skeleton, verify gate, reset stop-loss and archiving a closed stage."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .board import post_message
from .constants import (DEFAULT_KINDS, DEFAULT_MAX_REVIEW_ROUNDS, DEFAULT_MAX_STAGE_RESETS, PLACEHOLDER_RE,
                        ROUND_LIMIT_STATUS, ROUND_LOG_RE, ROUTER)
from .metrics import record_merge
from .proof import (FlowError, check_probe, check_verification, contract_section, proof_dir, read_flow, rules_ref, write_bundle,
                    read_proofs)
from .store import Repo, atomic_write_json, emit, iso_str, parse_iso, read_json, refuse_closed, run_cmd, stage_phase, utc_now
from .watch import check_report_marker


SCOPE_RULE = ("`proof-gate --commit` 拿這個分支自己的改動比對下面的 `scope` 區塊，併入預設分支帶進來的檔案不算：一行一個 glob，相對 worktree 根目錄，"
              "`**` 跨目錄，`*` 不跨 `/`，結尾 `/` 代表整個目錄。區塊外的檔案逐一列名後擋下；區塊留空代表不允許改任何檔案。")
SCOPE_BLOCK_RE = re.compile(r"^```scope[ \t]*\n(.*?)^```", re.M | re.S)
STATES_BLOCK_RE = re.compile(r"^```states[ \t]*\n(.*?)^```", re.M | re.S)
STATES_NONE_RE = re.compile(r"^none(?:\s*[:：]\s*(.*))?$", re.I)
STATES_RULE = ("`proof-gate --commit` 拿 `acceptance.json` 的 `states` 比對下面的 `states` 區塊：一行一個必驗設計稿狀態名稱，"
               "`#` 開頭是註解；區塊留空即 FAIL。無設計稿的 CLI／部署階段單獨寫一行 `none: <理由>`（不可與其他狀態混列）。")
CI_BLOCK_RE = re.compile(r"^```ci[ \t]*\n(.*?)^```", re.M | re.S)
CI_RULE = ("`proof-gate --commit` 向 GitHub 查同一個 commit 的 CI：下面的 `ci` 區塊一行一個 job 名稱，`#` 開頭是註解，"
           "列出的 job 都要成功；區塊留空即 FAIL。這些 job 會跑的檢查，本機不再整套重跑，只跑這次改到的測試和 CI 沒有的檢查。"
           "專案沒有 CI 時單獨寫一行 `none: <理由>`，全部檢查照舊在本機跑。")
GITHUB_SLUG_RE = re.compile(r"(?:^|[@/])github\.com(?::\d+/|[:/])([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
FIX_ROUND_SCOPE_RULE = ("修正輪的 `brief_r<n>.md` 不能放寬或改變範圍：scope 只認 `brief.md` 的區塊，"
                        "`brief_r<n>.md` 裡的 `scope` 區塊不生效；範圍外的檔案只能逐檔 `--owner-ack`。")
FIX_ROUND_STATES_RULE = ("修正輪的 `brief_r<n>.md` 不能刪改必驗狀態：states 只認 `brief.md` 的區塊，"
                         "`brief_r<n>.md` 裡的 `states` 區塊不生效。")
FIX_ROUND_BRIEF_RE = re.compile(r"brief_r\d+\.md")
ACCEPTANCE_FILE = "acceptance.json"
ACCEPTANCE_FORMAT = ('{"served_commit": "<serve 跑的 commit>", "screenshots": ["shots/home.png"], '
                     '"deploy_steps": [{"step": "install", "done": true}]}')
ACCEPTANCE_STATES_FORMAT = ('{"served_commit": "<serve 跑的 commit>", '
                            '"ui_review_report": "report-ui-review-r1.md", '
                            '"states": [{"state": "<狀態名>", "screenshot": "shots/state.png", '
                            '"expected": "<預期>", "actual": "<實測>", "pass": true}], '
                            '"deploy_steps": [{"step": "install", "done": true}]}')
UI_REVIEW_BRIEF_NAME = "brief-ui-review.md"


# The Owner approves both at once, and preflight tries both; otherwise the check would stop a run nobody is watching.
DEFAULT_STAGE_ROLES: tuple[tuple[str, str], ...] = (("impl", "write"), ("review", "review"))
# A stage starts with the writer alone. `review` joins when a change turns out to need the cross-model check.
STARTING_ROLES = ("impl",)


def _default_roles_snapshot(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build the normalized default (impl/review) role map from config.json `kinds`."""
    kinds_cfg = cfg.get("kinds") or {}
    roles: dict[str, dict[str, Any]] = {}
    for role_name, kind in DEFAULT_STAGE_ROLES:
        base = {**DEFAULT_KINDS.get(kind, {}), **(kinds_cfg.get(kind) or {})}
        roles[role_name] = {
            "kind": kind,
            "ade": base.get("ade"),
            "cli": base.get("cli"),
            "model": base.get("model"),
            "effort": base.get("effort"),
        }
    return roles


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def reap_stale_reservations(stage_rec: dict[str, Any], now: datetime | None = None) -> list[str]:
    """Reap expired or dead-pid entries in pending_dispatches (decrements dispatch_counts, never dispatch_seq).

    Note: PID liveness checks assume a single-host `.superagent/` store (per SKILL.md: `.superagent/` is per-machine).
    """
    pending = stage_rec.get("pending_dispatches")
    if not isinstance(pending, dict) or not pending:
        return []
    now_dt = now or utc_now()
    stale_tokens: list[tuple[str, dict[str, Any], str]] = []
    for token, info in list(pending.items()):
        if not isinstance(info, dict):
            stale_tokens.append((token, {}, "malformed"))
            continue
        reason = None
        deadline = parse_iso(info.get("deadline"))
        if deadline is not None and now_dt >= deadline:
            reason = "deadline expired"
        else:
            pid = info.get("pid")
            if isinstance(pid, int) and not _pid_alive(pid):
                reason = f"pid {pid} not running"
        if reason:
            stale_tokens.append((token, info, reason))
    if not stale_tokens:
        return []
    dc = stage_rec.get("dispatch_counts")
    notes: list[str] = []
    for token, info, reason in stale_tokens:
        pending.pop(token, None)
        if isinstance(dc, dict) and info.get("role"):
            ck = f"{int(info.get('attempt', 1))}:{int(info.get('round', 1))}:{info['role']}"
            if ck in dc:
                new_val = max(0, int(dc[ck]) - 1)
                if new_val == 0:
                    dc.pop(ck, None)
                else:
                    dc[ck] = new_val
        notes.append(f"reaped stale dispatch reservation '{token}' ({reason})")
    if not pending:
        stage_rec.pop("pending_dispatches", None)
    return notes


def _check_default_roles(
    stage: str, cfg: dict[str, Any], approved: Any, confirm_roles: bool,
) -> tuple[dict[str, dict[str, Any]], tuple[dict[str, Any], list[str], int] | None]:
    """Validate default roles against native-review guard and Owner approval snapshot."""
    proposed_roles = _default_roles_snapshot(cfg)
    for rname, rcfg in proposed_roles.items():
        if rcfg.get("kind") == "review" and rcfg.get("ade") == "native":
            return proposed_roles, (
                {"ok": False, "error_code": "NATIVE_REVIEW_FORBIDDEN", "role": rname, "kind": "review", "ade": "native"},
                [f"Error [NATIVE_REVIEW_FORBIDDEN]: default role '{rname}' (kind=review) cannot use ade='native' "
                 "(update config.json kinds.review.ade to hc or orca)."],
                1,
            )
    if proposed_roles != approved and not confirm_roles:
        changed = bool(approved)
        lines = [
            f"Default roles for stage '{stage}' require Owner confirmation"
            + (" (config.json kinds changed since last approval):" if changed else ":"),
            *(f"  {n} ({v['kind']}): ade={v['ade']} cli={v['cli']} model={v['model']} effort={v['effort']}"
              for n, v in proposed_roles.items()),
            "Ask the Owner to accept these values, then rerun `stage-new --with-default-roles --confirm`.",
        ]
        return proposed_roles, (
            {"ok": False, "error_code": "ROLE_CONFIRM_REQUIRED", "stage": stage,
             "proposal": proposed_roles, "approved_snapshot_changed": changed},
            lines,
            3,
        )
    return proposed_roles, None


def cmd_stage_new(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    repo.load_config()
    stage = args.stage.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", stage):
        print(f"Error: invalid stage name '{stage}'", file=sys.stderr)
        return 1
    with_default_roles = bool(getattr(args, "with_default_roles", False))
    confirm_roles = bool(getattr(args, "confirm", False))
    if confirm_roles and not with_default_roles:
        print("Error: --confirm requires --with-default-roles", file=sys.stderr)
        return 1

    base_ref = args.base
    if not base_ref:
        git_res = run_cmd(["git", "-C", str(repo.project), "rev-parse", "--short", "HEAD"], timeout=5.0)
        base_ref = git_res["stdout"].strip() if git_res["ok"] else "HEAD"
    try:
        flow = read_flow(repo.project)
        contract = contract_section(flow)
    except FlowError as exc:
        return emit(args, {"ok": False, "error_code": "PROJECT_FLOW_MISSING", "stage": stage},
                    [f"Error [PROJECT_FLOW_MISSING]: {exc}."], exit_code=1)
    ci_jobs = "".join(f"{job}\n" for job in flow["config"].get("ci_jobs") or [])
    sdir = repo.stage_dir(stage)
    logs = sdir / "logs"
    brief = sdir / "brief.md"
    roles_registered: list[str] = []
    with repo.lock():
        cfg = repo.load_config()
        state = repo.load_state()
        phase = stage_phase(repo, state, stage)
        if phase in ("closed", "archived"):
            print(f"Error: stage '{stage}' is {phase} ({repo.archive_dir(stage)}); use a new stage name.", file=sys.stderr)
            return 1
        prior = (state.get("stages") or {}).get(stage) or {}
        if str(prior.get("status", "")).startswith("halted"):
            print(f"Error: stage '{stage}' is halted; Owner must rule via `reset-stage --owner-ack`.", file=sys.stderr)
            return 1
        if prior.get("status") == ROUND_LIMIT_STATUS:
            print(f"Error: stage '{stage}' used all its review rounds; redo it via `reset-stage --reason`.", file=sys.stderr)
            return 1
        if prior and prior.get("goal") != args.goal and not args.force:
            return emit(args, {"ok": False, "error_code": "STAGE_EXISTS", "stage": stage, "goal": prior.get("goal")},
                        [f"Error [STAGE_EXISTS]: stage '{stage}' is open with another goal: {prior.get('goal')}",
                         "Use a new stage name; --force rewrites this stage's goal and brief."], exit_code=1)
        if args.force and prior.get("contract_sha256"):
            return emit(args, {"ok": False, "error_code": "CONTRACT_LOCKED", "stage": stage},
                        [f"Error [CONTRACT_LOCKED]: work on stage '{stage}' has started, so --force may not rewrite its contract.",
                         "Redo it with `reset-stage --reason`, or edit brief.md and `amend-contract --owner-ack \"<裁定>\"`."], exit_code=1)
        stage_roles: dict[str, Any] | None = dict(prior["roles"]) if "roles" in prior else None
        if with_default_roles:
            proposed_roles, err = _check_default_roles(stage, cfg, state.get("approved_default_roles"), confirm_roles)
            if err is not None:
                return emit(args, err[0], err[1], exit_code=err[2])
            if confirm_roles:
                state["approved_default_roles"] = proposed_roles
            # Preserve any existing Owner-customized roles on `stage-new --force --with-default-roles`.
            stage_roles = {**{r: proposed_roles[r] for r in STARTING_ROLES}, **(stage_roles or {})}
            roles_registered = sorted(STARTING_ROLES)
        for d in (sdir, logs, sdir / "watchdog"):
            d.mkdir(parents=True, exist_ok=True)
        is_user_visible = bool(args.user_visible or prior.get("user_visible"))
        wrote_brief = False
        if not brief.exists() or args.force:
            wrote_brief = True
            states_section = f"## 設計稿必驗狀態（user-visible）\n{STATES_RULE}\n\n```states\n```\n\n" if is_user_visible else ""
            brief.write_text(
                f"# 階段 {stage}：實作 Brief\n\n"
                f"## Mandate（目標與邊界）\n- **目標**：{args.goal}\n- **起點（base）**：`{base_ref}`\n"
                f"- **專案目錄**：`{repo.project}`\n- **日誌目錄**：`{logs}`（每份 `.log` 最後一行必須寫 `exit=<結束碼>`；第 n 輪修正的日誌檔名加 `r<n>_` 前綴）\n\n"
                f"## 允許改動範圍\n{SCOPE_RULE}\n\n```scope\n```\n\n"
                f"{contract}\n"
                f"## CI 負責的檢查\n{CI_RULE}\n\n```ci\n{ci_jobs}```\n\n"
                f"{states_section}"
                f"## 不變量與邊界條件\n- （由 Coordinator / Brief Member 補齊 `INV-xx` 不變量與禁止碰觸範圍）\n\n"
                # One brief serves several roles, so the report path lives in each worker's prompt, not here.
                "## 報告\n- 報告路徑和回報指令寫在各 member 的 prompt 檔（dispatch 依角色各產生一份）。"
                "報告最後一行單獨寫完成標記，例如 `IMPL DONE`。\n",
                encoding="utf-8")
        if prior:
            reap_stale_reservations(prior)
        state["active_stage"] = stage
        state.setdefault("stages", {})[stage] = {
            # Recreating a stage must not clear its reset count, round or attempt, or the stop-losses can be bypassed.
            "round": 1,
            "attempt": 1,
            **{k: prior[k] for k in ("reset_count", "reset_history", "round", "round_history", "attempt", "roles",
                                     "user_visible", "states_required", "ci_required", "dispatch_seq", "dispatch_counts", "pending_dispatches",
                                     "contract_sha256", "contract_history", "announced_tests", "probes", "probe_ready")
               if k in prior},
            **({"roles": stage_roles} if stage_roles is not None else {}),
            **({"user_visible": True} if args.user_visible else {}),
            **({"states_required": True} if is_user_visible and wrote_brief else {}),
            **({"ci_required": True} if wrote_brief else {}),
            "stage": stage, "goal": args.goal, "base": base_ref, "status": "briefing",
            "stage_dir": str(sdir), "logs_dir": str(logs), "brief_path": str(brief),
            "created_at": iso_str(utc_now()),
        }
        repo.save_state(state)
    summary = [f"Stage '{stage}' ready (base={base_ref}).", f"Brief: {brief}"]
    if roles_registered:
        summary.append(f"Default roles registered: {', '.join(roles_registered)}")
    payload: dict[str, Any] = {"stage": state["stages"][stage]}
    if roles_registered:
        payload["roles_registered"] = roles_registered
    return emit(args, payload, summary)


def cmd_mark_user_visible(args: argparse.Namespace) -> int:
    """Mark an existing stage user-visible; there is no unmark, so a stage cannot shed the acceptance check."""
    repo = Repo(args.project)
    with repo.lock():
        state = repo.load_state()
        phase = stage_phase(repo, state, args.stage)
        if phase in ("none", "archived"):
            print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
            return 1
        if phase == "closed":
            return refuse_closed(args, args.stage)
        rec = state["stages"][args.stage]
        rec["user_visible"] = True
        # An earlier pass never checked the acceptance record.
        rec.pop("last_gate", None)
        repo.save_state(state)
    record = repo.stage_dir(args.stage) / ACCEPTANCE_FILE
    return emit(args, {"ok": True, "stage": args.stage, "user_visible": True, "acceptance_record": str(record)},
                [f"Stage '{args.stage}' is user-visible; `proof-gate --commit` now requires {record}."])


def glob_regex(pattern: str) -> re.Pattern[str]:
    if pattern.endswith("/"):
        pattern += "**"
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        else:
            out.append({"*": "[^/]*", "?": "[^/]"}.get(pattern[i], re.escape(pattern[i])))
            i += 1
    return re.compile("".join(out))


def branch_start(repo: Repo, base: str, commit: str) -> str:
    """What the stage's own changes are compared with: its base, or the default branch where that was merged in later. Otherwise
    the files other pull requests brought in would count. A commit that is on the default branch already keeps its base, and so
    does a stage on top of an unmerged one."""
    def git(*argv: str) -> str:
        res = run_cmd(["git", "-C", str(repo.project), *argv], timeout=10.0)
        return res["stdout"].strip() if res["ok"] else ""

    try:
        merged = git("merge-base", rules_ref(repo.project), commit)
    except FlowError:
        return base
    began = git("merge-base", base, commit)
    later = bool(merged and began) and merged != resolve_commit(repo, commit) and git("merge-base", began, merged) == began
    return merged if later else base


def check_scope(repo: Repo, rec: dict[str, Any], commit: str, acks: dict[str, str]) -> dict[str, Any]:
    brief = Path(rec.get("brief_path") or repo.stage_dir(rec["stage"]) / "brief.md")
    text = brief.read_text(encoding="utf-8", errors="replace") if brief.is_file() else ""
    blocks = SCOPE_BLOCK_RE.findall(text)
    if not blocks:
        return {"name": "scope", "pass": False, "brief": str(brief), "error": "no scope block",
                "hint": [f"{brief} has no ```scope block. Add one listing the allowed paths, one glob per line:",
                         "  ```scope", "  src/features/agent/**", "  test/**", "  ```", SCOPE_RULE]}
    allowed = [ln.strip() for b in blocks for ln in b.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    base = branch_start(repo, str(rec.get("base") or ""), commit)
    # Three dots diff from the merge base, so a base ref that moved on after the branch point adds nothing.
    res = run_cmd(["git", "-C", str(repo.project), "diff", "--name-only", "--no-renames", "-z", f"{base}...{commit}"],
                  timeout=30.0)
    if not res["ok"]:
        return {"name": "scope", "pass": False, "brief": str(brief), "base": base, "commit": commit,
                "error": res["stderr"].strip(), "hint": [f"git diff {base}...{commit} failed: {res['stderr'].strip()}"]}
    changed = [f for f in res["stdout"].split("\0") if f]
    regexes = [glob_regex(p) for p in allowed]
    outside = [f for f in changed if not any(r.fullmatch(f) for r in regexes)]
    unacked = [f for f in outside if f not in acks]
    ignored = sorted(str(f) for f in brief.parent.glob("brief_r*.md") if FIX_ROUND_BRIEF_RE.fullmatch(f.name)
                     and SCOPE_BLOCK_RE.search(f.read_text(encoding="utf-8", errors="replace")))
    return {"name": "scope", "pass": not unacked, "brief": str(brief), "base": base, "commit": commit,
            "allowed": allowed, "changed": len(changed), "outside": unacked,
            "owner_acks": {f: acks[f] for f in outside if f in acks}, "ignored_scope_blocks": ignored,
            "notes": [f"{f}：{FIX_ROUND_SCOPE_RULE}" for f in ignored],
            "hint": [*(f"outside scope: {f}" for f in unacked),
                     f"allowed ({brief}): {', '.join(allowed) or '(empty)'}",
                     "Revert these files, widen the brief's scope block, or pass --owner-ack '<path>=<reason>' per file."]}


def parse_none_or_names(blocks: list[str], what: str) -> tuple[list[str], str | None, str | None]:
    """Lines of a brief block as (names, none_reason, error); exactly one of the three is set."""
    lines = [ln.strip() for b in blocks for ln in b.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return [], None, f"{what} block is missing or empty (list names or `none: <理由>`)"
    if any(STATES_NONE_RE.fullmatch(ln) for ln in lines):
        m = STATES_NONE_RE.fullmatch(lines[0]) if len(lines) == 1 else None
        reason = (m.group(1) or "").strip() if m else ""
        return ([], reason, None) if reason else ([], None, f"{what} `none: <理由>` needs a reason and cannot mix with names")
    return list(dict.fromkeys(lines)), None, None


def check_ci(repo: Repo, rec: dict[str, Any], commit: str) -> dict[str, Any]:
    """The CI jobs that replace local checks must have succeeded on this very commit; anything unknown fails."""
    brief = Path(rec.get("brief_path") or repo.stage_dir(rec["stage"]) / "brief.md")
    blocks = CI_BLOCK_RE.findall(brief.read_text(encoding="utf-8", errors="replace") if brief.is_file() else "")
    out: dict[str, Any] = {"name": "ci", "pass": False, "brief": str(brief), "commit": commit}
    if not blocks and not rec.get("ci_required"):
        return {**out, "pass": True, "notes": ["未宣告 CI 負責的檢查（舊階段的 brief.md 沒有 ci 區塊），CI 結果未確認"]}
    jobs, none_reason, error = parse_none_or_names(blocks, "```ci")
    if none_reason:
        return {**out, "pass": True, "notes": [f"未確認 CI（none: {none_reason}），全部檢查須在本機跑"]}
    if error:
        return {**out, "error": error, "hint": [f"{brief}: {error}", CI_RULE]}
    url = run_cmd(["git", "-C", str(repo.project), "remote", "get-url", "origin"], timeout=5.0)["stdout"].strip()
    slug, sha = GITHUB_SLUG_RE.search(url), resolve_commit(repo, commit)
    if not slug or not sha:
        return {**out, "hint": [f"cannot look up CI: origin {url!r} is not on github.com" if sha else f"unknown commit {commit}"]}
    res = run_cmd(["gh", "api", "--paginate", f"repos/{slug.group(1)}/commits/{sha}/check-runs?per_page=100&filter=latest",
                   "--jq", ".check_runs[] | [.name, .status, .conclusion] | @json"], timeout=60.0)
    if not res["ok"]:
        return {**out, "hint": [f"cannot read CI results of {sha}: {res['stderr'].strip() or res['stdout'].strip()}"]}
    runs = [json.loads(ln) for ln in res["stdout"].splitlines() if ln.strip()]
    names = {r[0] for r in runs}
    # A job the brief does not list may skip itself (path filters, release-only jobs); a listed one stands in for a local check.
    bad = [f"{n}: {c or s}" for n, s, c in runs if c != "success" and (n in jobs or c not in ("skipped", "neutral"))]
    bad += [f"{j}: no run on this commit" for j in jobs if j not in names]
    return {**out, "pass": not bad, "sha": sha, "jobs": jobs, "runs": len(runs), "failures": bad,
            "hint": [f"CI on {sha}:", *(f"  {b}" for b in bad), "Push the commit, wait for CI or fix it, then rerun proof-gate."]}


def gate_snapshot(rec: dict[str, Any]) -> tuple[Any, ...]:
    brief = Path(rec.get("brief_path") or "")
    digest = hashlib.sha256(brief.read_bytes()).hexdigest() if brief.is_file() else None
    return (
        bool(rec.get("user_visible")),
        int(rec.get("attempt", 1)),
        str(rec.get("base") or ""),
        digest,
        int(rec.get("dispatch_seq", 0)),
        bool(rec.get("pending_dispatches")),
    )


def resolve_commit(repo: Repo, ref: str) -> str | None:
    res = run_cmd(["git", "-C", str(repo.project), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], timeout=5.0)
    return res["stdout"].strip() if res["ok"] else None


def _safe_stage_file(root: Path, rel: str, label: str, missing: list[str], *, require_nonempty: bool = True) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        missing.append(f"{label}: path must be a non-empty string")
        return None
    p = root / rel
    if Path(rel).is_absolute() or ".." in Path(rel).parts or not p.resolve().is_relative_to(root):
        missing.append(f"{label}: {rel} is not inside {root} (absolute path, '..' or a symlink pointing out)")
        return None
    if not p.is_file() or (require_nonempty and p.stat().st_size == 0):
        missing.append(f"{label}: {p} does not exist or is empty")
        return None
    return p


def parse_brief_states(brief_text: str, *, required: bool) -> tuple[str, list[str], str | None]:
    """Parse ```states blocks in brief.md.

    Returns (mode, states, error_or_reason):
    - mode == 'legacy': no states block and not required (old stage)
    - mode == 'none': single valid `none: <reason>` line (CLI/deploy stage without design spec)
    - mode == 'states': non-empty list of declared design states
    - mode == 'error': invalid/empty/missing states block (error_or_reason explains why)
    """
    blocks = STATES_BLOCK_RE.findall(brief_text)
    if not blocks:
        if required:
            return "error", [], "brief.md is missing a ```states block (declare required states or `none: <理由>`)"
        return "legacy", [], None
    states, none_reason, error = parse_none_or_names(blocks, "brief.md ```states")
    if error:
        return "error", [], error
    return ("none", [], none_reason) if none_reason else ("states", states, None)


def is_ui_review_worker(worker: dict[str, Any], sdir: Path, stage: str, attempt: int, rnd: int) -> bool:
    if worker.get("stage") != stage or worker.get("kind") != "review":
        return False
    if int(worker.get("attempt") or 1) != attempt or int(worker.get("round") or 1) != rnd:
        return False
    bpath = worker.get("brief_path")
    if not bpath:
        return False
    return Path(bpath).resolve() == (sdir / UI_REVIEW_BRIEF_NAME).resolve()


def _int_seq(val: Any) -> int | None:
    return val if isinstance(val, int) and not isinstance(val, bool) else None


def _check_ui_review_completeness(
    sdir: Path, stage: str, attempt: int, rnd: int,
    members: dict[str, Any] | None, missing: list[str], notes: list[str],
) -> None:
    workers = (members or {}).get("workers") or {}
    ui_workers = [
        (wid, w) for wid, w in sorted(workers.items())
        if isinstance(w, dict) and is_ui_review_worker(w, sdir, stage, attempt, rnd)
    ]
    if not ui_workers:
        return
    orphans: list[tuple[str, dict[str, Any], str, str]] = []
    active_unfinished: set[str] = set()
    for wid, w in ui_workers:
        rpath = Path(w["report_path"]) if w.get("report_path") else None
        rep_name = rpath.name if rpath else "(none)"
        status = w.get("status")
        done_seq = w.get("done_seq")
        if status == "active" and not done_seq:
            active_unfinished.add(wid)
            missing.append(f"ui_review[{wid}] ({rep_name}): still active without done post")
            continue
        if rpath is None:
            reason = "missing report_path"
        elif not rpath.is_file():
            reason = "report file missing"
        elif rpath.stat().st_size == 0:
            reason = "report file is empty"
        else:
            verdict_ok, _ = check_report_marker(rpath, "VERDICT: PASS|VERDICT: FAIL")
            if verdict_ok:
                continue
            reason = "missing valid VERDICT: PASS|VERDICT: FAIL marker"
        if status != "closed":
            missing.append(f"ui_review[{wid}] ({rep_name}): {reason} (status={status or 'unknown'}, not closed)")
            continue
        orphans.append((wid, w, rep_name, reason))

    if not orphans:
        return
    # 1-to-1 bipartite matching ensures a single replacement cannot exempt multiple closed reviewers.
    succ: dict[str, list[str]] = {}
    for oid, ow, _, _ in orphans:
        closed_seq = _int_seq(ow.get("closed_dispatch_seq"))
        if closed_seq is None:
            succ[oid] = []
            continue
        cands: list[str] = []
        for sid, sw in ui_workers:
            if sid == oid or sid in active_unfinished:
                continue
            s_seq = _int_seq(sw.get("dispatch_seq"))
            if s_seq is not None and s_seq > closed_seq:
                cands.append(sid)
        succ[oid] = cands
    owner: dict[str, str] = {}

    def _aug(oid: str, seen: set[str]) -> bool:
        for sid in succ[oid]:
            if sid in seen:
                continue
            seen.add(sid)
            if sid not in owner or _aug(owner[sid], seen):
                owner[sid] = oid
                return True
        return False

    unmatched: set[str] = set()
    for oid, _, _, _ in orphans:
        if not _aug(oid, set()):
            unmatched.add(oid)
    matched_to = {oid: sid for sid, oid in owner.items()}
    for oid, ow, rep_name, reason in orphans:
        if oid in unmatched:
            detail = "missing closed_dispatch_seq" if _int_seq(ow.get("closed_dispatch_seq")) is None else "no exclusive post-close replacement"
            missing.append(f"ui_review[{oid}] ({rep_name}): {reason} (closed; {detail})")
        else:
            notes.append(f"ui_review[{oid}] ({rep_name}): {reason}; replaced by {matched_to[oid]}")


def check_acceptance(
    repo: Repo, stage: str, commit: str, *, stage_rec: dict[str, Any] | None = None,
    members: dict[str, Any] | None = None, attempt: int = 1, rnd: int = 1,
) -> dict[str, Any]:
    sdir = repo.stage_dir(stage)
    path = sdir / ACCEPTANCE_FILE
    brief = Path((stage_rec or {}).get("brief_path") or (sdir / "brief.md"))
    brief_text = brief.read_text(encoding="utf-8", errors="replace") if brief.is_file() else ""
    mode, declared_states, state_info = parse_brief_states(brief_text, required=bool((stage_rec or {}).get("states_required")))
    ignored_states = sorted(
        str(f) for f in sdir.glob("brief_r*.md")
        if FIX_ROUND_BRIEF_RE.fullmatch(f.name)
        and STATES_BLOCK_RE.search(f.read_text(encoding="utf-8", errors="replace"))
    )
    notes = [f"{f}：{FIX_ROUND_STATES_RULE}" for f in ignored_states]
    try:
        rec = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except ValueError:
        rec = None
    missing: list[str] = []
    found = isinstance(rec, dict)
    if mode == "error" and state_info:
        missing.append(f"states: {state_info}")
    elif mode == "legacy":
        notes.append("未宣告設計稿狀態（brief.md 無 states 區塊，沿用舊 screenshots 規則）")
    elif mode == "none":
        notes.append(f"未需設計稿狀態（states=none: {state_info}）")
    if not found:
        missing.append(f"record: {path} is missing or not a JSON object")
        rec = {}
    elif not rec.get("served_commit"):
        missing.append("served_commit: the commit the real environment served during acceptance")
    elif resolve_commit(repo, str(rec["served_commit"])) != resolve_commit(repo, commit):
        missing.append(f"served_commit: {rec['served_commit']} is not --commit {commit}; redeploy and accept this commit again")
    root = path.parent.resolve()
    if mode == "states":
        if found:
            raw_states = rec.get("states")
            if not (isinstance(raw_states, list) and raw_states):
                missing.append("states: non-empty list of state verification entries required")
                raw_states = []
            by_name: dict[str, dict[str, Any]] = {}
            for idx, entry in enumerate(raw_states):
                if not isinstance(entry, dict):
                    missing.append(f"states[{idx}]: must be an object")
                    continue
                sname = entry.get("state")
                if not isinstance(sname, str) or not sname.strip():
                    missing.append(f"states[{idx}]: missing non-empty state name")
                    continue
                sname = sname.strip()
                by_name[sname] = entry
                _safe_stage_file(root, entry.get("screenshot"), f"states[{sname}].screenshot", missing)
                if not isinstance(entry.get("expected"), str) or not entry["expected"].strip():
                    missing.append(f"states[{sname}].expected: non-empty expected result required")
                if not isinstance(entry.get("actual"), str) or not entry["actual"].strip():
                    missing.append(f"states[{sname}].actual: non-empty actual measurement required")
                if entry.get("pass") is not True:
                    missing.append(f"states[{sname}].pass: must be true (got {entry.get('pass')!r})")
            for req_state in declared_states:
                if req_state not in by_name:
                    missing.append(f"states: missing required state '{req_state}' declared in brief.md")
            rep_rel = rec.get("ui_review_report")
            rep_path = _safe_stage_file(root, rep_rel, "ui_review_report", missing)
            if rep_path is not None:
                expected_ui_brief = (sdir / UI_REVIEW_BRIEF_NAME).resolve()
                workers = ((members or {}).get("workers") or {})
                matched_workers = [
                    wid for wid, w in workers.items()
                    if w.get("stage") == stage and w.get("kind") == "review"
                    and int(w.get("attempt", 1)) == attempt and int(w.get("round", 1)) == rnd
                    and w.get("report_path") and Path(w["report_path"]).resolve() == rep_path.resolve()
                    and w.get("brief_path") and Path(w["brief_path"]).resolve() == expected_ui_brief
                ]
                if not matched_workers:
                    missing.append(
                        f"ui_review_report: {rep_rel} does not match any round {rnd} (attempt {attempt}) "
                        f"black-box ui-review worker ({UI_REVIEW_BRIEF_NAME})"
                    )
                else:
                    verdict_ok, _ = check_report_marker(rep_path, "VERDICT: PASS|VERDICT: FAIL")
                    if not verdict_ok:
                        missing.append(f"ui_review_report: {rep_rel} missing valid VERDICT: PASS|VERDICT: FAIL marker")
        _check_ui_review_completeness(sdir, stage, attempt, rnd, members, missing, notes)
    elif mode in ("legacy", "none"):
        shots = rec.get("screenshots")
        if found and not (isinstance(shots, list) and shots):
            missing.append("screenshots: at least one screenshot path")
        for s in shots if isinstance(shots, list) else []:
            _safe_stage_file(root, str(s), "screenshots", missing)
    steps = rec.get("deploy_steps")
    if found and not (isinstance(steps, list) and steps):
        missing.append("deploy_steps: at least one deployment step")
    for s in steps if isinstance(steps, list) else []:
        if not (isinstance(s, dict) and s.get("done") is True):
            missing.append(f"deploy_steps: unchecked step {s.get('step') if isinstance(s, dict) else s}")
    fmt = ACCEPTANCE_STATES_FORMAT if mode == "states" else ACCEPTANCE_FORMAT
    return {"name": "user_visible_acceptance", "pass": not missing, "record": str(path), "mode": mode,
            "missing": missing, "ignored_states_blocks": ignored_states, "notes": notes,
            "hint": [*missing, f"record: {path} (screenshot paths are relative to its folder)", f"format: {fmt}"]}


def parse_scope_acks(raw: list[str] | None) -> dict[str, str]:
    acks: dict[str, str] = {}
    for item in raw or []:
        path, sep, reason = item.partition("=")
        if not sep or not path.strip() or not reason.strip():
            raise ValueError(f"--owner-ack must be '<path>=<reason>', got {item!r}")
        acks[path.strip()] = reason.strip()
    return acks


INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")


def unquoted(text: str) -> str:
    """Drop inline code that quotes a placeholder inside other text, e.g. the rule `exit=<結束碼>`.

    A span holding nothing but a placeholder (`<SHA>`) is still an unfilled slot, so it stays.
    """
    return INLINE_CODE_RE.sub(lambda m: m.group(0) if PLACEHOLDER_RE.fullmatch(m.group(1).strip()) else "", text)


def log_round(name: str) -> int:
    m = ROUND_LOG_RE.match(name)
    return int(m.group(1)) if m else 1


def check_marker_text(text: str, expected_marker: str | None) -> tuple[bool, str | None]:
    if not expected_marker:
        return True, None
    markers = [m.strip() for m in expected_marker.split("|") if m.strip()]
    for ln in reversed([ln.strip() for ln in text.splitlines() if ln.strip()][-20:]):
        if ln in markers:
            return True, ln
    return False, None


def check_round_logs(logs_dir: Path, rnd: int, *, require_present: bool) -> dict[str, Any]:
    """Validate this round's .log files; when require_present is False, an empty log set passes."""
    all_logs = sorted(logs_dir.glob("*.log")) if logs_dir.exists() else []
    log_files = [lf for lf in all_logs if log_round(lf.name) == rnd]
    other_rounds = [lf.name for lf in all_logs if log_round(lf.name) != rnd]
    if not log_files and require_present:
        return {"name": "logs_present", "pass": False, "logs_dir": str(logs_dir), "round": rnd,
                "expected": "*.log (no r<n>_ prefix)" if rnd == 1 else f"r{rnd}_*.log",
                "other_rounds": other_rounds}
    bad, checked = [], []
    for lf in log_files:
        lines = [ln.strip() for ln in lf.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        last = lines[-1] if lines else ""
        m = re.fullmatch(r"exit=(-?\d+)", last)
        is_mut = "mutation" in lf.name.lower()
        if not m:
            bad.append({"file": str(lf), "reason": "missing final exit=<code> line", "last_line": last})
            continue
        code = int(m.group(1))
        good = (code != 0) if is_mut else (code == 0)
        checked.append({"file": lf.name, "exit_code": code, "is_mutation": is_mut, "pass": good})
        if not good:
            bad.append({"file": str(lf), "exit_code": code, "is_mutation": is_mut})
    return {"name": "logs_exit_codes", "pass": not bad, "round": rnd, "checked": checked, "failures": bad,
            "other_rounds": other_rounds}


def local_done_check(repo: Repo, worker: dict[str, Any], text: str, report_file: Path | None) -> list[dict[str, Any]]:
    """Pre-flight checks run locally when a worker posts --kind done (zero Coordinator round-trips on format defects)."""
    checks: list[dict[str, Any]] = []
    marker = worker.get("expected_marker")
    if marker:
        target_path = report_file or (Path(worker["report_path"]) if worker.get("report_path") else None)
        if report_file is not None or (target_path is not None and target_path.is_file()):
            assert target_path is not None
            ok, matched = check_report_marker(target_path, marker)
            checks.append({"name": "report_marker", "pass": ok, "report": str(target_path), "matched": matched})
        else:
            ok, matched = check_marker_text(text, marker)
            checks.append({"name": "report_marker", "pass": ok, "matched": matched})
    hits = sorted(set(PLACEHOLDER_RE.findall(unquoted(text))))
    checks.append({"name": "no_placeholders", "pass": not hits, "hits": hits})
    stage = worker.get("stage")
    if stage and worker.get("kind") != "review":
        rnd = int(worker.get("round", 1))
        logs_check = check_round_logs(repo.stage_dir(stage) / "logs", rnd, require_present=False)
        checks.append(logs_check)
    return checks


def evaluate_ui_reviews(repo: Repo, members: dict[str, Any], stage: str, attempt: int, rnd: int) -> dict[str, Any]:
    """A black-box UI review that failed this round blocks the commit until it is fixed or the Owner rules on it.

    acceptance.json is the Coordinator's own account, so `pass: true` there does not outweigh the reviewer's FAIL.
    """
    posts = [p for p in repo.read_board() if p.get("stage") == stage and int(p.get("attempt", 1)) == attempt]
    failed: list[dict[str, Any]] = []
    for wid, w in sorted((members.get("workers") or {}).items()):
        if not w.get("report_path") or not is_ui_review_worker(w, repo.stage_dir(stage), stage, attempt, rnd):
            continue
        if check_report_marker(Path(w["report_path"]), "VERDICT: PASS|VERDICT: FAIL") != (True, "VERDICT: FAIL"):
            continue
        done = int(w.get("done_seq") or 0)
        if not any(p.get("kind") == "ruling" and p.get("owner_ack") and p["seq"] > done
                   and (wid in (p.get("to") or []) or (done and p.get("reply_to") == done)) for p in posts):
            failed.append({"worker_id": wid, "report": w["report_path"]})
    return {"name": "failed_ui_reviews", "pass": not failed, "unaddressed": failed,
            "hint": [f"{f['worker_id']} failed this round: {f['report']}; fix it with `next-round`, or post the Owner's ruling: "
                     f"`post --as router --to {f['worker_id']} --kind ruling --owner-ack \"<裁定>\"`" for f in failed]}


def archive_logs(sdir: Path) -> str | None:
    """A redo from base starts with empty logs; the failed attempt's logs move to logs-attempt<n>/."""
    logs = sdir / "logs"
    if not logs.is_dir() or not any(logs.iterdir()):
        return None
    n = 1
    while (sdir / f"logs-attempt{n}").exists():
        n += 1
    dest = sdir / f"logs-attempt{n}"
    logs.rename(dest)
    logs.mkdir()
    return str(dest)


def cmd_verify_gate(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    report = Path(args.report).resolve()
    state = repo.load_state()
    phase = stage_phase(repo, state, args.stage)
    if phase in ("none", "archived"):
        print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
        return 1
    if phase == "closed":
        return refuse_closed(args, args.stage)
    try:
        scope_acks = parse_scope_acks(args.owner_ack)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    logs_dir = Path(args.logs_dir).resolve() if args.logs_dir else repo.stage_dir(args.stage) / "logs"
    stage_rec = state["stages"][args.stage]
    cur_rnd = int(stage_rec.get("round", 1))
    if args.commit and args.round is not None and args.round != cur_rnd:
        print(f"Error: --commit proof-gate must run on current round {cur_rnd} (got --round {args.round})", file=sys.stderr)
        return 1
    rnd = args.round or cur_rnd
    attempt = int(stage_rec.get("attempt", 1))
    # Taken before check_scope reads the brief, so a rewrite during the checks shows up as a different hash.
    snapshot = gate_snapshot(stage_rec)
    checks: list[dict[str, Any]] = []
    marker_ok, matched = check_report_marker(report, args.marker)
    checks.append({"name": "report_marker", "pass": marker_ok, "report": str(report), "matched": matched})
    hits = sorted(set(PLACEHOLDER_RE.findall(unquoted(report.read_text(encoding="utf-8", errors="replace"))))) if report.exists() else []
    checks.append({"name": "no_placeholders", "pass": report.exists() and not hits, "hits": hits})
    # Only this round's logs: a failure fixed in a later round must not fail every gate after it.
    # The proofs hold the output of the project's own checks; logs/ is for what the brief asks beyond them.
    proved = bool(read_proofs(proof_dir(repo, args.stage)))
    checks.append(check_round_logs(logs_dir, rnd, require_present=not (args.allow_empty_logs or proved)))
    if args.commit:
        ok = run_cmd(["git", "-C", str(repo.project), "cat-file", "-e", f"{args.commit}^{{commit}}"], timeout=5.0)["ok"]
        checks.append({"name": "commit_exists", "pass": ok, "commit": args.commit})
    probe_ready: dict[str, Any] | None = None
    if args.commit:
        members = repo.load_members()
        sha = resolve_commit(repo, args.commit)
        judged = check_verification(repo, stage_rec, args.stage, args.commit, sha)
        checks.append(judged)
        scope = check_scope(repo, stage_rec, args.commit, scope_acks)
        checks.append(scope)
        checks.append(check_ci(repo, stage_rec, args.commit))
        if stage_rec.get("user_visible"):
            checks.append(check_acceptance(repo, args.stage, args.commit, stage_rec=stage_rec,
                                           members=members, attempt=attempt, rnd=rnd))
            if judged["proof"]:
                write_bundle({**json.loads(Path(judged["proof"]).read_text(encoding="utf-8")), "path": judged["proof"]}, checks[-1])
        checks.append(evaluate_ui_reviews(repo, members, args.stage, attempt, rnd))
        # Last, and only offered when all of the above passes: it must not find what a command finds for nothing.
        if all(c["pass"] for c in checks):
            probe_ready = {"commit": sha, "attempt": attempt, "round": rnd, "proof": judged["proof"]}
        probe = check_probe(repo, stage_rec, members.get("workers") or {}, judged, sha,
                            args.probe_unreproduced, (args.probe_ack or "").strip() or None)
        checks.append(probe)
    all_pass = all(c["pass"] for c in checks)
    # Only a gate with --commit is recorded: stage-close accepts nothing else, so a gate without one never replaces it.
    if args.commit:
        with repo.lock():
            state = repo.load_state()
            # Re-checked under the lock: the stage may have been closed or archived while the checks ran.
            phase = stage_phase(repo, state, args.stage)
            if phase in ("none", "archived"):
                print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
                return 1
            if phase == "closed":
                return refuse_closed(args, args.stage)
            now_rec = state["stages"][args.stage]
            if reap_stale_reservations(now_rec):
                repo.save_state(state)
            # A mark-user-visible, reset-stage, stage-new --force or dispatch while the checks ran makes this result stale.
            if gate_snapshot(now_rec) != snapshot or bool(now_rec.get("pending_dispatches")):
                all_pass = False
                checks.append({"name": "stage_unchanged", "pass": False,
                               "hint": ["user_visible, attempt, base, brief or dispatch state changed (or a dispatch is in-flight) "
                                        "while the gate ran; result not recorded, rerun proof-gate"]})
            else:
                now_rec["last_gate"] = {
                    "pass": all_pass, "round": rnd, "attempt": attempt, "report": str(report), "at": iso_str(utc_now()),
                    "commit": args.commit, "risk_tier": judged.get("risk_tier"), "tamper_flags": judged.get("tamper_flags"),
                    **({"scope_owner_acks": scope["owner_acks"]} if scope.get("owner_acks") else {}),
                    **({"probe_owner_ack": probe["owner_ack"]} if probe.get("owner_ack") else {}),
                    **({"probe_unreproduced": probe["unreproduced"]} if probe.get("unreproduced") else {})}
                now_rec.pop("probe_ready", None)
                if probe_ready:
                    now_rec["probe_ready"] = probe_ready
                repo.save_state(state)
    lines = [f"Proof-gate for stage '{args.stage}' round {rnd}: {'PASS' if all_pass else 'FAIL'}"]
    for c in checks:
        lines.append(f"  - {c['name']}: {'ok' if c['pass'] else 'FAIL'}")
        lines += [f"      {h}" for h in (c.get("hint") or []) if not c["pass"]]
        lines += [f"      {n}" for n in c.get("notes") or []]
        lines += [f"      owner-ack {f}: {r}" for f, r in (c.get("owner_acks") or {}).items()]
    return emit(args, {"pass": all_pass, "stage": args.stage, "round": rnd, "attempt": attempt, "checks": checks}, lines,
                exit_code=0 if all_pass else 1)


def cmd_next_round(args: argparse.Namespace) -> int:
    """Open the next fix round; post the ruling to the board and refuse past max_review_rounds."""
    repo = Repo(args.project)
    cap = int(repo.load_config().get("max_review_rounds", DEFAULT_MAX_REVIEW_ROUNDS))
    ruling = Path(args.ruling).resolve()
    if not ruling.is_file():
        print(f"Error: ruling file does not exist: {ruling}", file=sys.stderr)
        return 1
    raw_ack = getattr(args, "owner_ack", None)
    owner_ack = raw_ack.strip() if isinstance(raw_ack, str) else None
    if raw_ack is not None and not owner_ack:
        print("Error: --owner-ack must be non-empty", file=sys.stderr)
        return 1
    now_iso = iso_str(utc_now())
    with repo.lock():
        state = repo.load_state()
        stage = (state.get("stages") or {}).get(args.stage)
        if not stage:
            print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
            return 1
        if stage_phase(repo, state, args.stage) == "closed":
            return refuse_closed(args, args.stage)
        if reap_stale_reservations(stage):
            repo.save_state(state)
        if stage.get("pending_dispatches"):
            return emit(
                args,
                {"ok": False, "error_code": "DISPATCH_IN_FLIGHT", "stage": args.stage,
                 "pending_dispatches": sorted(stage["pending_dispatches"])},
                [f"Error [DISPATCH_IN_FLIGHT]: stage '{args.stage}' has active dispatch reservation(s); wait before next-round."],
                exit_code=1,
            )
        if str(stage.get("status", "")).startswith("halted"):
            return emit(args, {"ok": False, "error_code": "STAGE_HALTED", "halt": stage.get("halt")},
                        [f"Error: stage '{args.stage}' is halted; Owner must rule via `reset-stage --owner-ack`."], exit_code=1)
        cur = int(stage.get("round", 1))
        attempt = int(stage.get("attempt", 1))
        history = stage.setdefault("round_history", [])
        if owner_ack and cur < cap:
            print(f"Error: stage '{args.stage}' is at round {cur}/{cap} (not at round limit); omit --owner-ack.",
                  file=sys.stderr)
            return 1
        exception_record: dict[str, Any] | None = None
        if cur >= cap:
            used_acks = {
                h.get("owner_ack") for h in history
                if int(h.get("attempt", 1)) == attempt and h.get("owner_ack")
            }
            if not owner_ack or owner_ack in used_acks:
                if stage.get("status") != ROUND_LIMIT_STATUS:
                    stage["status"] = ROUND_LIMIT_STATUS
                    history.append({"at": now_iso, "event": "round_limit", "round": cur, "attempt": attempt, "ruling": str(ruling)})
                    repo.save_state(state)
                if owner_ack in used_acks:
                    msg = (f"ROUND LIMIT: --owner-ack {owner_ack!r} was already used in attempt {attempt}; "
                           f"a fresh Owner ruling is required to open round {cur + 1}.")
                else:
                    msg = (f"ROUND LIMIT: round {cur}/{cap} did not pass; do not open round {cur + 1}. Find the brief gap "
                           "across the reports, then `reset-stage --reason \"<gap>\"` and redo from base "
                           "(or ask the Owner for a single-round exception via `next-round --owner-ack \"<reason>\"`).")
                return emit(args, {"ok": False, "error_code": "ROUND_LIMIT", "round": cur, "cap": cap,
                                   "attempt": attempt, "round_history": history}, [msg], exit_code=2)
            exception_record = {
                "stage": args.stage,
                "attempt": attempt,
                "from_round": cur,
                "target_round": cur + 1,
                "owner_ack": owner_ack,
            }
            stage.update(round=cur + 1, status=f"round:{cur + 1}")
            stage.pop("dispatch_counts", None)
            history.append({
                "at": now_iso,
                "event": "owner_ack_next_round",
                "stage": args.stage,
                "from_round": cur,
                "round": cur + 1,
                "target_round": cur + 1,
                "attempt": attempt,
                "ruling": str(ruling),
                "owner_ack": owner_ack,
            })
        else:
            stage.update(round=cur + 1, status=f"round:{cur + 1}")
            stage.pop("dispatch_counts", None)
            history.append({"at": now_iso, "event": "next_round", "round": cur + 1, "attempt": attempt, "ruling": str(ruling)})
        repo.save_state(state)
        members = repo.load_members()
        active_stage_workers = sorted(
            wid for wid, w in (members.get("workers") or {}).items()
            if w.get("stage") == args.stage and w.get("status") == "active"
        )
    ruling_text = ruling.read_text(encoding="utf-8", errors="replace").strip() or f"Ruling round {cur}: {ruling}"
    ruling_res = post_message(
        repo, ROUTER, active_stage_workers, "ruling", ruling_text,
        stage=args.stage, owner_ack=owner_ack, extra={"file": str(ruling), "round": cur}, push=bool(active_stage_workers),
    )
    n = cur + 1
    rseq = ruling_res["post"]["seq"]
    payload: dict[str, Any] = {"ok": True, "stage": args.stage, "round": n, "cap": cap, "attempt": attempt,
                               "ruling_post_seq": rseq, "round_history": history}
    summary = [f"Stage '{args.stage}' round {n}/{cap}: write brief_r{n}.md; its logs go to logs/r{n}_*.log."]
    if exception_record:
        payload["owner_ack"] = owner_ack
        payload["rule_exception"] = exception_record
        summary.insert(0, f"Single-round Owner exception granted for stage '{args.stage}' attempt {attempt} "
                          f"(round {cur} -> {n}): {owner_ack}")
    summary.extend([
        FIX_ROUND_SCOPE_RULE,
        f"Ruling posted as #{rseq} (pushed to active stage workers: {', '.join(active_stage_workers) or 'none'})."])
    return emit(args, payload, summary)


def restart_contract(stage: dict[str, Any]) -> None:
    """A redo revises the brief, so its contract is open again. `probes` stays: redoing must not buy more checks."""
    for key in ("dispatch_counts", "contract_sha256", "probe_ready"):
        stage.pop(key, None)


def cmd_reset_stage(args: argparse.Namespace) -> int:
    """Count a from-base redo of a stage; halt instead of redoing once the cap is hit."""
    repo = Repo(args.project)
    cap = int(repo.load_config().get("max_stage_resets", DEFAULT_MAX_STAGE_RESETS))
    now_iso = iso_str(utc_now())
    with repo.lock():
        state = repo.load_state()
        stage = (state.get("stages") or {}).get(args.stage)
        if not stage:
            print(f"Error: stage '{args.stage}' not found", file=sys.stderr)
            return 1
        if stage_phase(repo, state, args.stage) == "closed":
            return refuse_closed(args, args.stage)
        if reap_stale_reservations(stage):
            repo.save_state(state)
        if stage.get("pending_dispatches"):
            return emit(
                args,
                {"ok": False, "error_code": "DISPATCH_IN_FLIGHT", "stage": args.stage,
                 "pending_dispatches": sorted(stage["pending_dispatches"])},
                [f"Error [DISPATCH_IN_FLIGHT]: stage '{args.stage}' has active dispatch reservation(s); wait before reset-stage."],
                exit_code=1,
            )
        history = stage.setdefault("reset_history", [])
        halted = str(stage.get("status", "")).startswith("halted")
        next_attempt = int(stage.get("attempt", 1)) + 1
        if args.owner_ack:
            if not halted:
                print(f"Error: stage '{args.stage}' is not halted", file=sys.stderr)
                return 1
            stage.update(reset_count=0, status="briefing", round=1, attempt=next_attempt)
            stage.pop("halt", None)
            restart_contract(stage)
            archived = archive_logs(repo.stage_dir(args.stage))
            history.append({"at": now_iso, "event": "owner_ack", "attempt": next_attempt, "note": args.owner_ack, "archived_logs": archived})
            repo.save_state(state)
            return emit(args, {"ok": True, "stage": args.stage, "resumed": True, "attempt": next_attempt, "archived_logs": archived},
                        [f"Stage '{args.stage}' resumed by Owner ruling; reset budget restored to {cap}."])
        if halted:
            return emit(args, {"ok": False, "error_code": "STAGE_HALTED", "halt": stage.get("halt")},
                        [f"Error: stage '{args.stage}' already halted."], exit_code=1)
        if not args.reason:
            print("Error: --reason is required (the structural brief gap behind the round-3 failure)", file=sys.stderr)
            return 1
        count = int(stage.get("reset_count", 0))
        if count >= cap:
            stage["status"] = "halted:owner_required"
            stage["halt"] = {"at": now_iso, "reset_count": count, "cap": cap, "last_reason": args.reason}
            history.append({"at": now_iso, "event": "halt", "note": args.reason})
            repo.save_state(state)
            return emit(args, {"ok": False, "error_code": "STAGE_HALTED", "halt": stage["halt"], "reset_history": history},
                        [f"HALT: stage '{args.stage}' already reset {count}/{cap} times; escalate to Owner, "
                         "then resume via `reset-stage --owner-ack \"<ruling>\"`."], exit_code=2)
        stage.update(reset_count=count + 1, round=1, attempt=next_attempt, status="briefing")
        restart_contract(stage)
        archived = archive_logs(repo.stage_dir(args.stage))
        history.append({"at": now_iso, "event": "reset", "attempt": next_attempt, "note": args.reason, "archived_logs": archived})
        repo.save_state(state)
    return emit(args, {"ok": True, "stage": args.stage, "reset_count": count + 1, "cap": cap, "attempt": next_attempt,
                       "reset_history": history, "archived_logs": archived},
                [f"Stage '{args.stage}' reset {count + 1}/{cap}; revise brief, drop old branch/worktree, redispatch."])


def gate_closable(rec: dict[str, Any]) -> bool:
    """The last proof-gate --commit passed for the stage's current round and attempt."""
    g = rec.get("last_gate") or {}
    return (bool(g.get("pass")) and bool(g.get("commit")) and g.get("round") == int(rec.get("round", 1))
            and g.get("attempt") == int(rec.get("attempt", 1)))


def stopped_status(rec: dict[str, Any]) -> str | None:
    st = str(rec.get("status", ""))
    return st if st.startswith("halted") or st == ROUND_LIMIT_STATUS else None


def display_status(rec: dict[str, Any], stage_workers: list[dict[str, Any]]) -> str:
    """Derived on read: the stored status has no end value, so `running:<role>` would stay forever."""
    stopped = stopped_status(rec)
    if stopped:
        return stopped
    if any(w.get("status") in ("active", "ready") for w in stage_workers):
        return "running"
    return "closable" if gate_closable(rec) else "idle"


def workdirs_in_use_elsewhere(state: dict[str, Any], stage: str, other_workers: dict[str, Any]) -> set[Path]:
    """Workdirs other stages still need. An open stage between rounds has only closed workers, so status alone is not enough."""
    open_elsewhere = {s: r for s, r in (state.get("stages") or {}).items() if s != stage and not r.get("closed")}
    users = [w for w in other_workers.values()
             if w.get("status") in ("active", "ready") or w.get("stage") in open_elsewhere]
    users += [p for r in open_elsewhere.values() for p in (r.get("pending_dispatches") or {}).values()]
    return {Path(u["workdir"]).resolve() for u in users if u.get("workdir")}


def stage_linked_worktrees(repo: Repo, stage_workers: dict[str, Any], in_use_elsewhere: set[Path]) -> list[Path]:
    """Unique linked git worktrees belonging exclusively to this stage (excludes repo.project and non-worktrees)."""
    seen: set[Path] = set()
    out: list[Path] = []
    for w in stage_workers.values():
        raw = w.get("workdir")
        if not raw:
            continue
        wd = Path(raw).resolve()
        # A linked git worktree has a `.git` file (not a directory); standalone repos and temp mocks are skipped.
        if wd == repo.project or wd in seen or wd in in_use_elsewhere or not (wd / ".git").is_file():
            continue
        seen.add(wd)
        out.append(wd)
    return out


def _worktree_branches(project: Path) -> dict[Path, str | None]:
    """Map resolved git worktree paths to their checked-out branch ref (or None if detached)."""
    res = run_cmd(["git", "-C", str(project), "worktree", "list", "--porcelain"], timeout=10.0)
    if not res["ok"]:
        return {}
    out: dict[Path, str | None] = {}
    cur_path: Path | None = None
    cur_branch: str | None = None
    for line in res["stdout"].splitlines() + [""]:
        if not line.strip():
            if cur_path is not None:
                out[cur_path] = cur_branch
            cur_path, cur_branch = None, None
        elif line.startswith("worktree "):
            cur_path = Path(line[len("worktree "):].strip()).resolve()
        elif line.startswith("branch "):
            cur_branch = line[len("branch "):].strip()
    return out


def dirty_worktrees(worktrees: list[Path]) -> list[str]:
    dirty: list[str] = []
    for wd in worktrees:
        res = run_cmd(["git", "-C", str(wd), "status", "--porcelain"], timeout=10.0)
        if not res["ok"] or res["stdout"].strip():
            dirty.append(str(wd))
    return dirty


def set_aside(wd: Path, force: bool) -> Path:
    """Take a worktree out of use with one rename, so afterwards it is either gone or whole. Returns where its files are now.

    `git worktree remove` deletes file by file: with a large tree it runs into a time limit, or meets a file in use, and leaves half.
    What it refuses, this refuses too.
    """
    found = run_cmd(["git", "-C", str(wd), "rev-parse", "--absolute-git-dir"], timeout=10.0)
    if found["ok"] and (Path(found["stdout"].strip()) / "locked").exists():
        raise OSError("the worktree is locked (`git worktree unlock`)")
    if not force and dirty_worktrees([wd]):
        raise OSError("it has changes that are not committed")
    aside = wd.with_name(f"{wd.name}.removed-{uuid.uuid4().hex[:12]}")  # a name nobody else comes to use: it is deleted by name later
    wd.rename(aside)
    return aside


def delete_aside(aside: Path, project: Path) -> str | None:
    """Delete what `set_aside` put away; returns what went wrong. It may take minutes, so call it without the store's lock."""
    def writable(func: Any, path: str, _: Any) -> None:
        os.chmod(path, stat.S_IWRITE)  # Windows deletes no read-only file, and package caches are full of them
        func(path)

    target = Path("\\\\?\\" + str(aside)) if sys.platform == "win32" else aside  # deep trees pass the 260 characters Windows allows
    try:
        shutil.rmtree(target, **({"onexc": writable} if sys.version_info >= (3, 12) else {"onerror": writable}))
    except OSError as exc:
        return f"{aside} could not be deleted ({exc}); nothing uses it, and running stage-close again retries"
    if aside.parent == project / ".worktree" and not any(aside.parent.iterdir()):
        with contextlib.suppress(OSError):
            aside.parent.rmdir()
    return None


def delete_leftovers(project: Path, rec: dict[str, Any], record: Path) -> list[str]:
    """Delete what the close put aside, each folder once: after that `record` no longer names it, and what is there then is not ours."""
    problems = []
    for entry in (rec.get("closed") or {}).get("worktrees_removed") or []:
        if not entry.get("aside"):
            continue
        aside = Path(entry["aside"])
        if aside.exists() and (problem := delete_aside(aside, project)):
            problems.append(problem)
            continue
        entry["was_at"] = entry.pop("aside")
        atomic_write_json(record, rec)
    return problems


def measure(repo: Repo, rec: dict[str, Any], adir: Path) -> list[str]:
    try:
        line = record_merge(repo, rec, adir)
    except Exception as exc:  # noqa: BLE001 - a measurement must never keep a finished stage open
        line = f"metrics: not written ({exc}); rerun stage-close to try again"
    return [line] if line else []


def cmd_stage_close(args: argparse.Namespace) -> int:
    """Decide the close with one state write, then tidy the stage into archive/<s>/; board.jsonl stays whole."""
    repo = Repo(args.project)
    stage, adir = args.stage, repo.archive_dir(args.stage)
    raw_ack = getattr(args, "owner_ack", None)
    owner_ack = raw_ack.strip() if isinstance(raw_ack, str) else None
    if raw_ack is not None and not owner_ack:
        print("Error: --owner-ack must be non-empty", file=sys.stderr)
        return 1
    keep_wt = bool(getattr(args, "keep_worktree", False))
    force_wt = bool(getattr(args, "force_remove_worktree", False))
    notes: list[str] = []
    removed_worktrees: list[dict[str, Any]] = []
    if stage_phase(repo, repo.load_state(), stage) == "archived":
        # A rerun is how a line that could not be written at the close gets its second chance.
        rec = read_json(adir / "stage.json", {})
        return emit(args, {"ok": True, "stage": stage, "already_archived": True, "archive": str(adir)},
                    [f"Stage '{stage}' is already archived at {adir}.", *delete_leftovers(repo.project, rec, adir / "stage.json"), *measure(repo, rec, adir)])
    with repo.lock():
        state = repo.load_state()
        phase = stage_phase(repo, state, stage)
        if phase in ("none", "archived"):  # archived: another stage-close finished since the check above
            print(f"Error: stage '{stage}' {'is already archived' if phase == 'archived' else 'not found'}", file=sys.stderr)
            return 0 if phase == "archived" else 1
        rec = state["stages"][stage]
        members = repo.load_members()
        workers = members.setdefault("workers", {})
        in_use_elsewhere = workdirs_in_use_elsewhere(
            state, stage, {wid: w for wid, w in workers.items() if w.get("stage") != stage})
        if phase == "open":
            reaped_notes = reap_stale_reservations(rec)
            if reaped_notes:
                notes.extend(reaped_notes)
                repo.save_state(state)
            mine = {wid: w for wid, w in workers.items() if w.get("stage") == stage}
            live = sorted(wid for wid, w in mine.items() if w.get("status") in ("active", "ready"))
            pending_dispatches = sorted((rec.get("pending_dispatches") or {}).keys())
            stopped = stopped_status(rec)
            reasons = []
            if live:
                reasons.append(f"workers still active/ready: {', '.join(live)} (run `close-worker` first)")
            if pending_dispatches:
                reasons.append(f"dispatch(es) currently in-flight: {', '.join(pending_dispatches)} (wait for dispatch to finish)")
            if stopped:
                if not owner_ack:
                    reasons.append(f"stage is {stopped}; closing a stopped stage requires --owner-ack \"<裁定>\"")
            elif not (gate_closable(rec) or owner_ack):
                reasons.append("no passing `proof-gate --commit <merge commit>` for the current round and attempt "
                               "(a gate without --commit does not count); run it, or close with --owner-ack \"<裁定>\"")
            stage_wts = stage_linked_worktrees(repo, mine, in_use_elsewhere)
            dirty_wts = dirty_worktrees(stage_wts) if (not keep_wt and not force_wt and stage_wts) else []
            if dirty_wts:
                reasons.append("dirty worktree(s) have uncommitted changes: " + ", ".join(dirty_wts)
                               + " (commit first, or pass --force-remove-worktree / --keep-worktree)")
            if reasons:
                err_code = "WORKTREE_DIRTY" if (dirty_wts and len(reasons) == 1) else "STAGE_NOT_CLOSABLE"
                return emit(args, {"ok": False, "error_code": err_code, "stage": stage, "reasons": reasons,
                                   "live_workers": live, "pending_dispatches": pending_dispatches,
                                   "dirty_worktrees": dirty_wts},
                            [f"Error: stage '{stage}' cannot be closed:", *[f"  - {r}" for r in reasons]], exit_code=1)
            # The decision is this one state write; every writer reads state under the lock, so none slips past it.
            # All workers are closed, so their records are final.
            wt_branches = _worktree_branches(repo.project) if stage_wts else {}
            rec["closed"] = {
                "at": iso_str(utc_now()),
                "owner_ack": owner_ack,
                "workers": mine,
                "worktrees_pending": [{"path": str(wd), "branch": wt_branches.get(wd)} for wd in stage_wts],
            }
            if state.get("active_stage") == stage:
                state["active_stage"] = None
            repo.save_state(state)
        elif owner_ack:
            notes.append(f"already closed with owner_ack={rec['closed'].get('owner_ack')!r}; --owner-ack ignored")
        # Tidy: no writer touches a closed stage, so each step is derived from what exists and a rerun converges.
        if not keep_wt:
            closed_workers = rec["closed"].get("workers") or {}
            raw_pending = rec["closed"].get("worktrees_pending")
            if raw_pending is not None:
                candidate_entries: list[tuple[Path, str | None]] = [
                    (Path(item["path"]).resolve(), item.get("branch")) if isinstance(item, dict)
                    else (Path(item).resolve(), None)
                    for item in raw_pending
                ]
            else:
                candidate_entries = [(wd, None) for wd in stage_linked_worktrees(repo, closed_workers, in_use_elsewhere)]
            wt_branches_now = _worktree_branches(repo.project) if candidate_entries else {}
            owned_by_stage = {
                Path(w["workdir"]).resolve()
                for w in closed_workers.values()
                if w.get("workdir")
            }
            failed_worktrees: list[dict[str, Any]] = []
            attempted = False
            for wd, expected_branch in candidate_entries:
                if not wd.exists():
                    continue
                branch_mismatch = (
                    expected_branch is not None
                    and wd in wt_branches_now
                    and wt_branches_now[wd] != expected_branch
                )
                if (wd == repo.project or wd not in owned_by_stage or wd in in_use_elsewhere
                        or not (wd / ".git").is_file() or branch_mismatch):
                    reason = (f"branch changed ({wt_branches_now.get(wd)!r} != {expected_branch!r})"
                              if branch_mismatch else f"no longer a linked worktree owned exclusively by stage '{stage}'")
                    notes.append(f"skipped worktree {wd}: {reason}")
                    continue
                attempted = True
                try:
                    removed_worktrees.append({"path": str(wd), "ok": True, "stderr": "", "aside": str(set_aside(wd, force_wt))})
                except OSError as exc:
                    removed_worktrees.append({"path": str(wd), "ok": False, "stderr": str(exc)})
                    failed_worktrees.append({"path": str(wd), "branch": expected_branch})
                    notes.append(f"worktree remove failed for {wd}: {exc}")
            if attempted:
                run_cmd(["git", "-C", str(repo.project), "worktree", "prune"], timeout=15.0)
            if removed_worktrees:
                merged_by_path: dict[str, dict[str, Any]] = {}
                for entry in [*(rec["closed"].get("worktrees_removed") or []), *removed_worktrees]:
                    merged_by_path[entry["path"]] = entry
                rec["closed"]["worktrees_removed"] = list(merged_by_path.values())
                repo.save_state(state)  # where the files are now must outlive a stop before they are deleted
            if failed_worktrees:
                rec["closed"]["worktrees_pending"] = failed_worktrees
                repo.save_state(state)
                summary = [f"Error: stage '{stage}' remains closed (tidied=false); failed to remove {len(failed_worktrees)} worktree(s)."]
                summary.extend(notes)
                summary.append(f"Resolve the lock/error and rerun `stage-close --stage {stage}` to finish archiving.")
                return emit(args, {"ok": False, "error_code": "WORKTREE_REMOVE_FAILED", "stage": stage, "tidied": False,
                                   "remaining_worktrees": [f["path"] for f in failed_worktrees],
                                   "worktrees_removed": rec["closed"].get("worktrees_removed", []),
                                   "notes": notes}, summary, exit_code=1)
            rec["closed"].pop("worktrees_pending", None)
        else:
            raw_kept = rec["closed"].pop("worktrees_pending", None) or []
            kept_paths = [
                item["path"] if isinstance(item, dict) else str(item)
                for item in raw_kept
            ]
            if kept_paths:
                rec["closed"]["worktrees_kept"] = kept_paths
        gone = [wid for wid, w in workers.items() if w.get("stage") == stage]
        if gone:
            for wid in gone:
                del workers[wid]
            repo.save_members(members)
        if repo.stage_dir(stage).exists():
            adir.mkdir(parents=True, exist_ok=True)
            # Windows refuses to rename onto an existing directory, even the empty one left after clearing it.
            if (adir / "files").is_dir() and not any((adir / "files").iterdir()):
                (adir / "files").rmdir()
            repo.stage_dir(stage).rename(adir / "files")
        # Written before the entry goes, so the name always stays taken.
        atomic_write_json(adir / "stage.json", rec)
        del state["stages"][stage]
        repo.save_state(state)
    notes.extend(delete_leftovers(repo.project, rec, adir / "stage.json"))
    notes.extend(measure(repo, rec, adir))
    closed = rec["closed"]
    all_removed = closed.get("worktrees_removed") or removed_worktrees
    summary = [f"Stage '{stage}' archived to {adir} ({len(closed['workers'])} worker record(s))."]
    if all_removed:
        ok_n = sum(1 for r in all_removed if r["ok"])
        summary.append(f"Removed {ok_n}/{len(all_removed)} worktree(s).")
    summary.extend(notes)
    return emit(args, {"ok": True, "stage": stage, "archive": str(adir), "workers": sorted(closed["workers"]),
                       "owner_ack": closed.get("owner_ack"), "worktrees_removed": all_removed, "notes": notes},
                summary)
