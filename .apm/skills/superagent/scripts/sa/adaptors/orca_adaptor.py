"""Orca: workers started through `orchestration worker-start`, messages through `orchestration send`."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from ..screen import detect_interactive_block, normalize_screen_lines, probe_result
from ..store import run_cmd
from .base import Adaptor, LaunchPlan, LaunchRequest

# Orca names the Antigravity CLI `antigravity`; the others match.
ORCA_AGENT_IDS = {"claude": "claude", "codex": "codex", "agy": "antigravity"}
SESSION = "orca_session_id:"
LIVE_STATES = ("live", "ready", "active", "running", "working", "dispatched")


class OrcaAdaptor(Adaptor):
    name = "orca"
    creates_worktree = True

    def bin(self) -> str | None:
        # Bare `orca` on Linux outside Orca terminals is usually the GNOME screen reader.
        env_cmd = os.environ.get("ORCA_CLI_COMMAND")
        if env_cmd:
            return env_cmd
        if os.environ.get("ORCA_DEV_REPO_ROOT"):
            return shutil.which("orca-dev")
        if sys.platform.startswith("linux") and not os.environ.get("ORCA_TERMINAL_HANDLE"):
            return shutil.which("orca-ide")
        return shutil.which("orca")

    def _cmd(self, *args: str) -> list[str]:
        return [self.bin() or "orca-ide", "orchestration", *args, "--environment", "local"]

    def detect_router(self) -> dict[str, Any] | None:
        # A bot or other plain chat has no terminal handle, only its own session id.
        session = os.environ.get("ORCA_AGENT_SESSION_ID")
        ref = os.environ.get("ORCA_TERMINAL_HANDLE") or (session and SESSION + session)
        return {"ade": self.name, "ref": ref} if ref else None

    def terminal_argv(self, title: str, command: str) -> list[str]:
        """A visible terminal that runs `command` and closes. It has its own handle, so the mail it sends is its own."""
        shell = []
        if sys.platform == "win32":
            shell = ["--shell", "pwsh.exe" if shutil.which("pwsh") else "powershell.exe"]
        return [self.bin() or "orca", "terminal", "create", "--title", title, *shell, "--command", f"{command}; exit",
                "--json", "--environment", "local"]

    def parse_terminal(self, stdout: str) -> str | None:
        return (self._result(stdout).get("terminal") or {}).get("handle")

    def terminal_live(self, handle: str) -> bool:
        res = run_cmd([self.bin() or "orca", "terminal", "show", "--terminal", handle, "--json", "--environment", "local"],
                      timeout=15.0)
        return res["ok"] and bool((self._result(res["stdout"]).get("terminal") or {}).get("connected"))

    def router_live(self, ref: str) -> bool:
        if not ref.startswith(SESSION):
            return self.terminal_live(ref)
        # `terminal show` knows no chat; `agent list` keeps an idle one, which mail still wakes, and drops a closed one.
        res = run_cmd([self.bin() or "orca", "agent", "list", "--json", "--environment", "local"], timeout=15.0)
        return res["ok"] and any(SESSION + str(a.get("orcaSessionId")) == ref
                                 for a in self._result(res["stdout"]).get("agents") or [])

    def validate(self, model: str | None, effort: str | None) -> str | None:
        return "ORCA_EFFORT_NEEDS_MODEL" if effort not in (None, "none") and not model else None

    def launch(self, req: LaunchRequest) -> LaunchPlan:
        # new-child would nest under the Coordinator's own workspace, which is another repo; the project must own the branch.
        worktree = ["new-top-level", "--repo", f"path:{req.workdir}", "--name", req.branch] if req.branch \
            else [f"path:{req.workdir}"]
        cmd = self._cmd("worker-start") + ["--json", "--spec-file", str(req.prompt_file), "--worktree", *worktree,
                                           "--agent", ORCA_AGENT_IDS.get(req.cli, req.cli),
                                           "--task-title", f"{req.stage} {req.role}"]
        if req.model:
            cmd += ["--model", req.model] + (["--effort", req.effort] if req.effort not in (None, "none") else [])
        return LaunchPlan(command=cmd, timeout=60.0)

    @staticmethod
    def _result(stdout: str) -> dict[str, Any]:
        with contextlib.suppress(json.JSONDecodeError, AttributeError):
            return json.loads(stdout).get("result") or {}
        return {}

    def parse_ref(self, stdout: str, wid: str) -> str | None:
        return self._result(stdout).get("dispatchId")

    def parse_workdir(self, stdout: str) -> Path | None:
        # `workspace` is "<repo-id>::<absolute path>".
        ws = str(self._result(stdout).get("workspace") or "")
        return Path(ws.split("::", 1)[1]) if "::" in ws else None

    def send(self, ref: str, text: str, *, defer_busy: bool = False,
             dismiss_question_after: float | None = None) -> dict[str, Any]:
        if not self.bin():
            return {"sent": False, "reason": "orca CLI not found"}
        # A worker ref is a dispatch id (ctx_…); the Coordinator's ORCA_TERMINAL_HANDLE (term_… or structworker_…) or chat
        # session (orca_session_id:…) goes as-is. Orca refuses mail to a bot's chat without an explicit --type.
        to = f"dispatch:{ref}" if ref.startswith("ctx_") else ref
        res = run_cmd(self._cmd("send") + ["--to", to, "--type", "status", "--subject", "superagent", "--body", text, "--json"],
                      timeout=30.0)
        # Sent by a supervised worker, Orca files the mail as a note on the worker's task: exit 0, no mail, nobody
        # woken. Unsent leaves the post for watch, which mails from its own terminal.
        if self._result(res["stdout"]).get("recordedOnTask"):
            return {"sent": False, "reason": "orca filed it as a task note; left for watch", "stderr": ""}
        out: dict[str, Any] = {"sent": res["ok"], "stderr": res["stderr"].strip()[:400]}
        # Mail to a settled worker reopens it as a follow-up Dispatch with a new id; later sends, probes and stop must use it.
        new = self.parse_ref(res["stdout"], "")
        if res["ok"] and new and new != ref:
            out["new_ref"] = new
        return out

    def probe(self, worker: dict[str, Any]) -> dict[str, Any]:
        ref = worker.get("backend_ref")
        if not self.bin() or not ref:
            return {"backend_ok": False, "error": "orca CLI or dispatch id unavailable"}
        show = run_cmd(self._cmd("worker-show") + ["--dispatch", str(ref), "--json"], timeout=15.0)
        if not show["ok"]:
            return {"backend_ok": False, "error": show["stderr"].strip() or "orca worker-show failed"}
        try:
            info = json.loads(show["stdout"]).get("result") or {}
        except json.JSONDecodeError:
            return {"backend_ok": False, "error": "invalid JSON from orca worker-show"}
        info = info.get("worker") or info.get("dispatch") or info
        read = run_cmd(self._cmd("worker-read") + ["--dispatch", str(ref)], timeout=15.0)
        screen = read["stdout"] if read["ok"] else ""
        liveness = str(info.get("liveness") or info.get("state") or info.get("status") or "live").lower()
        backend_state = "live" if liveness in LIVE_STATES else "finished"
        interactive = detect_interactive_block(normalize_screen_lines(screen)[0])
        if not interactive and str(info.get("waitingOnHuman") or "").lower() in ("yes", "true", "waiting"):
            interactive = {"pattern": "orca_waiting_on_human", "line": f"waitingOnHuman={info.get('waitingOnHuman')}"}
        # After worker_done Orca keeps the last activity ("working") on a settled Dispatch; the turn has ended.
        activity = "done" if info.get("stage") == "settled" else info.get("activity")
        return probe_result(screen, backend_state=backend_state,
                            agent_status=str(activity or ("finished" if backend_state == "finished" else "working")).lower(),
                            status_msg=str(info.get("lastActivity") or ""), interactive=interactive)

    def mid_turn(self, ref: str) -> bool:
        info = self._result(run_cmd(self._cmd("worker-show") + ["--dispatch", ref, "--json"], timeout=15.0)["stdout"])
        info = info.get("worker") or info.get("dispatch") or info
        liveness = str(info.get("liveness") or info.get("state") or info.get("status") or "live").lower()
        return (liveness in LIVE_STATES and info.get("stage") != "settled"
                and str(info.get("activity") or "").lower() in ("working", "blocked"))

    def stop(self, ref: str) -> dict[str, Any]:
        out = {"stop": run_cmd(self._cmd("worker-stop") + ["--dispatch", ref, "--json"], timeout=20.0)}
        # worker-stop leaves a settled worker running (a new worktree keeps it open); only worker-release closes it.
        if self._result(out["stop"]["stdout"]).get("alreadySettled"):
            out["release"] = run_cmd(self._cmd("worker-release") + ["--dispatch", ref, "--json"], timeout=20.0)
        return out
