"""Member-facing subcommands: init, dispatch, post, read, board, set-role, close-worker."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

from .adaptors import ADAPTORS, LaunchRequest, get_adaptor
from .ade import detect_router, ensure_watcher, is_router_live, same_router
from .board import (EscalationRequiredError, evaluate_objections, evaluate_ruling_acks, orca_sessions, post_message,
                    stage_rulings, worker_instructions)
from .constants import (DEFAULT_KINDS, DEFAULT_MAX_DISPATCHES_PER_ROUND, DEFAULT_MAX_REVIEW_ROUNDS,
                        DEFAULT_MAX_STAGE_RESETS, DEFAULT_WATCHDOG, ROLE_NAME_RE, ROUND_LIMIT_STATUS, ROUTER)
from .hooks import write_claude_settings
from .preflight import dispatch_blocker
from .stage import (display_status, is_ui_review_worker, local_done_check, reap_stale_reservations,
                    workdirs_in_use_elsewhere)
from .store import (Repo, atomic_write_json, default_worktree_path, emit, ensure_home_ignored,
                    ensure_project_worktree_excluded, foreign_repo, hc_name, iso_str, read_json, refuse_closed, run_cmd,
                    stage_phase, utc_now, worker_dirs)


def cmd_init(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    ignore = ensure_home_ignored(repo.home)
    if repo.config.exists():
        cfg = repo.load_config()
        config_status = "existing"
    elif not args.use_defaults:
        # The script cannot ask a person: hand the defaults to the Coordinator, which asks the Owner and reruns.
        payload = {"initialized": False, "error_code": "CONFIG_MISSING", "config_path": str(repo.config),
                   "defaults_preview": {"kinds": DEFAULT_KINDS, "max_review_rounds": DEFAULT_MAX_REVIEW_ROUNDS,
                                        "max_stage_resets": DEFAULT_MAX_STAGE_RESETS,
                                        "max_dispatches_per_round": DEFAULT_MAX_DISPATCHES_PER_ROUND}}
        return emit(args, payload, [f"No config at {repo.config}. Ask the Owner to confirm the write/review kind defaults (ade/cli/model/effort), "
                                    "or rerun with --use-defaults; roles are created per task with `set-role`."], exit_code=3)
    else:
        cfg = {"version": 3, "repo_key": repo.key, "project_root": str(repo.project), "max_review_rounds": DEFAULT_MAX_REVIEW_ROUNDS,
               "max_stage_resets": DEFAULT_MAX_STAGE_RESETS, "max_dispatches_per_round": DEFAULT_MAX_DISPATCHES_PER_ROUND,
               "herdr_space": "router", "watchdog": dict(DEFAULT_WATCHDOG), "kinds": json.loads(json.dumps(DEFAULT_KINDS))}
        config_status = "created_defaults"
    with repo.lock():
        if config_status == "created_defaults":
            atomic_write_json(repo.config, cfg)
        cfg = repo.load_config()
        legacy_moved: list[str] = []
        if "roles" in cfg:
            # Roles now live per stage. The old project-wide ones are archived before the config drops them,
            # and a rerun never overwrites a role already archived.
            legacy = repo.archive / "_legacy-roles.json"
            atomic_write_json(legacy, {**cfg["roles"], **read_json(legacy, {})})
            legacy_moved = sorted(cfg.pop("roles"))
            atomic_write_json(repo.config, cfg)
        members = repo.load_members()
        state = repo.load_state()
        old_router = members.get("router") or {}
        detected = detect_router()
        has_open_stage = any(not rec.get("closed") for rec in (state.get("stages") or {}).values())
        old_ade, old_ref = old_router.get("ade"), old_router.get("ref")
        # A Coordinator without a terminal cannot be asked whether it still runs, so its open stages count as a yes.
        if (old_ade and not same_router(old_router, detected) and not getattr(args, "takeover", False)
                and (has_open_stage if old_ade == "none" else is_router_live(old_ade, old_ref))):
            payload = {
                "initialized": False,
                "error_code": "ROUTER_CONFLICT",
                "existing_router": old_router,
                "detected_router": detected,
            }
            return emit(args, payload, [
                f"Error [ROUTER_CONFLICT]: '{repo.key}' already has a Coordinator at {old_ade}:{old_ref or old_router.get('session')} "
                f"(attached_at={old_router.get('attached_at')}).",
                "Ask the Owner; re-run with --takeover only to replace it.",
            ], exit_code=2)
        # Re-running init re-attaches the Coordinator: its terminal id changes after a restart.
        router = {**(old_router or {"last_read_seq": 0, "last_notified_seq": 0, "last_alerted_seq": 0}),
                  **detected, "attached_at": iso_str(utc_now())}
        if any(old_router.get(k) != detected.get(k) for k in ("ade", "ref", "session")):
            # Notices went to the previous Coordinator; what it left unread has to be announced again.
            router["last_notified_seq"] = int(router.get("last_read_seq", 0))
        members["router"] = router
        repo.save_members(members)
        if not repo.state.exists():
            repo.save_state(repo.load_state())
        state = repo.load_state()
    repo.stages.mkdir(parents=True, exist_ok=True)
    unpinned = sorted(f"{s}/{r}" for s, rec in (state.get("stages") or {}).items() for r, v in (rec.get("roles") or {}).items()
                      if v.get("ade") in ADAPTORS and ADAPTORS[v["ade"]].needs_pinned_model
                      and not (v.get("model") and v.get("effort")))
    tools = {k: v for k, v in {**{n: a.bin() for n, a in ADAPTORS.items() if a.bin()}, "claude": shutil.which("claude"),
                               "codex": shutil.which("codex"), "agy": shutil.which("agy"),
                               "python3": shutil.which("python3"), "uv": shutil.which("uv")}.items()}
    payload = {"initialized": True, "config_status": config_status, "repo_key": repo.key, "dir": str(repo.dir),
               "router": router, "gitignore": ignore, "unpinned_roles": unpinned, "legacy_roles_moved": legacy_moved,
               "detected_tools": tools, "config": cfg}
    summary = [f"superagent '{repo.key}': config {config_status} at {repo.dir}",
               f"Coordinator endpoint: ade={router['ade']} ref={router.get('ref')}"
               + (" (no push: schedule `watch` and run `read --as router` yourself)" if router["ade"] == "none" else "")]
    if ignore.get("added"):
        summary.append(f"Added .superagent/ to {ignore['gitignore']}")
    if legacy_moved:
        summary.append(f"Moved config.roles to {repo.archive / '_legacy-roles.json'}: {', '.join(legacy_moved)}")
    if unpinned:
        summary.append(f"Unpinned roles (stage/role; need model+effort via set-role): {', '.join(unpinned)}")
    return emit(args, payload, summary)



AUTO_REVIEW_TAG_RE = re.compile(
    r"^<!-- superagent-auto-review attempt=(\d+)(?: round=(\d+))? base=([^\s>]+) -->"
)


def _default_branch_ref(project: Path) -> str | None:
    """Resolve the repository's default branch ref (origin/HEAD, main, or master) if present."""
    sym = run_cmd(["git", "-C", str(project), "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], timeout=5.0)
    if sym["ok"] and sym["stdout"].strip():
        cand = sym["stdout"].strip()
        if run_cmd(["git", "-C", str(project), "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"], timeout=5.0)["ok"]:
            return cand
    for cand in ("main", "master"):
        if run_cmd(["git", "-C", str(project), "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"], timeout=5.0)["ok"]:
            return cand
    return None


def resolve_review_rules_ref(project: Path, base: str) -> tuple[str, str]:
    """Validate `base` and return (ref_to_read, status).

    status is one of: 'base', 'fallback_default', 'no_default_branch'.
    Raises ValueError when `project` is a git repo and `base` is not a valid commit ref.
    Falls back to the default branch when `base` is an unmerged branch (e.g. another Stage branch).
    """
    git_dir = run_cmd(["git", "-C", str(project), "rev-parse", "--git-dir"], timeout=5.0)
    if not git_dir["ok"]:
        return base, "base"
    chk = run_cmd(["git", "-C", str(project), "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"], timeout=5.0)
    if not chk["ok"]:
        raise ValueError(f"invalid base ref '{base}' in {project}; cannot resolve REVIEW.md safely")
    base_sha = chk["stdout"].strip()
    default_ref = _default_branch_ref(project)
    if not default_ref:
        return base, "no_default_branch"
    if base_sha:
        anc = run_cmd(["git", "-C", str(project), "merge-base", "--is-ancestor", base_sha, default_ref], timeout=5.0)
        if not anc["ok"]:
            return default_ref, "fallback_default"
    return base, "base"


def default_review_brief_text(stage: str, stage_rec: dict[str, Any], project: Path) -> str:
    """Standard read-only review brief generated when dispatching a review role without --brief."""
    impl_brief = stage_rec.get("brief_path") or ""
    goal = stage_rec.get("goal") or ""
    base = stage_rec.get("base") or "HEAD"
    attempt = int(stage_rec.get("attempt", 1))
    round_no = int(stage_rec.get("round", 1))
    rules_ref, ref_status = resolve_review_rules_ref(project, base)
    if ref_status == "fallback_default":
        ref_note = f"（因 `{base}` 為未合併分支，改讀預設分支 `{rules_ref}`）"
    elif ref_status == "no_default_branch":
        ref_note = "（無法判定專案預設分支，直接自 base 讀取）"
    else:
        ref_note = ""
    templates_path = (Path(__file__).resolve().parents[2] / "references" / "brief_templates.md").resolve()
    round_rule = (
        "- **第 2 輪起（Diff-Only 複審）**：僅審上一輪修復補丁與回歸，確認既定缺口已解且未引入新 P0／P1；"
        "禁止對未改動碼新開 P2，歷史舊債標註 `Pre-existing`。\n"
        if round_no >= 2
        else "- **第 1 輪（完整審查）**：對照 `git diff`、相連呼叫端與 `INV-xx` 不變量表逐項核對。\n"
    )
    return (
        f"<!-- superagent-auto-review attempt={attempt} round={round_no} base={base} -->\n"
        f"# 階段 {stage}：跨模型獨立審查 Brief（第 {round_no} 輪）\n\n"
        f"## 審查目標與參考\n"
        f"- **目標**：{goal}\n"
        f"- **起點（base）**：`{base}`\n"
        f"- **專案目錄**：`{project}`\n"
        f"- **實作合約參考**：`{impl_brief}`（僅供核對 Mandate、`INV-xx` 不變量與 `scope` 區塊）\n\n"
        f"## 審查契約（防篡改：僅讀基準分支）\n"
        f"- 先執行 `git show {rules_ref}:REVIEW.md`{ref_note}（子目錄 `REVIEW.md` 亦同自 `{rules_ref}` 讀取），"
        f"絕不採用本 PR 自行修改的審查規則；專案無 `REVIEW.md` 時以下方預設嚴重度與 `{templates_path}` §3 為準。\n"
        f"{round_rule}\n"
        f"## 預設嚴重度與證據規則\n"
        f"- 本角色為**唯讀審查**：不可修改程式碼、不可執行 `git commit` / `git push`，僅能執行唯讀檢查與測試指令。\n"
        f"- 執行期行為缺陷須附可重跑指令或實機復現，靜態合約／資安違反附 `file:line`；未實跑臆測一律移除。\n"
        f"- **P0（不可豁免，Coordinator 文件規則）**：資安／授權破口、資料損毀、偽造驗收證據、削弱不變量或 PBT 作弊（濫用 `assume`／`try-catch` 吞錯）。\n"
        f"- **P1（阻斷，`VERDICT: FAIL`）**：核心功能錯誤、規格違反、破壞性 UI 操作無確認、設計稿核心功能或狀態缺漏。\n"
        f"- **P2（應修，`VERDICT: FAIL`）**：邊界錯誤、關鍵路徑缺測試、靜默失敗、非核心視覺不符、操作後無回饋、焦點遺失（不得只因屬 UI 降級 P3）。\n"
        f"- **P3（非阻斷）**：風格建議、`Pre-existing` 歷史舊債。\n\n"
        f"## 報告與完成標記\n"
        f"- 報告路徑與回報指令見你的 prompt 檔。\n"
        f"- 報告最後一行必須單獨寫 `VERDICT: PASS` 或 `VERDICT: FAIL`（不可加其他字元）。\n"
    )


def _needs_review_brief_refresh(brief: Path, stage_rec: dict[str, Any]) -> bool:
    """Refresh auto-generated brief-review.md if attempt/round/base changed or legacy tag lacks round; preserve hand-written files."""
    if not brief.exists():
        return True
    first_line = brief.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
    m = AUTO_REVIEW_TAG_RE.match(first_line[0]) if first_line else None
    if not m:
        return False
    if m.group(2) is None:
        return True
    cur_attempt = str(int(stage_rec.get("attempt", 1)))
    cur_round = str(int(stage_rec.get("round", 1)))
    cur_base = str(stage_rec.get("base") or "HEAD")
    return m.group(1) != cur_attempt or m.group(2) != cur_round or m.group(3) != cur_base


def _ui_review_name_reuse_error(
    args: argparse.Namespace, wid: str, stage: str, attempt: int, rnd: int,
) -> int:
    return emit(
        args,
        {"ok": False, "error_code": "UI_REVIEW_NAME_REUSE", "worker_id": wid,
         "stage": stage, "attempt": attempt, "round": rnd},
        [f"Error [UI_REVIEW_NAME_REUSE]: worker name '{wid}' is already registered for a round {rnd} "
         f"(attempt {attempt}) black-box ui-review in stage '{stage}' and cannot be reused; "
         "pass a different --name."],
        exit_code=1,
    )


def cmd_dispatch(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    raw_ack = getattr(args, "owner_ack", None)
    owner_ack = raw_ack.strip() if isinstance(raw_ack, str) else None
    if raw_ack is not None and not owner_ack:
        print("Error: --owner-ack must be non-empty", file=sys.stderr)
        return 1
    cfg = repo.load_config()
    state = repo.load_state()
    stage_rec = (state.get("stages") or {}).get(args.stage)
    if not stage_rec:
        print(f"Error: stage '{args.stage}' not found; run stage-new first", file=sys.stderr)
        return 1
    if stage_phase(repo, state, args.stage) == "closed":
        return refuse_closed(args, args.stage)
    role_cfg = (stage_rec.get("roles") or {}).get(args.role)
    if role_cfg is None:
        # Launch settings come from the stage's confirmed roles only, never from another stage or the Coordinator's memory.
        return emit(args, {"ok": False, "error_code": "ROLE_UNDEFINED", "role": args.role, "stage": args.stage,
                           "defined_roles": sorted(stage_rec.get("roles") or {})},
                    [f"Error: role '{args.role}' is not defined for stage '{args.stage}'; create it with "
                     f"`set-role --stage {args.stage} --role {args.role} --kind write|review` first."], exit_code=1)
    ade = args.ade or role_cfg.get("ade")
    cli = args.cli or role_cfg.get("cli")
    model = args.model if args.model is not None else role_cfg.get("model")
    effort = args.effort if args.effort is not None else role_cfg.get("effort")
    if role_cfg.get("kind") == "review" and ade == "native":
        return emit(
            args,
            {"ok": False, "error_code": "NATIVE_REVIEW_FORBIDDEN", "role": args.role, "kind": "review", "ade": "native"},
            [f"Error [NATIVE_REVIEW_FORBIDDEN]: role '{args.role}' (kind=review) cannot dispatch on ade='native' "
             "(native cannot receive ruling-ack pushes and shares the Coordinator's vendor; use hc or orca)."],
            exit_code=1,
        )
    override_diffs = {
        k: {"role": role_cfg.get(k), "requested": getattr(args, k, None)}
        for k in ("ade", "cli", "model", "effort")
        if getattr(args, k, None) is not None and role_cfg.get(k) and getattr(args, k) != role_cfg.get(k)
    }
    if override_diffs:
        fields = ", ".join(sorted(override_diffs))
        return emit(
            args,
            {"ok": False, "error_code": "ROLE_OVERRIDE_FORBIDDEN", "role": args.role, "overrides": override_diffs},
            [f"Error [ROLE_OVERRIDE_FORBIDDEN]: cannot override confirmed role '{args.role}' field(s) ({fields}) via "
             "`dispatch`; update the role with `set-role --confirm` before dispatching."],
            exit_code=1,
        )
    if str(stage_rec.get("status", "")).startswith("halted"):
        return emit(args, {"ok": False, "error_code": "STAGE_HALTED", "stage": args.stage, "halt": stage_rec.get("halt")},
                    [f"Error: stage '{args.stage}' is halted; Owner must rule via `reset-stage --owner-ack`."], exit_code=1)
    if stage_rec.get("status") == ROUND_LIMIT_STATUS:
        return emit(args, {"ok": False, "error_code": "ROUND_LIMIT", "stage": args.stage, "round": stage_rec.get("round")},
                    [f"Error: stage '{args.stage}' used all {stage_rec.get('round')} review rounds; "
                     "run `reset-stage --reason` and redo from base instead of another round."], exit_code=1)
    try:
        adaptor = get_adaptor(ade)
    except ValueError as exc:
        return emit(args, {"ok": False, "error_code": "ADE_UNKNOWN", "ade": ade}, [f"Error: {exc}"], exit_code=1)
    unpinned = [k for k, v in (("model", model), ("effort", effort)) if not v]
    if adaptor.needs_pinned_model and unpinned and not args.allow_cli_default:
        return emit(args, {"ok": False, "error_code": "ROLE_UNPINNED", "role": args.role, "missing": unpinned},
                    [f"Error: role '{args.role}' has no {'/'.join(unpinned)}; run `set-role` or pass --allow-cli-default."],
                    exit_code=1)
    invalid = adaptor.validate(model, effort)
    if invalid:
        return emit(args, {"ok": False, "error_code": invalid, "ade": ade}, [f"Error: {invalid} ({ade})"], exit_code=1)

    blocker = dispatch_blocker(cfg, state, role_cfg)
    if blocker:
        return emit(args, {"ok": False, "error_code": "PREFLIGHT_REQUIRED", "role": args.role, "reason": blocker},
                    [f"Error [PREFLIGHT_REQUIRED]: {blocker}; run `preflight` while the Owner is still reachable."], exit_code=1)

    sdir = repo.stage_dir(args.stage)
    role_kind = role_cfg.get("kind", "write")
    if args.brief:
        brief = Path(args.brief).resolve()
    elif role_kind == "review":
        brief = sdir / "brief-review.md"
        if not args.dry_run and _needs_review_brief_refresh(brief, stage_rec):
            try:
                review_text = default_review_brief_text(args.stage, stage_rec, repo.project)
            except ValueError as exc:
                return emit(args, {"ok": False, "error_code": "INVALID_BASE_REF", "stage": args.stage,
                                   "base": stage_rec.get("base")}, [f"Error [INVALID_BASE_REF]: {exc}"], exit_code=1)
            brief.parent.mkdir(parents=True, exist_ok=True)
            brief.write_text(review_text, encoding="utf-8")
    else:
        brief = Path(stage_rec["brief_path"])
    if not brief.exists() and not args.dry_run:
        print(f"Error: brief file does not exist: {brief}", file=sys.stderr)
        return 1
    ui_review_blackbox = (role_kind == "review" and brief.resolve() == (sdir / "brief-ui-review.md").resolve())
    expected_marker = args.marker or ("VERDICT: PASS|VERDICT: FAIL" if role_kind == "review" else None)
    wid = hc_name(args.name or f"{args.role}-{args.stage}")

    # An ADE that makes its own worktree is launched from the project; the path it picks is read back from its output.
    own_worktree = bool(args.create_worktree_branch) and adaptor.creates_worktree
    if own_worktree:
        workdir = repo.project
    elif args.worktree:
        raw_wt = Path(args.worktree)
        workdir = (raw_wt if raw_wt.is_absolute() else (repo.project / raw_wt)).resolve()
    elif args.create_worktree_branch:
        workdir = default_worktree_path(repo.project, args.stage)
    else:
        workdir = repo.project
    # verify-gate and stage-close run git in --project, so work done in another repository can never pass or be cleaned up.
    if other := foreign_repo(repo.project, workdir):
        return emit(args, {"ok": False, "error_code": "FOREIGN_WORKTREE", "workdir": str(workdir), "belongs_to": str(other)},
                    [f"Error [FOREIGN_WORKTREE]: {workdir} belongs to {other}, not to {repo.project}; nothing done.",
                     f"Work on another project goes into its own stage: use `--project {other}` (run `init` there first)."],
                    exit_code=1)

    # Only claude takes a per-run Stop hook (codex needs a trusted hooks.json, agy has none); others rely on watch.
    stop_hook = adaptor.passes_cli_args and cli == "claude"
    prompt_file = sdir / f"{wid}.prompt.md"
    settings_file = sdir / f"{wid}.settings.json" if stop_hook else None

    if args.dry_run:
        members = repo.load_members()
        attempt = int(stage_rec.get("attempt", 1))
        rnd = int(stage_rec.get("round", 1))
        existing_w = (members.get("workers") or {}).get(wid)
        if existing_w and is_ui_review_worker(existing_w, sdir, args.stage, attempt, rnd):
            return _ui_review_name_reuse_error(args, wid, args.stage, attempt, rnd)
        pending_reports = {p.get("report_path") for p in (stage_rec.get("pending_dispatches") or {}).values()}
        taken = {w.get("report_path") for w in (members.get("workers") or {}).values()} | pending_reports
        if args.report:
            report = Path(args.report).resolve()
            if report.exists() or str(report) in taken:
                return emit(args, {"ok": False, "error_code": "REPORT_EXISTS", "report": str(report)},
                            [f"Error: report {report} already exists or belongs to another worker; "
                             "omit --report to get a fresh numbered path."], exit_code=1)
        else:
            report = fresh_report_path(sdir, args.role, taken)
        if wid in (members.get("workers") or {}) and members["workers"][wid].get("status") in ("active", "ready"):
            print(f"Error: worker '{wid}' is still {members['workers'][wid]['status']}; close it or pass --name", file=sys.stderr)
            return 1
        prior_rulings = [] if ui_review_blackbox else stage_rulings(repo.read_board(), stage_rec, args.stage, attempt)
        instructions = worker_instructions(
            repo, wid, args.role, brief, report,
            role_kind=role_cfg.get("kind", "write"), prior_rulings=prior_rulings,
        )
        space = cfg.get("herdr_space")
        if space == "router":
            space = (members.get("router") or {}).get("herdr_space")
        plan = adaptor.launch(LaunchRequest(wid=wid, role=args.role, stage=args.stage, workdir=workdir, prompt_file=prompt_file,
                                            instructions=instructions, cli=cli, model=model, effort=effort,
                                            extra_dirs=worker_dirs(repo), herdr_space=space, branch=args.create_worktree_branch,
                                            settings_file=settings_file))
        return emit(args, {"ok": True, "dry_run": True, "worker_id": wid, "ade": ade, "cli": cli, "model": model,
                           "effort": effort, "workdir": str(workdir), "brief_path": str(brief),
                           "report_path": str(report), "expected_marker": expected_marker, "command": plan.command,
                           "native_spawn": plan.native_spawn, "prior_rulings": prior_rulings, "instructions": instructions},
                    [f"[dry-run] Would dispatch {wid} via {ade} ({cli}).", f"Brief: {brief}", f"Report: {report}"])

    # Pre-launch atomic reservation: enforce per-round dispatch cap, invalidate last_gate, bump monotonic dispatch_seq,
    # and mark an in-flight reservation before launching any external process so verify-gate / stage-close cannot race.
    with repo.lock():
        cfg = repo.load_config()
        state = repo.load_state()
        phase = stage_phase(repo, state, args.stage)
        if phase == "closed":
            return refuse_closed(args, args.stage)
        if phase != "open":
            print(f"Error: stage '{args.stage}' not found; run stage-new first", file=sys.stderr)
            return 1
        stage_rec = state["stages"][args.stage]
        if reap_stale_reservations(stage_rec):
            repo.save_state(state)
        if str(stage_rec.get("status", "")).startswith("halted"):
            return emit(args, {"ok": False, "error_code": "STAGE_HALTED", "stage": args.stage, "halt": stage_rec.get("halt")},
                        [f"Error: stage '{args.stage}' is halted; Owner must rule via `reset-stage --owner-ack`."], exit_code=1)
        if stage_rec.get("status") == ROUND_LIMIT_STATUS:
            return emit(args, {"ok": False, "error_code": "ROUND_LIMIT", "stage": args.stage, "round": stage_rec.get("round")},
                        [f"Error: stage '{args.stage}' used all {stage_rec.get('round')} review rounds; "
                         "run `reset-stage --reason` and redo from base instead of another round."], exit_code=1)
        members = repo.load_members()
        pending_map = stage_rec.get("pending_dispatches") or {}
        attempt = int(stage_rec.get("attempt", 1))
        rnd = int(stage_rec.get("round", 1))
        existing_w = (members.get("workers") or {}).get(wid)
        if existing_w and is_ui_review_worker(existing_w, sdir, args.stage, attempt, rnd):
            return _ui_review_name_reuse_error(args, wid, args.stage, attempt, rnd)
        if wid in (members.get("workers") or {}) and members["workers"][wid].get("status") in ("active", "ready"):
            print(f"Error: worker '{wid}' is still {members['workers'][wid]['status']}; close it or pass --name", file=sys.stderr)
            return 1
        if any(p.get("worker_id") == wid for p in pending_map.values()):
            print(f"Error: worker '{wid}' already has a dispatch in-flight; wait or pass --name", file=sys.stderr)
            return 1
        taken = (
            {w.get("report_path") for w in (members.get("workers") or {}).values()}
            | {p.get("report_path") for p in pending_map.values()}
        )
        if args.report:
            report = Path(args.report).resolve()
            if report.exists() or str(report) in taken:
                return emit(args, {"ok": False, "error_code": "REPORT_EXISTS", "report": str(report)},
                            [f"Error: report {report} already exists or belongs to another worker; "
                             "omit --report to get a fresh numbered path."], exit_code=1)
        else:
            report = fresh_report_path(sdir, args.role, taken)
        dispatch_cap = int(cfg.get("max_dispatches_per_round", DEFAULT_MAX_DISPATCHES_PER_ROUND))
        counts = stage_rec.setdefault("dispatch_counts", {})
        count_key = f"{attempt}:{rnd}:{args.role}"
        cur_count = int(counts.get(count_key, 0))
        if owner_ack and cur_count < dispatch_cap:
            print(f"Error: stage '{args.stage}' role '{args.role}' is at dispatch {cur_count}/{dispatch_cap} "
                  "(not at dispatch limit); omit --owner-ack.", file=sys.stderr)
            return 1
        if cur_count >= dispatch_cap and not owner_ack:
            return emit(
                args,
                {"ok": False, "error_code": "DISPATCH_LIMIT", "stage": args.stage, "attempt": attempt, "round": rnd,
                 "role": args.role, "count": cur_count, "cap": dispatch_cap},
                [f"DISPATCH LIMIT: role '{args.role}' already dispatched {cur_count}/{dispatch_cap} times in "
                 f"stage '{args.stage}' attempt {attempt} round {rnd}; pass --owner-ack \"<reason>\" to override."],
                exit_code=2,
            )
        counts[count_key] = cur_count + 1
        stage_rec.pop("last_gate", None)
        dispatch_seq = int(stage_rec.get("dispatch_seq", 0)) + 1
        stage_rec["dispatch_seq"] = dispatch_seq
        res_token = f"{wid}:{dispatch_seq}"
        now_dt = utc_now()
        stage_rec.setdefault("pending_dispatches", {})[res_token] = {
            "worker_id": wid, "role": args.role, "attempt": attempt, "round": rnd,
            "dispatch_seq": dispatch_seq, "report_path": str(report), "workdir": str(workdir),
            "at": iso_str(now_dt), "pid": os.getpid(),
            "deadline": iso_str(now_dt + timedelta(seconds=180)),
            **({"owner_ack": owner_ack} if owner_ack else {}),
        }
        if owner_ack and cur_count >= dispatch_cap:
            stage_rec.setdefault("dispatch_history", []).append({
                "at": iso_str(now_dt), "event": "owner_ack_dispatch_limit",
                "worker_id": wid, "role": args.role, "attempt": attempt, "round": rnd,
                "dispatch_seq": dispatch_seq, "owner_ack": owner_ack,
            })
        repo.save_state(state)
        router_herdr_space = (members.get("router") or {}).get("herdr_space")
        stage_snapshot_for_rulings = dict(stage_rec)

    def _clear_reservation(srec: dict[str, Any], decrement_count: bool) -> None:
        pending = srec.get("pending_dispatches")
        removed = pending.pop(res_token, None) if isinstance(pending, dict) else None
        if isinstance(pending, dict) and not pending:
            srec.pop("pending_dispatches", None)
        # Only decrement dispatch_counts if THIS call actually removed its own reservation;
        # if reap_stale_reservations() already reaped it, do not double-decrement!
        if decrement_count and removed is not None:
            dc = srec.get("dispatch_counts")
            if isinstance(dc, dict) and count_key in dc:
                new_val = max(0, int(dc[count_key]) - 1)
                if new_val == 0:
                    dc.pop(count_key, None)
                else:
                    dc[count_key] = new_val
        # dispatch_seq is strictly monotonic and must NEVER decrease.

    def release_reservation(failure: str) -> None:
        with repo.lock():
            st = repo.load_state()
            srec = (st.get("stages") or {}).get(args.stage)
            if srec is not None:
                _clear_reservation(srec, decrement_count=True)
                # The next successful dispatch clears it; until then the dashboard shows why nobody is on the stage.
                srec["dispatch_error"] = {"at": iso_str(utc_now()), "worker_id": wid, "reason": failure[:300]}
                repo.save_state(st)

    launched_ok = False
    backend_ref = None
    failure = "stage changed while the worker was starting"
    try:
        if args.create_worktree_branch and not adaptor.creates_worktree:
            if workdir.is_relative_to((repo.project / ".worktree").resolve()):
                ensure_project_worktree_excluded(repo.project)
            workdir.parent.mkdir(parents=True, exist_ok=True)
            wt = run_cmd(["git", "-C", str(repo.project), "worktree", "add", "-b", args.create_worktree_branch,
                          str(workdir), args.base or "HEAD"], timeout=30.0)
            if not wt["ok"]:
                failure = wt["stderr"].strip()
                return emit(args, {"ok": False, "error_code": "WORKTREE_ERROR", "stderr": wt["stderr"]},
                            [f"Failed to create worktree: {wt['stderr'].strip()}"], exit_code=1)

        prior_rulings = [] if ui_review_blackbox else stage_rulings(repo.read_board(), stage_snapshot_for_rulings, args.stage, attempt)
        instructions = worker_instructions(
            repo, wid, args.role, brief, report,
            role_kind=role_cfg.get("kind", "write"), prior_rulings=prior_rulings,
        )
        prompt_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_file.write_text(instructions, encoding="utf-8")
        if settings_file:
            write_claude_settings(repo, wid, settings_file)
        space = cfg.get("herdr_space")
        if space == "router":
            space = router_herdr_space
        plan = adaptor.launch(LaunchRequest(wid=wid, role=args.role, stage=args.stage, workdir=workdir, prompt_file=prompt_file,
                                            instructions=instructions, cli=cli, model=model, effort=effort,
                                            extra_dirs=worker_dirs(repo), herdr_space=space, branch=args.create_worktree_branch,
                                            settings_file=settings_file))
        command, native_spawn = plan.command, plan.native_spawn

        if command:
            res = run_cmd(command, cwd=workdir, timeout=plan.timeout)
            if not res["ok"]:
                failure = res["stderr"].strip() or res["stdout"].strip()
                return emit(args, {"ok": False, "error_code": "BACKEND_ERROR", "command": command, "stderr": res["stderr"],
                                   "stdout": res["stdout"]}, [f"Dispatch failed: {res['stderr'].strip() or res['stdout'].strip()}"],
                            exit_code=1)
            backend_ref = adaptor.parse_ref(res["stdout"], plan.terminal or wid)
            workdir = adaptor.parse_workdir(res["stdout"]) or workdir

        now_iso = iso_str(utc_now())
        record = {"id": wid, "stage": args.stage, "round": rnd, "attempt": attempt, "dispatch_seq": dispatch_seq,
                  "role": args.role, "kind": role_cfg.get("kind"), "stop_hook": stop_hook, "ade": ade, "cli": cli,
                  "model": model, "effort": effort, "backend_ref": backend_ref, "workdir": str(workdir),
                  "brief_path": str(brief), "report_path": str(report), "prompt_path": str(prompt_file),
                  "expected_marker": expected_marker, "watch_logs": [str(Path(p).resolve()) for p in (args.watch_log or [])],
                  "status": "active", "started_at": now_iso, "last_progress_at": now_iso, "last_read_seq": 0,
                  "last_notified_seq": 0, "prompt_seen_since": None, "nudged_at": None, "last_probe": None,
                  "alert_count": 0, "last_alert_sig": None, "last_alert_at": None, "last_incident_path": None,
                  **({"owner_ack": owner_ack} if owner_ack else {})}
        with repo.lock():
            state = repo.load_state()
            # The launch above ran unlocked; verify stage is still open AND reservation + (attempt, round) still match.
            if stage_phase(repo, state, args.stage) != "open":
                return refuse_closed(args, args.stage)
            srec = state["stages"][args.stage]
            pending_now = srec.get("pending_dispatches") or {}
            if (res_token not in pending_now
                    or int(srec.get("attempt", 1)) != attempt
                    or int(srec.get("round", 1)) != rnd):
                return emit(
                    args,
                    {"ok": False, "error_code": "DISPATCH_STALE", "stage": args.stage, "worker_id": wid,
                     "expected_attempt": attempt, "actual_attempt": int(srec.get("attempt", 1)),
                     "expected_round": rnd, "actual_round": int(srec.get("round", 1))},
                    [f"Error [DISPATCH_STALE]: stage '{args.stage}' changed (attempt/round or reservation invalidated) "
                     "while launching worker; aborted registration and stopped backend."],
                    exit_code=1,
                )
            members = repo.load_members()
            members.setdefault("workers", {})[wid] = record
            repo.save_members(members)
            state["idle_ticks"] = 0
            srec["status"] = f"running:{args.role}"
            srec.pop("dispatch_error", None)
            _clear_reservation(srec, decrement_count=False)
            repo.save_state(state)
            launched_ok = True
    except Exception as exc:
        failure = str(exc)
        raise
    finally:
        if not launched_ok:
            if backend_ref:
                with contextlib.suppress(Exception):
                    adaptor.stop(backend_ref)
            release_reservation(failure)
    # The worker already has its instructions; this post is the board's record of the hand-off, so no push.
    brief_post = post_message(repo, ROUTER, [wid], "brief", f"{args.role} 交辦：{brief}（報告：{report}）",
                              stage=args.stage, push=False)
    # The worker's cursor starts past its own brief, as in swarm.
    with repo.lock():
        members = repo.load_members()
        members["workers"][wid]["last_read_seq"] = brief_post["post"]["seq"]
        repo.save_members(members)
    watcher = ensure_watcher(repo) if adaptor.can_probe else {"started": False, "reason": f"{ade} worker is not probed"}
    summary = [f"Dispatched '{wid}' via {ade} (ref={backend_ref}, cli={cli}).", f"Prompt: {prompt_file}",
               f"Report: {report}",
               f"Watcher: {watcher.get('reason') or ('started ' + str(watcher.get('name')))}"]
    if native_spawn:
        summary.append("native: spawn it now with your subagent tool using native_spawn.prompt from the output.")
    return emit(args, {"ok": True, "worker": record, "command": command, "native_spawn": native_spawn, "watcher": watcher}, summary)



def fresh_report_path(sdir: Path, role: str, taken: set[str | None]) -> Path:
    """report-<role>.md, then report-<role>-r2.md, r3...: a redispatch must not inherit the last report.

    An old report already ends with the completion marker, so watch would take the new worker as done at once.
    """
    n = 1
    while True:
        path = sdir / (f"report-{role}.md" if n == 1 else f"report-{role}-r{n}.md")
        if not path.exists() and str(path) not in taken:
            return path
        n += 1


def cmd_post(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    report_file = Path(args.file).resolve() if args.file else None
    text = report_file.read_text(encoding="utf-8") if report_file else (args.text or getattr(args, "owner_ack", None) or "")
    if not text.strip():
        print("Error: empty post; give --text or --file", file=sys.stderr)
        return 1
    if args.kind == "done" and not getattr(args, "skip_check", False):
        w = (repo.load_members().get("workers") or {}).get(args.as_)
        if w is not None:
            checks = local_done_check(repo, w, text, report_file)
            if not all(c["pass"] for c in checks):
                lines = [f"Local done check for '{args.as_}' FAIL (post NOT sent; fix and retry, or pass --skip-check):"]
                lines += [f"  - {c['name']}: {'ok' if c['pass'] else 'FAIL'}" for c in checks]
                return emit(args, {"ok": False, "error_code": "LOCAL_CHECK_FAILED", "worker_id": args.as_, "checks": checks},
                            lines, exit_code=1)
    to = [t.strip() for t in args.to.split(",") if t.strip()]
    extra = {"file": str(report_file)} if report_file else None
    try:
        res = post_message(
            repo, args.as_, to, args.kind, text,
            extra=extra, stage=getattr(args, "stage", None), reply_to=getattr(args, "reply_to", None),
            owner_ack=getattr(args, "owner_ack", None), push=not args.no_push, dry_run=args.dry_run,
        )
    except EscalationRequiredError as exc:
        return emit(args, {"ok": False, "error_code": "ESCALATION_REQUIRED", "reply_to": exc.seq, "reason": exc.reason},
                    [str(exc)], exit_code=2)
    post = res["post"]
    to_label = ",".join(post["to"]) if post.get("to") else "(stage)"
    meta = []
    if post.get("reply_to") is not None:
        meta.append(f"reply_to=#{post['reply_to']}")
    if post.get("owner_ack"):
        meta.append("owner_ack")
    meta_str = f" [{', '.join(meta)}]" if meta else ""
    lines = [f"Posted #{post['seq']} {post['from']} → {to_label} ({post['kind']}){meta_str}."]
    for name, r in res["notified"].items():
        lines.append(f"  notify {name}: {'sent' if r.get('sent') else 'not sent (' + str(r.get('reason') or r.get('stderr')) + ')'}")
    if res.get("reactivated_workers"):
        lines.append(f"  awaiting ruling ack from: {', '.join(res['reactivated_workers'])} "
                     f"(--kind note|objection --reply-to {post['seq']})")
    if res.get("unpushable_ack_workers"):
        lines.append(f"  WARNING: cannot push to {', '.join(res['unpushable_ack_workers'])} (no push channel); "
                     f"re-dispatch confirmation or resolve with `post --as router --to {to_label} --kind ruling "
                     f"--reply-to {post['seq']} --owner-ack \"<裁定>\"`.")
    return emit(args, res, lines)


def cmd_read(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    with repo.lock():
        members = repo.load_members()
        rec = members.get("router") if args.as_ == ROUTER else (members.get("workers") or {}).get(args.as_)
        if rec is None:
            print(f"Error: unknown member '{args.as_}'", file=sys.stderr)
            return 1
        posts = repo.read_board()
        since = args.since if args.since is not None else int(rec.get("last_read_seq", 0))
        # The Coordinator sees every post, like the swarm coordinator; a worker sees what names it.
        mine = [p for p in posts if p["seq"] > since and (args.as_ == ROUTER or args.all or args.as_ in p.get("to", []))]
        head = posts[-1]["seq"] if posts else 0
        if not args.peek:
            rec["last_read_seq"] = max(int(rec.get("last_read_seq", 0)), head)
            repo.save_members(members)
    lines = [f"board head #{head}; {len(mine)} post(s) for {args.as_} after #{since}."]
    for p in mine:
        to_label = ",".join(p["to"]) if p.get("to") else "(stage)"
        tags = []
        if p.get("stage"):
            tags.append(f"stage={p['stage']}")
        if p.get("reply_to") is not None:
            tags.append(f"reply_to=#{p['reply_to']}")
        if p.get("owner_ack"):
            tags.append(f"owner_ack={p['owner_ack']}")
        tag_str = f" ({', '.join(tags)})" if tags else ""
        lines.append(f"\n#{p['seq']} [{p['kind']}] {p['from']} → {to_label}{tag_str} {p['time']}")
        lines.append(p["text"].rstrip())
    return emit(args, {"head": head, "since": since, "posts": mine}, lines)



def gate_label(gate: dict[str, Any] | None) -> str:
    return f"{'PASS' if gate['pass'] else 'FAIL'} r{gate['round']}" if gate else "-"


def cmd_board(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    # Printed before the registry is read: a project without one still has to show the sessions Orca holds for it.
    orca, orca_lines = orca_sessions(repo)
    print("\n".join(orca_lines), flush=True)
    cfg = repo.load_config()
    members, state, posts = repo.load_members(), repo.load_state(), repo.read_board()
    closed_stages = {n: r for n, r in (state.get("stages") or {}).items() if r.get("closed")}
    stages = {n: r for n, r in (state.get("stages") or {}).items() if n not in closed_stages}
    if args.stage and args.stage not in stages:
        hint = " (closed; see --all)" if args.stage in closed_stages or repo.archive_dir(args.stage).exists() else ""
        print(f"Error: stage '{args.stage}' not found{hint}", file=sys.stderr)
        return 1
    router = members.get("router") or {}
    workers = list((members.get("workers") or {}).values())
    unread = [p["seq"] for p in posts if ROUTER in p.get("to", []) and p["seq"] > int(router.get("last_read_seq", 0))]
    head = posts[-1]["seq"] if posts else 0
    cap = int(cfg.get("max_review_rounds", DEFAULT_MAX_REVIEW_ROUNDS))
    rows = []
    for name, rec in stages.items():
        mine = [w for w in workers if w.get("stage") == name]
        attempt = int(rec.get("attempt", 1))
        status = display_status(rec, mine)
        rows.append({"stage": name, "status": status, "stored_status": rec.get("status"),
                     "round": int(rec.get("round", 1)), "max_review_rounds": cap, "attempt": attempt,
                     "last_gate": rec.get("last_gate"),
                     "worker_counts": {s: sum(1 for w in mine if w.get("status") == s) for s in ("active", "ready", "closed")},
                     "unresolved_objections": len(evaluate_objections(posts, name, attempt)["unresolved"]),
                     "pending_ruling_acks": len(evaluate_ruling_acks(posts, name, attempt)["pending"])})
    payload: dict[str, Any] = {"repo_key": repo.key, "dir": str(repo.dir), "active_stage": state.get("active_stage"),
                               "router": router, "board_head": head, "router_unread": unread, "stages": rows,
                               "orca": orca}
    lines = [f"'{repo.key}' | board #{head} | router unread={unread or 'none'}"]
    for r in rows:
        c = r["worker_counts"]
        lines.append(f"  {r['stage']}: {r['status']} | round {r['round']}/{cap} | attempt {r['attempt']} | gate {gate_label(r['last_gate'])} | "
                     f"workers {c['active']}/{c['ready']}/{c['closed']} (active/ready/closed) | "
                     f"objections {r['unresolved_objections']} | ruling acks {r['pending_ruling_acks']}")
    if args.stage:
        detail = [{k: w.get(k) for k in ("id", "role", "cli", "status", "last_post_seq", "alert_count", "last_incident_path")}
                  for w in workers if w.get("stage") == args.stage]
        roles = stages[args.stage].get("roles") or {}
        payload["stage_detail"] = {"stage": args.stage, "workers": detail, "roles": roles}
        lines.append(f"Stage '{args.stage}' workers:")
        lines += [f"  {w['id']} role={w['role']} cli={w['cli']} status={w['status']} last_post=#{w['last_post_seq']} "
                  f"alerts={w['alert_count']} incident={w['last_incident_path']}" for w in detail] or ["  (none)"]
        lines.append(f"Stage '{args.stage}' roles:")
        lines += [f"  {n} ({v.get('kind')}): ade={v.get('ade')} cli={v.get('cli')} model={v.get('model')} effort={v.get('effort')}"
                  for n, v in sorted(roles.items())] or ["  (none)"]
    if args.all:
        found = {n: (r, False) for n, r in closed_stages.items()}
        for f in sorted(repo.archive.glob("*/stage.json")) if repo.archive.is_dir() else []:
            if f.parent.name in found or f.parent.name in stages:
                continue
            # archive/ may hold strays; an unreadable one must not hide the real archives.
            with contextlib.suppress(ValueError):
                found[f.parent.name] = (read_json(f, {}), True)
        archived = []
        for name, (rec, tidied) in sorted(found.items()):
            closed = rec.get("closed") or {}
            archived.append({"stage": name, "closed_at": closed.get("at"), "last_gate": rec.get("last_gate"),
                             "owner_ack": closed.get("owner_ack"), "tidied": tidied, "archive": str(repo.archive_dir(name))})
        payload["archived"] = archived
        lines.append("Archived:")
        lines += [f"  {a['stage']}: closed {a['closed_at']} | gate {gate_label(a['last_gate'])}"
                  + (" | owner_ack" if a["owner_ack"] else "") + ("" if a["tidied"] else " | tidying (rerun stage-close)")
                  for a in archived] or ["  (none)"]
    return emit(args, payload, lines)



def cmd_set_role(args: argparse.Namespace) -> int:
    """Create or update a stage's role; a new role is only proposed until the Owner confirms it."""
    repo = Repo(args.project)
    if not ROLE_NAME_RE.fullmatch(args.role):
        print(f"Error: role name '{args.role}' must match {ROLE_NAME_RE.pattern}", file=sys.stderr)
        return 1
    with repo.lock():
        cfg = repo.load_config()
        state = repo.load_state()
        stage_rec = (state.get("stages") or {}).get(args.stage)
        if stage_rec is None:
            print(f"Error: stage '{args.stage}' not found; run stage-new first", file=sys.stderr)
            return 1
        if stage_phase(repo, state, args.stage) == "closed":
            return refuse_closed(args, args.stage)
        roles = stage_rec.setdefault("roles", {})
        cur = roles.get(args.role)
        kind = args.kind or (cur or {}).get("kind")
        if not kind:
            print(f"Error: new role '{args.role}' needs --kind write|review", file=sys.stderr)
            return 1
        base = {**DEFAULT_KINDS.get(kind, {}), **(cfg.get("kinds") or {}).get(kind, {}), **(cur or {})}
        given = {"ade": args.ade, "cli": args.cli, "model": args.model, "effort": args.effort}
        entry = {"kind": kind, **{k: (v if v is not None else base.get(k)) for k, v in given.items()}}
        if args.clear_model:
            entry["model"] = None
        if kind == "review" and entry.get("ade") == "native":
            return emit(
                args,
                {"ok": False, "error_code": "NATIVE_REVIEW_FORBIDDEN", "role": args.role, "kind": kind, "ade": "native"},
                [f"Error [NATIVE_REVIEW_FORBIDDEN]: role '{args.role}' (kind=review) cannot use ade='native' "
                 "(native cannot receive ruling-ack pushes and shares the Coordinator's vendor; use hc or orca)."],
                exit_code=1,
            )
        if args.purpose is not None or (cur or {}).get("purpose"):
            entry["purpose"] = args.purpose if args.purpose is not None else cur["purpose"]
        inherited = sorted(k for k, v in given.items() if v is None and cur is None)
        if cur is None and not args.confirm:
            # The script cannot ask a person: return the proposal so the Coordinator asks the Owner, then reruns with --confirm.
            return emit(args, {"ok": False, "error_code": "ROLE_CONFIRM_REQUIRED", "role": args.role, "proposal": entry,
                               "from_kind_defaults": inherited},
                        [f"Proposed role '{args.role}' ({kind}) for stage '{args.stage}': ade={entry['ade']} cli={entry['cli']} "
                         f"model={entry['model']} effort={entry['effort']}"
                         + (f" (suggested from '{kind}' defaults: {', '.join(inherited)})" if inherited else ""),
                         "Ask the Owner to accept or change these values, then rerun with the agreed values and --confirm."],
                        exit_code=3)
        roles[args.role] = entry
        repo.save_state(state)
    action = "Created" if cur is None else "Updated"
    lines = [f"{action} role '{args.role}' ({kind}) for stage '{args.stage}' -> ade={entry['ade']} cli={entry['cli']} "
             f"model={entry['model']} effort={entry['effort']}"]
    return emit(args, {"ok": True, "stage": args.stage, "role": args.role, "created": cur is None, "assignment": entry,
                       "inherited_from_kind": inherited}, lines)


def cmd_close_worker(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    with repo.lock():  # stopping the backend cannot be undone, so the caller is checked under the lock before it
        workers = repo.load_members().get("workers") or {}
    w = workers.get(args.worker)
    if not w:
        print(f"Error: worker '{args.worker}' not found", file=sys.stderr)
        return 1
    # Checked before stopping the backend: the removal below is forced and would take others' uncommitted work.
    if args.remove_worktree and Path(w["workdir"]).resolve() in workdirs_in_use_elsewhere(
            repo.load_state(), w.get("stage") or "", {wid: o for wid, o in workers.items() if wid != args.worker}):
        return emit(args, {"ok": False, "error_code": "WORKTREE_IN_USE", "worker_id": args.worker, "workdir": w["workdir"]},
                    [f"Error [WORKTREE_IN_USE]: {w['workdir']} is still used by another worker or open stage; "
                     "rerun without --remove-worktree."], exit_code=1)
    cleanup: dict[str, Any] = {}
    if not args.skip_backend and w.get("backend_ref"):
        with contextlib.suppress(ValueError):
            cleanup = get_adaptor(w.get("ade")).stop(w["backend_ref"])
    if args.remove_worktree:
        wd = Path(w["workdir"]).resolve()
        if wd != repo.project and wd.exists():
            cleanup["worktree_remove"] = run_cmd(["git", "-C", str(repo.project), "worktree", "remove", "--force", str(wd)], timeout=15.0)
    with repo.lock():
        members = repo.load_members()
        rec = members["workers"][args.worker]
        state = repo.load_state()
        stage_rec = (state.get("stages") or {}).get(rec.get("stage") or "") or {}
        rec["status"], rec["closed_at"] = "closed", iso_str(utc_now())
        # Preserve original close sequence so a redundant close-worker never invalidates a later replacement.
        if rec.get("closed_dispatch_seq") is None:
            rec["closed_dispatch_seq"] = int(stage_rec.get("dispatch_seq") or 0)
        repo.save_members(members)
    return emit(args, {"ok": True, "worker_id": args.worker, "cleanup": cleanup}, [f"Closed worker '{args.worker}'."])
