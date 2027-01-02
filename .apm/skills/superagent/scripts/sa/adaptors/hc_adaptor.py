"""herdr-core (hc): background terminals with screen reads, process trees and typed-in notices."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import time
from typing import Any

from ..clis import build_cli_argv
from ..procs import inspect_process_tree
from ..screen import probe_result
from ..store import run_cmd
from .base import Adaptor, LaunchPlan, LaunchRequest


class HcAdaptor(Adaptor):
    name = "hc"
    passes_cli_args = True
    quick_status = True

    def bin(self) -> str | None:
        return shutil.which("hc") or shutil.which("herdr-core")

    def get(self, ref: str) -> dict[str, Any] | None:
        res = run_cmd([self.bin() or "hc", "get", ref], timeout=10.0)
        if not res["ok"]:
            return None
        with contextlib.suppress(json.JSONDecodeError):
            return json.loads(res["stdout"])
        return None

    def detect_router(self) -> dict[str, Any] | None:
        hc_id = os.environ.get("HC_TERMINAL_ID")
        if not (hc_id and self.bin()):
            return None
        info = self.get(hc_id) or {}
        return {"ade": self.name, "ref": hc_id, "herdr_space": (info.get("labels") or {}).get("herdr.space")}

    def run_background(self, name: str, cwd: str, argv: list[str], *, label: str | None = None,
                       notify: bool = True) -> list[str]:
        # --outlive-parent: without it the worker dies when the Coordinator's terminal closes.
        cmd = [self.bin() or "hc", "run", "--bg", "--name", name, "--cwd", cwd, "--outlive-parent"]
        cmd += [] if notify else ["--no-notify"]
        cmd += ["--label", label] if label else []
        return [*cmd, "--", *argv]

    def launch(self, req: LaunchRequest) -> LaunchPlan:
        short_prompt = f"讀 {req.prompt_file} 並照做。"
        # Without a herdr.space label the terminal stays hidden from the Herdr window.
        label = f"herdr.space={req.herdr_space}" if req.herdr_space else None
        argv = build_cli_argv(req.cli, short_prompt, req.extra_dirs, req.model, req.effort, req.settings_file)
        # hc names are unique per machine, worker ids only per project; the prompt path tells the projects apart.
        name = f"{req.wid[:25]}-{hashlib.sha1(str(req.prompt_file).encode()).hexdigest()[:6]}"
        return LaunchPlan(command=self.run_background(name, str(req.workdir), argv, label=label), terminal=name)

    def parse_ref(self, stdout: str, wid: str) -> str | None:
        with contextlib.suppress(json.JSONDecodeError, AttributeError):
            return json.loads(stdout.strip()).get("address") or wid
        return wid

    def is_live(self, ref: str) -> bool:
        return (self.get(ref) or {}).get("state") == "live"

    def send(self, ref: str, text: str, *, defer_busy: bool = False,
             dismiss_question_after: float | None = None) -> dict[str, Any]:
        hbin = self.bin()
        if not hbin:
            return {"sent": False, "reason": "hc not found"}
        info = (self.get(ref) or {}) if defer_busy or dismiss_question_after is not None else {}
        st = info.get("status") or {}
        dismissed = False
        if (dismiss_question_after is not None and st.get("state") == "blocked" and st.get("kind") == "question"
                and time.time() - int(info.get("status_ms") or 0) / 1000 >= dismiss_question_after):
            # Owner's choice: an open question refuses every push (a Coordinator once sat in one for 12 hours while its
            # worker's posts bounced), so Esc declines it. Permission dialogs are never touched.
            run_cmd([hbin, "keys", ref, "esc"], timeout=10.0)
            dismissed = True
            for _ in range(20):
                time.sleep(0.5)
                st = (self.get(ref) or {}).get("status") or {}
                if st.get("state") != "blocked":
                    break
        # A paste into a running turn is queued until it ends and arrives a turn late; watch pushes it once idle.
        # Not `hc send --if`: it takes only idle|working, and Claude Code sits at `done` after a turn.
        # After a dismissal the declined turn is still running: queue behind it rather than wait another tick.
        if defer_busy and st.get("state") == "working" and not dismissed:
            return {"sent": False, "reason": "target working; left for watch", "status": "working"}
        # hc send waits up to ~60s for a person's unfinished draft in that terminal.
        res = run_cmd([hbin, "send", "--json", ref, text], timeout=90.0)
        out: dict[str, Any] = {}
        with contextlib.suppress(json.JSONDecodeError):
            out = json.loads(res["stdout"]) or {}
        # Exit 0 is not delivery: a paste into an overlay such as Claude Code's ctrl+o transcript is dropped
        # and hc reports started=false (None: the program reports no status, so the exit code is all there is).
        err = res["stderr"].strip() or (json.dumps(out["error"]) if out.get("error") else "")
        return {"sent": res["ok"] and out.get("started") is not False, "status": out.get("status"),
                "started": out.get("started"), "stderr": err[:400], **({"dismissed": "question"} if dismissed else {})}

    def probe(self, worker: dict[str, Any]) -> dict[str, Any]:
        ref = worker.get("backend_ref")
        if not self.bin() or not ref:
            return {"backend_ok": False, "error": "hc or backend_ref unavailable"}
        info = self.get(ref)
        if info is None:
            return {"backend_ok": False, "error": f"hc get {ref} failed"}
        read = run_cmd([self.bin() or "hc", "read", "--lines", "0", ref], timeout=10.0)
        root_pid = (info.get("foreground") or {}).get("pid") or info.get("pid")
        st = info.get("status") or {}
        return probe_result(read["stdout"] if read["ok"] else "", backend_state=info.get("state", "live"),
                            agent_status=st.get("state") or ("finished" if info.get("state") == "finished" else "working"),
                            status_msg=st.get("msg", ""), exit_code=info.get("exit_code"), pid=root_pid,
                            process_tree=inspect_process_tree(root_pid), status_ms=info.get("status_ms"))

    def mid_turn(self, ref: str) -> bool:
        # Not probe()'s agent_status: that one reads `working` for a program that reports no status at all.
        info = self.get(ref) or {}
        return info.get("state") != "finished" and (info.get("status") or {}).get("state") in ("working", "blocked")

    def stop(self, ref: str) -> dict[str, Any]:
        hbin = self.bin() or "hc"
        return {"kill": run_cmd([hbin, "kill", ref], timeout=8.0), "rm": run_cmd([hbin, "rm", ref], timeout=8.0)}
