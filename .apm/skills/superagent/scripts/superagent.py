#!/usr/bin/env python3
"""Superagent: board-based Coordinator-Member orchestration over herdr-core, Orca or native subagents.

Stdlib-only Python 3 (>= 3.10). Invoke via `python3` (preferred when >= 3.10) or `uv run --no-cache`:
    python3 <skill-dir>/scripts/superagent.py <subcommand> --project <repo> ...

All state lives in <superagent home>/.superagent/<owner>-<repo>/ (home = the git
repo holding this script, or $SUPERAGENT_HOME), never inside the target project.
"""


from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable

from sa import ade
from sa.adaptors import ADAPTORS
from sa.commands import cmd_board, cmd_close_worker, cmd_dispatch, cmd_init, cmd_post, cmd_read, cmd_set_role
from sa.constants import CLI_CHOICES, EFFORT_CHOICES, POST_KINDS, ROLE_KINDS, ROUTER
from sa.heavy import cmd_heavy
from sa.hooks import cmd_hook_stop
from sa.overview import cmd_overview
from sa.preflight import cmd_preflight
from sa.proof import cmd_amend_contract, cmd_verify_proof
from sa.stage import (cmd_mark_user_visible, cmd_next_round, cmd_reset_stage, cmd_stage_close, cmd_stage_new,
                      cmd_verify_gate)
from sa.store import Refused, Repo, emit, superagent_home
from sa.watch import cmd_diagnose, cmd_watch, cmd_watch_start

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")



