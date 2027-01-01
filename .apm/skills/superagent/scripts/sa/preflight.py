"""preflight: find what would stop an unattended run while the Owner is still there to answer."""

from __future__ import annotations

import argparse
import shlex
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .adaptors import LaunchRequest, get_adaptor
from .stage import _default_roles_snapshot
from .store import Repo, emit, iso_str, run_cmd, utc_now, worker_dirs

LAUNCH_KEYS = ("kind", "ade", "cli", "model", "effort")
DONE = "PREFLIGHT_DONE"


def _launch(role: dict[str, Any]) -> dict[str, Any]:
    return {k: role.get(k) for k in LAUNCH_KEYS}


def dispatch_blocker(cfg: dict[str, Any], state: dict[str, Any], role: dict[str, Any]) -> str | None:
    """Why this role may not be dispatched yet; None when the project declares no `preflight` in config.json."""
    if "preflight" not in cfg or role.get("ade") == "native":
        return None
    last = state.get("preflight") or {}
    if last.get("commands") != cfg["preflight"]:
        return "preflight has not run with the current config.json `preflight` commands"
    if _launch(role) not in (last.get("passed") or []):
        return f"no passing preflight for {role.get('cli')} {role.get('model')} {role.get('effort')} (kind={role.get('kind')})"
    return None


def _probe_role(repo: Repo, role: dict[str, Any], commands: list[str], workdir: Path, timeout: float) -> list[str]:
    """Start the role as dispatch would and have it run `commands` in its own sandbox; returns what failed."""
    adaptor = get_adaptor(role["ade"])
    wid = f"preflight-{role['kind']}-{role['cli']}"
    base = repo.dir / "preflight"
    base.mkdir(parents=True, exist_ok=True)
    script, result, prompt = (base / f"{wid}{ext}" for ext in (".sh", ".txt", ".md"))
    result.unlink(missing_ok=True)
    out = shlex.quote(str(result))
    script.write_text("".join(f"o=$(timeout 60 bash -c {shlex.quote(c)} 2>&1 </dev/null); echo \"{i} $? $(printf %s \"$o\" | tail -n 1)\" >> {out}\n"
                              for i, c in enumerate(commands)) + f"echo {DONE} >> {out}\n", encoding="utf-8")
    text = f"這是派工前檢查。只執行 `bash {shlex.quote(script.as_posix())}` 一次，不改任何檔案，不修復失敗的項目，執行完就結束。"
    prompt.write_text(text, encoding="utf-8")
    plan = adaptor.launch(LaunchRequest(wid=wid, role=wid, stage="preflight", workdir=workdir, prompt_file=prompt, instructions=text,
                                        cli=role["cli"], model=role["model"], effort=role["effort"], extra_dirs=worker_dirs(repo)))
    res = run_cmd(plan.command or [], cwd=workdir, timeout=plan.timeout)
    if not res["ok"]:
        return [f"cannot start: {(res['stderr'] or res['stdout']).strip()[:200]}"]
    ref = adaptor.parse_ref(res["stdout"], plan.terminal or wid) or wid
    try:
        deadline, prompts = time.monotonic() + timeout, 0
        while time.monotonic() < deadline:
            lines = result.read_text(encoding="utf-8").splitlines() if result.exists() else []
            if DONE in lines:
                rows = [ln.split(" ", 2) for ln in lines if ln != DONE]
                return [f"`{commands[int(r[0])]}` exit={r[1]}: {r[2][:200] if len(r) > 2 else ''}" for r in rows if r[1] != "0"]
            snap = adaptor.probe({"backend_ref": ref})
            if snap.get("backend_state") == "finished":
                return ["exited before running the commands"]
            hit = snap.get("interactive_match")
            prompts = prompts + 1 if hit else 0
            if prompts >= 3:  # the same text can flash by while the CLI boots
                return [f"waits for a person ({hit['pattern']}): {hit['line']}"]
            time.sleep(2)
        return [f"no result after {timeout:g}s"]
    finally:
        adaptor.stop(ref)


def cmd_preflight(args: argparse.Namespace) -> int:
    repo = Repo(args.project)
    cfg = repo.load_config()
    commands = cfg.get("preflight")
    if not isinstance(commands, dict) or not all(isinstance(commands.get(k), list) for k in ("write", "review")):
        return emit(args, {"ok": False, "error_code": "PREFLIGHT_UNCONFIGURED"},
                    ['Error [PREFLIGHT_UNCONFIGURED]: add "preflight": {"write": ["<command>"], "review": ["<command>"]} to '
                     f"{repo.config}: the commands your briefs tell each kind of worker to run."], exit_code=1)
    snapshot = _default_roles_snapshot(cfg)
    with repo.lock():
        state = repo.load_state()
        if args.confirm:
            state["approved_default_roles"] = snapshot
            repo.save_state(state)
    approved = state.get("approved_default_roles") == snapshot
    roles = list(snapshot.values()) + [r for s in (state.get("stages") or {}).values() if not s.get("closed")
                                       for r in (s.get("roles") or {}).values()]
    launches = [dict(t) for t in dict.fromkeys(tuple(_launch(r).items()) for r in roles if r.get("ade") != "native")]
    workdir = Path(args.worktree or repo.project).resolve()
    with ThreadPoolExecutor(max_workers=2) as pool:
        failures = list(pool.map(lambda r: _probe_role(repo, r, commands[r["kind"]], workdir, args.timeout), launches))
    with repo.lock():
        state = repo.load_state()
        state["preflight"] = {"at": iso_str(utc_now()), "commands": commands,
                              "passed": [r for r, f in zip(launches, failures) if not f]}
        repo.save_state(state)
    lines = [f"{'PASS' if approved else 'FAIL'} Owner approval of the default roles"
             + ("" if approved else ": the next `stage-new --with-default-roles` will stop and ask; after the Owner agrees, rerun with --confirm")]
    for role, failed in zip(launches, failures):
        lines += [f"{'FAIL' if failed else 'PASS'} {role['kind']}: {role['cli']} {role['model']} {role['effort']}", *(f"  {f}" for f in failed)]
    ok = approved and not any(failures)
    return emit(args, {"ok": ok, "approved": approved, "roles": [{**r, "failed": f} for r, f in zip(launches, failures)]},
                lines, exit_code=0 if ok else 1)
