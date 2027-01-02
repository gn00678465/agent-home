"""Routes Coordinator detection, notices, probes and the watcher to the adaptor named by a member's `ade`."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from typing import Any

from .adaptors import ADAPTORS, ROUTER_ORDER, get_adaptor
from .adaptors.hc_adaptor import HcAdaptor
from .adaptors.orca_adaptor import OrcaAdaptor
from .screen import probe_result
from .store import SCRIPT, Repo, default_home, hc_name, home_env_argv, iso_str, run_cmd, runner_argv, utc_now


def detect_router() -> dict[str, Any]:
    """Where the Coordinator (whatever harness runs this skill) can be reached by push, and which session it is."""
    session = {"session": os.environ.get("CLAUDE_CODE_SESSION_ID")}
    for name in ROUTER_ORDER:
        endpoint = ADAPTORS[name].detect_router()
        if endpoint:
            return {**endpoint, **session}
    return {"ade": "none", "ref": None, **session}


def same_router(recorded: dict[str, Any], caller: dict[str, Any]) -> bool:
    if (recorded.get("ade"), recorded.get("ref")) != (caller.get("ade"), caller.get("ref")):
        return False
    # Without a terminal only the session tells two Coordinators apart; one recorded without it cannot be checked.
    return bool(caller.get("ref")) or recorded.get("session") in (None, caller.get("session"))


def router_conflict(repo: Repo, caller: dict[str, Any]) -> str | None:
    """Why this caller may not act as the project's Coordinator. Two of them would share one read cursor and one push
    target, so each would miss the other's member reports."""
    recorded = repo.load_members().get("router") or {}
    if not recorded.get("ade") or same_router(recorded, caller):
        return None
    where = f"{recorded['ade']}:{recorded.get('ref') or recorded.get('session') or 'unknown session'}"
    return (f"Error [ROUTER_CONFLICT]: '{repo.key}' is run by another Coordinator ({where}, "
            f"attached_at={recorded.get('attached_at')}); nothing done.\n"
            "If that is an earlier session of yours, run `init` first. While the other one is still running, "
            "ask the Owner before `init --takeover`.")


def is_router_live(ade: str | None, ref: str | None) -> bool:
    """Return True only when the recorded Coordinator terminal or chat is verifiably alive on its ADE."""
    if not ade or not ref or ade == "none":
        return False
    if ade == "hc":
        adaptor = ADAPTORS.get("hc")
        return bool(isinstance(adaptor, HcAdaptor) and adaptor.bin() and adaptor.is_live(ref))
    if ade == "orca":
        adaptor = ADAPTORS.get("orca")
        return bool(isinstance(adaptor, OrcaAdaptor) and adaptor.router_live(ref))
    return False


def notify(ade: str | None, ref: str | None, text: str, dry_run: bool = False, *, defer_busy: bool = False,
           dismiss_question_after: float | None = None,
           repo: Repo | None = None, to: str | None = None, seq: int | None = None) -> dict[str, Any]:
    adaptor = ADAPTORS.get(ade or "")
    if not adaptor or not adaptor.can_push or not ref:
        return {"sent": False, "reason": f"no push channel (ade={ade})"}
    if dry_run:
        return {"sent": True, "dry_run": True, "ade": ade, "ref": ref, "text": text}
    res = {**adaptor.send(ref, text, defer_busy=defer_busy, dismiss_question_after=dismiss_question_after),
           "ade": ade, "ref": ref}
    if repo is not None:
        # Best-effort: the post already stands, and the log only answers "was this delivered, and to what state".
        with contextlib.suppress(OSError), repo.pushes.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": iso_str(utc_now()), "to": to, "seq": seq, **res}, ensure_ascii=False) + "\n")
    return res