# The gate under its name and the names it had before.
GATE = ("proof-gate", "verify-gate", "review-gate")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="superagent: board-based Coordinator-Member orchestration")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name: str, func: Any, help_: str, aliases: tuple[str, ...] = ()) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_, aliases=aliases)
        sp.add_argument("--project", required=True, help="Target project path (its origin decides .superagent/<owner>-<repo>)")
        sp.add_argument("--output", help="Also write the full JSON result here")
        sp.set_defaults(func=func)
        return sp

    sp = add("init", cmd_init, "Create or load .superagent/<repo>/ and attach the Coordinator endpoint")
    sp.add_argument("--use-defaults", action="store_true", help="Create the config from defaults when none exists")
    sp.add_argument("--takeover", action="store_true", help="Replace an existing live Coordinator endpoint")

    sp = add("stage-new", cmd_stage_new, "Create a stage folder and brief skeleton")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--goal", required=True)
    sp.add_argument("--base")
    sp.add_argument("--force", action="store_true")
    sp.add_argument("--user-visible", action="store_true",
                    help="The Owner sees this stage's result; proof-gate --commit then requires stages/<s>/acceptance.json")
    sp.add_argument("--with-default-roles", action="store_true",
                    help="Register the impl role from config.json kinds; the Owner approves the review role with it, for when a change needs the cross-model check")
    sp.add_argument("--confirm", action="store_true",
                    help="Owner confirmed the proposed default roles for --with-default-roles")

    sp = add("mark-user-visible", cmd_mark_user_visible, "Mark an existing stage user-visible (no unmark)")
    sp.add_argument("--stage", required=True)

    sp = add("dispatch", cmd_dispatch, "Launch a worker on its role's ADE and register it")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--role", required=True, help="A role defined for this stage (see set-role)")
    sp.add_argument("--ade", choices=list(ADAPTORS), help="Override the role's ADE")
    sp.add_argument("--cli", choices=CLI_CHOICES)
    sp.add_argument("--model")
    sp.add_argument("--effort", choices=EFFORT_CHOICES)
    sp.add_argument("--allow-cli-default", action="store_true")
    sp.add_argument("--name", help="Worker id (default <role>-<stage>)")
    sp.add_argument("--brief", help="Default: brief.md (write), or the generated cross-model check (review)")
    sp.add_argument("--report", help="Default: <stage>/report-<role>.md, then report-<role>-r2.md... (never reused)")
    sp.add_argument("--marker", help="Fallback completion marker in the report ('|' for alternatives)")
    sp.add_argument("--worktree")
    sp.add_argument("--create-worktree-branch")
    sp.add_argument("--base")
    sp.add_argument("--watch-log", action="append")
    sp.add_argument("--owner-ack", help="Owner ruling to override max_dispatches_per_round for this (stage, attempt, round, role)")
    sp.add_argument("--contract-ack", help="Owner ruling to accept a Proof Contract that changed after work started")
    sp.add_argument("--dry-run", action="store_true")

    sp = add("amend-contract", cmd_amend_contract, "Lock the edited Proof Contract again after a decision of the Owner; members keep their work")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--owner-ack", required=True, help="The Owner's own words")

    sp = add("post", cmd_post, "Append a board post and push a notice to each recipient")
    sp.add_argument("--as", dest="as_", required=True, help="Sender: router or a worker id")
    sp.add_argument("--to", required=True, help="Comma-separated: router, worker ids, or all")
    sp.add_argument("--kind", choices=POST_KINDS, default="note")
    sp.add_argument("--stage", help="Stage this post belongs to (inferred from reply_to, sender, recipients or active stage)")
    sp.add_argument("--reply-to", type=int, help="Post seq this message replies to")
    sp.add_argument("--owner-ack", help="The Owner's own words, kept with a router ruling")
    sp.add_argument("--skip-check", action="store_true", help="Workers: skip local pre-flight check on --kind done")
    sp.add_argument("--text")
    sp.add_argument("--file")
    sp.add_argument("--no-push", action="store_true")
    sp.add_argument("--dry-run", action="store_true", help="Record the post but only simulate notifications")

    sp = add("read", cmd_read, "Show unread posts for a member and advance its cursor")
    sp.add_argument("--as", dest="as_", required=True)
    sp.add_argument("--since", type=int)
    sp.add_argument("--all", action="store_true", help="Workers: include posts not addressed to them")
    sp.add_argument("--peek", action="store_true", help="Do not advance the read cursor")

    sp = add("hook-stop", cmd_hook_stop, "Stop hook for a worker's CLI: block turn end while the board expects a post")
    sp.add_argument("--as", dest="as_", required=True)

    sp = add("watch", cmd_watch, "Run one watchdog tick, or keep ticking with --loop")
    sp.add_argument("--auto-nudge", action="store_true")
    sp.add_argument("--loop", action="store_true", help="Tick every poll_interval_sec until dormant")
    sp.add_argument("--now", help="Override UTC ISO timestamp (testing)")
    sp.add_argument("--mock-probe", help="Mock probe JSON (testing)")

    sp = add("watch-start", cmd_watch_start, "Start the hc background watch loop if the Coordinator is on hc")
    sp.add_argument("--dry-run", action="store_true")

    sp = add("diagnose", cmd_diagnose, "Deep-inspect one worker (screen, logs, process tree)")
    sp.add_argument("--worker", required=True)

    sp = add("verify-proof", cmd_verify_proof, "Members: run the project's own checks in the worktree and keep the proof in the stage")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--worktree", help="Where the change is (default: the current directory)")
    sp.add_argument("--probe", action="store_true", help="Ask for the cross-model check whatever the risk")

    sp = add("proof-gate", cmd_verify_gate, "Check the report, logs, proof, risk, scope, CI, acceptance and the cross-model check of a commit",
             aliases=GATE[1:])
    sp.add_argument("--stage", required=True)
    sp.add_argument("--report", required=True)
    sp.add_argument("--marker", required=True)
    sp.add_argument("--commit")
    sp.add_argument("--logs-dir")
    sp.add_argument("--round", type=int, help="Check this round's logs (default: the stage's current round)")
    sp.add_argument("--allow-empty-logs", action="store_true")
    sp.add_argument("--owner-ack", action="append", metavar="PATH=REASON",
                    help="Owner exception for one file outside the brief's scope block; repeat per file")
    sp.add_argument("--probe-unreproduced", metavar="LOG",
                    help="The tests a failed cross-model check reported pass on this commit; LOG holds their output and ends with exit=0")
    sp.add_argument("--probe-ack", metavar="RULING", help="Owner ruling to let this commit through without a clean cross-model check")

    sp = add("next-round", cmd_next_round, "Open the next fix round; refuse past max_review_rounds")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--ruling", required=True, help="The ruling_r<n>.md that says what to fix")
    sp.add_argument("--owner-ack", help="Owner ruling to grant a single-round exception past max_review_rounds")

    sp = add("board", cmd_board, "Summarize open stages, board head and Coordinator unread")
    sp.add_argument("--stage", help="Also list this stage's workers and roles")
    sp.add_argument("--all", action="store_true", help="Also list archived stages")

    sp = add("set-role", cmd_set_role, "Create or update a stage's role; unset fields come from its kind")
    sp.add_argument("--stage", required=True, help="The stage this role belongs to")
    sp.add_argument("--role", required=True, help="Any name, e.g. impl, migration, perf-review")
    sp.add_argument("--kind", choices=ROLE_KINDS, help="Required when creating a role")
    sp.add_argument("--purpose", help="One line on what this role does, for board and the Owner")
    sp.add_argument("--confirm", action="store_true", help="The Owner accepted these values; required to create a role")
    sp.add_argument("--ade", choices=list(ADAPTORS))
    sp.add_argument("--cli", choices=CLI_CHOICES)
    sp.add_argument("--model")
    sp.add_argument("--clear-model", action="store_true")
    sp.add_argument("--effort", choices=EFFORT_CHOICES)

    sp = add("reset-stage", cmd_reset_stage, "Record a from-base redo; halt for the Owner at max_stage_resets")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--reason")
    sp.add_argument("--owner-ack")

    sp = add("stage-close", cmd_stage_close, "Archive a finished stage and remove its linked worktree(s)")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--owner-ack", help="Owner ruling to close a stage whose last proof-gate did not pass")
    sp.add_argument("--keep-worktree", action="store_true", help="Keep the stage's linked git worktree(s) instead of removing them")
    sp.add_argument("--force-remove-worktree", action="store_true", help="Force-remove dirty linked git worktree(s) on close")

    sp = add("close-worker", cmd_close_worker, "Stop a worker on its ADE and mark it closed")
    sp.add_argument("--worker", required=True)
    sp.add_argument("--remove-worktree", action="store_true")
    sp.add_argument("--skip-backend", action="store_true")

    sp = add("preflight", cmd_preflight, "Start each role once and run the commands its briefs rely on, before an unattended run")
    sp.add_argument("--worktree", help="Where the workers will run (default: the project)")
    sp.add_argument("--timeout", type=float, default=150.0, metavar="SECONDS")
    sp.add_argument("--confirm", action="store_true", help="The Owner accepted the default roles in config.json `kinds`")

    sp = add("heavy", cmd_heavy, "Run one build/test command at a time across this store's projects, waiting for the lock and free memory")
    sp.add_argument("--wait-timeout", type=float, default=2400.0, metavar="SECONDS", help="Give up waiting (exit 75; default 2400)")
    sp.add_argument("argv", nargs=argparse.REMAINDER, metavar="-- COMMAND", help="The command to run")

    # Spans every project's store, so it takes no --project.
    sp = sub.add_parser("overview", help="One line per project across all stores")
    sp.add_argument("--watch", nargs="?", const=3.0, type=float, metavar="SECONDS", help="Refresh until Ctrl+C (default 3s)")
    sp.add_argument("--detail", action="store_true", help="Expand all open stages, goals, unresolved questions and recent rulings")
    sp.add_argument("--json", action="store_true", help="Print the full JSON (one document per refresh)")
    sp.add_argument("--output", help="Also write the full JSON result here")
    sp.set_defaults(func=cmd_overview)
    return p



COORDINATOR_COMMANDS = ("stage-new", "mark-user-visible", "set-role", "dispatch", *GATE, "next-round", "reset-stage",
                        "stage-close", "close-worker", "preflight")


def admission(args: argparse.Namespace) -> Callable[[], None] | None:
    """The check that raises Refused when the command must not run here."""
    if args.command in ("overview", "heavy", "hook-stop"):  # no single store; a hook must never trap the member
        return None
    repo = Repo(args.project)
    as_router = args.command in COORDINATOR_COMMANDS or getattr(args, "as_", None) == ROUTER
    caller = ade.detect_router() if as_router else None

    def check() -> None:
        if owner := repo.other_owner():
            raise Refused("STORE_CONFLICT", f"Error [STORE_CONFLICT]: '{repo.key}' already holds the records of {owner}; nothing done.\n"
                                            f"{repo.project} has the same folder name and one of the two has no `origin`. "
                                            "Add a remote or rename the folder.")
        if caller and (conflict := ade.router_conflict(repo, caller)):
            raise Refused("ROUTER_CONFLICT", conflict)
    return check


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.output:
            target, store = Path(args.output).resolve(), (superagent_home() / ".superagent").resolve()
            # Checked before the command runs: the store holds state, members and board, and a refusal after a
            # write would report failure for an operation that already took effect.
            if target.is_relative_to(store):
                print(f"Error: --output {target} is inside the superagent store {store}; nothing done.", file=sys.stderr)
                return 1
        # Twice: now, before anything outside the lock happens, and again under the command's first lock.
        if check := admission(args):
            check()
        Repo.on_first_lock = check
        return int(args.func(args))
    except Refused as exc:
        return emit(args, {"ok": False, "error_code": exc.args[0]}, [exc.args[1]], exit_code=2)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        Repo.on_first_lock = None


if __name__ == "__main__":
    raise SystemExit(main())