def probe_worker(worker: dict[str, Any], mock_probes: dict[str, Any] | None = None) -> dict[str, Any]:
    if mock_probes and worker["id"] in mock_probes:
        mp = mock_probes[worker["id"]]
        return probe_result(mp.get("screen_text", ""), backend_state=mp.get("backend_state", "live"),
                            agent_status=mp.get("agent_status", "working"), status_msg=mp.get("status_msg", ""),
                            exit_code=mp.get("exit_code"), pid=mp.get("pid"), process_tree=mp.get("process_tree"), status_ms=mp.get("status_ms"))
    try:
        return get_adaptor(worker.get("ade")).probe(worker)
    except ValueError as exc:
        return {"backend_ok": False, "error": str(exc)}


def watcher_name(repo: Repo) -> str:
    # Two homes (SUPERAGENT_HOME) for one repo must not share a watcher, or the second store goes unwatched.
    # Nor may two projects whose long keys start alike: the second would look already watched.
    plain = repo.home == default_home() and len(repo.key) <= 32 - 9
    tag = "" if plain else "-" + hashlib.sha1(str(repo.dir).encode()).hexdigest()[:6]
    return hc_name(f"sa-watch-{repo.key[:32 - 9 - len(tag)]}{tag}")


def ensure_watcher(repo: Repo, dry_run: bool = False) -> dict[str, Any]:
    """Run watch as a background loop so stalls need no LLM cron; alerts reach the Coordinator over its own ADE.

    The loop is an hc terminal, except for a Coordinator on Orca: Orca takes mail only from a process in an Orca terminal,
    so hc workers cannot push to it and the watcher delivers their posts on its next tick.
    """
    hc, orca = ADAPTORS["hc"], ADAPTORS["orca"]
    assert isinstance(hc, HcAdaptor) and isinstance(orca, OrcaAdaptor)
    members = repo.load_members()
    on_orca = (members.get("router") or {}).get("ade") == "orca"
    name = watcher_name(repo)
    recorded = (members.get("watcher") or {}).get("ref")
    if not dry_run and recorded and orca.terminal_live(recorded):
        return {"started": False, "reason": "already running", "name": recorded}
    if not dry_run and hc.bin() and hc.is_live(name):
        if not on_orca:
            return {"started": False, "reason": "already running", "name": name}
        hc.stop(name)  # left over from an hc Coordinator: it cannot reach this one
    if on_orca:
        return _start_orca_watcher(repo, orca, name, dry_run)
    if not hc.bin() and not dry_run:
        return {"started": False, "reason": "hc not installed; schedule `watch` with the harness scheduler"}
    argv = [*home_env_argv(), *runner_argv(), str(SCRIPT), "watch", "--project", str(repo.project), "--auto-nudge", "--loop"]
    cmd = hc.run_background(name, str(repo.project), argv, notify=False)
    if dry_run:
        return {"started": True, "dry_run": True, "command": cmd}
    res = run_cmd(cmd, timeout=20.0)
    return {"started": res["ok"], "name": name, "command": cmd, "stderr": res["stderr"].strip()[:400]}


def _start_orca_watcher(repo: Repo, orca: OrcaAdaptor, name: str, dry_run: bool) -> dict[str, Any]:
    from .board import cli_cmd  # board imports notify from here

    cmd = orca.terminal_argv(name, cli_cmd("watch", repo, "--auto-nudge", "--loop"))
    if dry_run:
        return {"started": True, "dry_run": True, "command": cmd}
    res = run_cmd(cmd, timeout=30.0)
    handle = orca.parse_terminal(res["stdout"]) if res["ok"] else None
    if not handle:
        why = (res["stderr"].strip() or res["stdout"].strip())[:400]
        return {"started": False, "reason": f"FAILED to start an Orca watcher terminal: {why}", "command": cmd}
    with repo.lock():
        members = repo.load_members()
        members["watcher"] = {"ade": orca.name, "ref": handle, "started_at": iso_str(utc_now())}
        repo.save_members(members)
    return {"started": True, "name": handle, "command": cmd}
