#!/usr/bin/env python3
"""
Formal Verification Suite for agent-home superagent State Machine & Skill Flows
===============================================================================
Version : v2.0 (Phase 2 Gap #9 — hardened state machine)
Models  :
  1. Model A: superagent Stage Lifecycle & CLI State Machine (sa/commands.py + sa/stage.py)
  2. Model B: Cross-Skill Flow & Routing Automaton (all 8 Phase 1 skills)
  3. Model C: Static Code-vs-Spec Contract Alignment Audit (code vs SKILL.md)
Rerun   :
  python3 evals/superagent_formal_verify.py

Exhaustive explicit-state model checker (BFS reachability + safety invariants +
deadlock freedom + Tarjan SCC autonomous-livelock detection + milestone reachability).
Stdlib-only Python 3.
"""

from __future__ import annotations

import collections
import dataclasses
import itertools
import re
import sys
from pathlib import Path
from typing import Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent


# ============================================================================
# Generic Explicit-State Model Checker Engine
# ============================================================================

@dataclasses.dataclass(frozen=True)
class Transition:
    action: str
    target: object
    requires_owner: bool = False


def explore_model(
    init_state: object,
    next_fn: Callable[[object], Iterable[Transition]],
    max_states: int = 300_000,
) -> tuple[dict[object, int], dict[object, list[Transition]], dict[object, tuple[object | None, str | None]]]:
    """Full BFS state-space exploration with shortest-path parent pointers."""
    visited: dict[object, int] = {init_state: 0}
    adj: dict[object, list[Transition]] = {}
    parent: dict[object, tuple[object | None, str | None]] = {init_state: (None, None)}
    q = collections.deque([init_state])

    while q:
        s = q.popleft()
        trans = list(next_fn(s))
        adj[s] = trans
        for t in trans:
            if t.target not in visited:
                if len(visited) >= max_states:
                    raise RuntimeError(f"State space exceeded cap {max_states}")
                visited[t.target] = len(visited)
                parent[t.target] = (s, t.action)
                q.append(t.target)
    return visited, adj, parent


def trace_to(state: object, parent: dict[object, tuple[object | None, str | None]]) -> list[str]:
    actions: list[str] = []
    cur = state
    while cur is not None:
        p, act = parent[cur]
        if act is not None:
            actions.append(act)
        cur = p
    actions.reverse()
    return actions


def find_non_trivial_sccs(nodes: Iterable[object], adj: dict[object, list[object]]) -> list[list[object]]:
    """Iterative Tarjan's SCC algorithm returning all cycles (size > 1 or self-loop)."""
    index = 0
    indices: dict[object, int] = {}
    lowlink: dict[object, int] = {}
    on_stack: set[object] = set()
    stack: list[object] = []
    sccs: list[list[object]] = []

    for root in nodes:
        if root in indices:
            continue
        call_stack: list[tuple[object, int]] = [(root, 0)]
        indices[root] = lowlink[root] = index
        index += 1
        stack.append(root)
        on_stack.add(root)

        while call_stack:
            v, i = call_stack[-1]
            neighbors = adj.get(v, [])
            if i < len(neighbors):
                call_stack[-1] = (v, i + 1)
                w = neighbors[i]
                if w not in indices:
                    indices[w] = lowlink[w] = index
                    index += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0))
                elif w in on_stack:
                    if indices[w] < lowlink[v]:
                        lowlink[v] = indices[w]
            else:
                call_stack.pop()
                if call_stack:
                    pv = call_stack[-1][0]
                    if lowlink[v] < lowlink[pv]:
                        lowlink[pv] = lowlink[v]
                if lowlink[v] == indices[v]:
                    comp: list[object] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    if len(comp) > 1 or (len(comp) == 1 and comp[0] in adj.get(comp[0], [])):
                        sccs.append(comp)
    return sccs


# ============================================================================
# Model A: superagent Stage Lifecycle & CLI State Machine (Gap #9 Fixed)
# ============================================================================

MAX_ROUNDS = 2            # DEFAULT_MAX_REVIEW_ROUNDS
MAX_RESETS = 1            # bounded for finite-state checking; the cap itself is what matters
MAX_DISPATCHES_PER_ROUND = 2  # one below the real cap: enough for a retry and for hitting the limit
MAX_EXCEPTION_ROUNDS = 3  # cap + 1 extra round bound for finite-state checking
MAX_ATTEMPTS = 2          # bounded for finite-state checking
MAX_PROBES = 2            # cross-model checks per stage, over all attempts; the default is 1, a project may allow more


@dataclasses.dataclass(frozen=True)
class StageState:
    phase: str                  # none | open | closed | archived
    status: str                 # none | briefing | round | round_limit | halted
    round: int                  # 0..MAX_EXCEPTION_ROUNDS
    attempt: int                # 0..MAX_ATTEMPTS
    reset_count: int            # 0..MAX_RESETS
    dispatch_count: int         # 0..MAX_DISPATCHES_PER_ROUND (per round, reset on next-round / reset-stage)
    used_acks: frozenset[str]   # ack tokens used in current attempt
    live_workers: bool          # active/ready worker exists
    checker: bool               # that worker (or reservation) is the cross-model checker, not a writer
    reservation: bool           # in-flight dispatch reservation (pending_dispatches)
    reservation_orphaned: bool  # dispatch crashed (SIGKILL/KeyboardInterrupt) leaving orphan reservation
    gate_inflight: bool         # verify-gate --commit started (snapshot taken, awaiting lock commit)
    gate_snap_stale: bool       # dispatch_seq/state changed after gate-begin
    contract_locked: bool       # a writer was dispatched, so the Proof Contract has a recorded hash
    proved: bool                # a passing proof exists for the current commit
    risk_high: bool             # the project's rules want the cross-model check for the current commit
    probes: int                 # 0..MAX_PROBES cross-model checks that gave a verdict
    verdict: str                # none | pass | fail (on the current change) | pass_old | fail_old (the change is different since)
    probe_ready: bool           # a gate passed everything except the cross-model check
    user_visible: bool          # --user-visible marked (monotonic: cannot unmark)
    acceptance_valid: bool      # acceptance.json matches current commit
    gate_pass: bool             # last verify-gate --commit passed
    gate_round: int             # round of last_gate
    gate_attempt: int           # attempt of last_gate
    gate_by_owner: bool         # the Owner let this commit through without a clean cross-model check
    worktree_exists: bool       # linked worktree present on disk
    worktree_dirty: bool        # uncommitted files in worktree
    wt_remove_blocked: bool     # transient OS/file lock blocking git worktree remove
    kept_worktree: bool         # Owner explicitly passed --keep-worktree on stage-close
    pr_exists: bool             # PR opened on GitHub
    pr_redline_ack: bool        # Owner Red-Line Approval granted for PR
    pr_merged: bool             # Owner confirmed PR merged


def _has_reservation_reaping() -> bool:
    stage_py = (REPO_ROOT / ".apm/skills/superagent/scripts/sa/stage.py").read_text(encoding="utf-8")
    return "def reap_stale_reservations" in stage_py


HAS_RESERVATION_REAPING = _has_reservation_reaping()


def gate_closable(s: StageState) -> bool:
    return s.gate_pass and s.gate_round == s.round and s.gate_attempt == s.attempt


def stopped_status(s: StageState) -> bool:
    return s.status in ("halted", "round_limit")


def stage_close_next(s: StageState) -> Iterable[Transition]:
    # 11. stage-close (SPEC-01: stopped_status checked FIRST -> always requires --owner-ack;
    #     S5: dirty/wt-fail guarded on BOTH normal and --owner-ack)
    can_close_precond = (
        not s.live_workers
        and not s.reservation
    )
    if can_close_precond:
        if not stopped_status(s) and gate_closable(s):
            if not s.worktree_dirty:
                yield Transition(
                    "stage-close(wt-remove-ok->archived)",
                    dataclasses.replace(s, phase="archived", worktree_exists=False, worktree_dirty=False),
                    requires_owner=True,
                )
                yield Transition(
                    "stage-close(crash-mid-tidy)",
                    dataclasses.replace(s, phase="closed"),
                    requires_owner=True,
                )
                if s.worktree_exists:
                    yield Transition(
                        "stage-close(wt-remove-fail->closed)",
                        dataclasses.replace(s, phase="closed", wt_remove_blocked=True),
                        requires_owner=True,
                    )
            else:
                yield Transition(
                    "stage-close(wt-remove-ok,--force-remove-worktree)",
                    dataclasses.replace(s, phase="archived", worktree_exists=False, worktree_dirty=False),
                    requires_owner=True,
                )
        # Abandon / stopped close ALWAYS requires non-empty --owner-ack AND respects dirty/remove-fail guards
        if not s.worktree_dirty:
            yield Transition(
                "stage-close(wt-remove-ok,--owner-ack)",
                dataclasses.replace(s, phase="archived", worktree_exists=False, worktree_dirty=False),
                requires_owner=True,
            )
            if s.worktree_exists:
                yield Transition(
                    "stage-close(--owner-ack,wt-remove-fail->closed)",
                    dataclasses.replace(s, phase="closed", wt_remove_blocked=True),
                    requires_owner=True,
                )
        else:
            yield Transition(
                "stage-close(wt-remove-ok,--owner-ack,--force-remove-worktree)",
                dataclasses.replace(s, phase="archived", worktree_exists=False, worktree_dirty=False),
                requires_owner=True,
            )


def stage_next(s: StageState) -> Iterable[Transition]:
    # --- Phase: none ---
    if s.phase == "none":
        for uv in (False, True):
            yield Transition(
                f"stage-new(uv={uv})",
                dataclasses.replace(
                    s,
                    phase="open",
                    status="briefing",
                    round=1,
                    attempt=1,
                    reset_count=0,
                    dispatch_count=0,
                    used_acks=frozenset(),
                    live_workers=False,
                    reservation=False,
                    reservation_orphaned=False,
                    gate_inflight=False,
                    gate_snap_stale=False,
                    checker=False,
                    contract_locked=False,
                    proved=False,
                    risk_high=False,
                    probes=0,
                    verdict="none",
                    probe_ready=False,
                    user_visible=uv,
                    worktree_exists=True,
                    worktree_dirty=False,
                    wt_remove_blocked=False,
                ),
            )
        return

    # --- Phase: closed (crash-mid-tidy or WORKTREE_REMOVE_FAILED retry) ---
    if s.phase == "closed":
        if s.wt_remove_blocked:
            yield Transition(
                "owner-clear-worktree-lock",
                dataclasses.replace(s, wt_remove_blocked=False),
                requires_owner=True,
            )
            yield Transition(
                "stage-close(--keep-worktree)",
                dataclasses.replace(s, phase="archived", wt_remove_blocked=False, kept_worktree=True),
                requires_owner=True,
            )
        else:
            yield Transition(
                "stage-close(wt-remove-ok->archived)",
                dataclasses.replace(s, phase="archived", worktree_exists=False, worktree_dirty=False),
            )
            if s.worktree_exists:
                yield Transition(
                    "stage-close(wt-remove-fail->stay-closed)",
                    dataclasses.replace(s, phase="closed", wt_remove_blocked=True),
                )
        return

    # --- Phase: archived (terminal) ---
    if s.phase == "archived":
        return

    # --- Phase: open ---
    # 0. In-flight reservation completion, rollback, crash, or TTL reaping
    if s.reservation_orphaned:
        if HAS_RESERVATION_REAPING:
            yield Transition(
                "reap-stale-reservation(ttl/dead-pid)",
                dataclasses.replace(
                    s,
                    reservation=False,
                    checker=False,
                    reservation_orphaned=False,
                    dispatch_count=max(0, s.dispatch_count - 1),
                ),
                requires_owner=True,
            )
        # Without reaping, orphan reservation blocks stage-close and verify-gate forever -> DEADLOCK!
        return
    if s.reservation:
        yield Transition(
            "dispatch-launch-ok",
            dataclasses.replace(s, reservation=False, live_workers=True, status="round",
                                contract_locked=s.contract_locked or not s.checker),
        )
        yield Transition(
            "dispatch-launch-fail-rollback",
            dataclasses.replace(
                s,
                reservation=False,
                checker=False,
                dispatch_count=max(0, s.dispatch_count - 1),
            ),
            requires_owner=True,  # external backend/worktree launch error requires fix before retry
        )
        yield Transition(
            "dispatch-crash(sigkill/interrupt)",
            dataclasses.replace(s, reservation_orphaned=True),
        )
        return

    # 1. mark-user-visible (monotonic, clears last_gate); nothing but the close follows a merged PR
    if s.pr_merged:
        yield from stage_close_next(s)
        return
    if not s.user_visible:
        yield Transition(
            "mark-user-visible",
            dataclasses.replace(
                s,
                user_visible=True,
                gate_pass=False,
                gate_by_owner=False,
                gate_round=0,
                gate_attempt=0,
                gate_snap_stale=s.gate_inflight or s.gate_snap_stale,
            ),
        )

    # 2. dispatch-reserve (can interleave while gate_inflight is True; invalidates gate snapshot!)
    if not stopped_status(s) and not s.live_workers and not s.reservation:
        roles = [("write", False)]
        # probe_blocker: last step, never a third one, and a second one only after a FAIL whose fix changed the code.
        if s.probe_ready and s.probes < MAX_PROBES and s.verdict in ("none", "fail_old"):
            roles.append(("check", True))
        for name, checker in roles:
            reserved = dataclasses.replace(
                s,
                reservation=True,
                checker=checker,
                probe_ready=s.probe_ready and checker,
                gate_pass=False,
                gate_by_owner=False,
                gate_round=0,
                gate_attempt=0,
                gate_snap_stale=s.gate_inflight or s.gate_snap_stale,
            )
            if s.dispatch_count < MAX_DISPATCHES_PER_ROUND:
                yield Transition(
                    f"dispatch-reserve({name},{s.dispatch_count + 1}/{MAX_DISPATCHES_PER_ROUND})",
                    dataclasses.replace(reserved, dispatch_count=s.dispatch_count + 1),
                )
            else:
                yield Transition(f"dispatch-reserve({name},--owner-ack)", reserved, requires_owner=True)

    # 3. The member finishes & closes
    if s.live_workers and s.checker:
        ended = dataclasses.replace(s, live_workers=False, checker=False)
        yield Transition("close-checker(no-report)", ended)
        for verdict in ("pass", "fail"):
            yield Transition(f"close-checker({verdict})", dataclasses.replace(ended, probes=s.probes + 1, verdict=verdict))
    elif s.live_workers:
        # A writer's commit is a different change: no earlier proof, acceptance or verdict is about it.
        moved = {"pass": "pass_old", "fail": "fail_old"}.get(s.verdict, s.verdict)
        # Without a proof the gate stops before it looks at risk, so those outcomes are one.
        for proved, risk_high, dirty in ((False, False, False), *((True, h, d) for h, d in itertools.product((False, True), repeat=2))):
            yield Transition(
                f"close-writer(proved={proved},high={risk_high},dirty={dirty})",
                dataclasses.replace(s, live_workers=False, proved=proved, risk_high=risk_high, worktree_dirty=dirty,
                                    verdict=moved, acceptance_valid=False),
            )

    # 4. The reported tests pass on this commit (--probe-unreproduced), so the problem is not there
    if s.verdict == "fail" and not s.live_workers and not s.reservation:
        yield Transition("run-reported-tests(pass)", dataclasses.replace(s, verdict="pass"))

    # 6. User-Visible Acceptance recorded by Coordinator after real deployment
    if s.user_visible and not s.acceptance_valid and not s.live_workers and not s.reservation:
        yield Transition(
            "record-acceptance(served_commit==HEAD)",
            dataclasses.replace(s, acceptance_valid=True),
        )

    # 7. Two-phase verify-gate --commit (gate-begin takes snapshot -> dispatch may interleave -> gate-commit checks snapshot)
    commands_ok = s.contract_locked and s.proved and (not s.user_visible or s.acceptance_valid)
    gate_ok = commands_ok and (s.verdict in ("pass", "none", "pass_old") if not s.risk_high else s.verdict == "pass")
    if commands_ok and not s.probe_ready and not s.live_workers and not s.gate_inflight:
        yield Transition("verify-gate(all-but-check)", dataclasses.replace(s, probe_ready=True))
    if commands_ok and not gate_ok and not s.gate_inflight and not s.live_workers and not s.reservation and not gate_closable(s):
        yield Transition(
            "verify-gate(--probe-ack)",
            dataclasses.replace(s, gate_pass=True, gate_round=s.round, gate_attempt=s.attempt, gate_by_owner=True),
            requires_owner=True,
        )
    if not s.gate_inflight and gate_ok and not gate_closable(s) and not s.live_workers:
        yield Transition(
            "verify-gate:begin(snapshot)",
            dataclasses.replace(s, gate_inflight=True, gate_snap_stale=s.reservation),
        )
    if s.gate_inflight:
        if not s.gate_snap_stale and not s.reservation and not s.live_workers:
            yield Transition(
                "verify-gate:commit(PASS)",
                dataclasses.replace(
                    s,
                    gate_inflight=False,
                    gate_snap_stale=False,
                    gate_pass=True,
                    gate_by_owner=False,
                    gate_round=s.round,
                    gate_attempt=s.attempt,
                ),
            )
        else:
            yield Transition(
                "verify-gate:commit(reject-stage_unchanged)",
                dataclasses.replace(s, gate_inflight=False, gate_snap_stale=False),
            )

    # 8. next-round (resets dispatch_count; refuses past MAX_ROUNDS without fresh --owner-ack)
    if s.status != "halted" and not s.live_workers and not s.reservation and not s.gate_inflight:
        if s.round < MAX_ROUNDS:
            yield Transition(
                f"next-round({s.round}->{s.round + 1})",
                dataclasses.replace(
                    s,
                    round=s.round + 1,
                    status="round",
                    dispatch_count=0,
                    probe_ready=False,
                    acceptance_valid=False,
                ),
            )
        else:
            if s.status != "round_limit":
                yield Transition(
                    "next-round(no-ack->ROUND_LIMIT)",
                    dataclasses.replace(s, status="round_limit"),
                )
            if s.round < MAX_EXCEPTION_ROUNDS:
                fresh_ack = f"ack_r{s.round + 1}"
                if fresh_ack not in s.used_acks:
                    yield Transition(
                        f"next-round(--owner-ack={fresh_ack})",
                        dataclasses.replace(
                            s,
                            round=s.round + 1,
                            status="round",
                            dispatch_count=0,
                            used_acks=s.used_acks | {fresh_ack},
                            probe_ready=False,
                            acceptance_valid=False,
                        ),
                        requires_owner=True,
                    )
            if s.used_acks and s.status != "round_limit":
                yield Transition(
                    "next-round(reused-ack->ROUND_LIMIT)",
                    dataclasses.replace(s, status="round_limit"),
                )

    # 9. reset-stage (resets dispatch_count; halts at MAX_RESETS)
    if not s.live_workers and not s.reservation and not s.gate_inflight:
        if s.status == "halted":
            if s.attempt < MAX_ATTEMPTS:
                yield Transition(
                    "reset-stage(--owner-ack)",
                    dataclasses.replace(
                        s,
                        status="briefing",
                        reset_count=0,
                        round=1,
                        attempt=s.attempt + 1,
                        dispatch_count=0,
                        used_acks=frozenset(),
                        contract_locked=False,
                        proved=False,
                        probe_ready=False,
                        acceptance_valid=False,
                        gate_pass=False,
                        gate_by_owner=False,
                        gate_round=0,
                        gate_attempt=0,
                    ),
                    requires_owner=True,
                )
        else:
            if s.reset_count >= MAX_RESETS:
                yield Transition(
                    "reset-stage(hit-cap->halted)",
                    dataclasses.replace(s, status="halted"),
                )
            elif s.attempt < MAX_ATTEMPTS:
                yield Transition(
                    "reset-stage(--reason)",
                    dataclasses.replace(
                        s,
                        status="briefing",
                        reset_count=s.reset_count + 1,
                        round=1,
                        attempt=s.attempt + 1,
                        dispatch_count=0,
                        used_acks=frozenset(),
                        contract_locked=False,
                        proved=False,
                        probe_ready=False,
                        acceptance_valid=False,
                        gate_pass=False,
                        gate_by_owner=False,
                        gate_round=0,
                        gate_attempt=0,
                    ),
                )

    # 10. Red-Line Approval + PR Creation + Merge
    if gate_closable(s) and not s.live_workers and not s.reservation and not s.worktree_dirty:
        if not s.pr_redline_ack:
            yield Transition(
                "owner-redline-approve-pr",
                dataclasses.replace(s, pr_redline_ack=True),
                requires_owner=True,
            )
        if s.pr_redline_ack and not s.pr_exists:
            yield Transition(
                "pull-request(create-draft)",
                dataclasses.replace(s, pr_exists=True),
            )
        if s.pr_exists and not s.pr_merged:
            yield Transition(
                "owner-merge-pr",
                dataclasses.replace(s, pr_merged=True),
                requires_owner=True,
            )

    yield from stage_close_next(s)


# ============================================================================
# Model B: Cross-Skill Flow & Routing Automaton (All 8 Phase 1 Skills)
# ============================================================================

@dataclasses.dataclass(frozen=True)
class FlowState:
    node: str
    has_unclosed_stage: bool
    is_retained_workspace: bool
    board_exit_code: int          # 0, 1 (Missing config), 2 (Other error)
    owner_approved: bool
    brake_available: bool
    ui_has_real_acceptance: bool


def flow_next(s: FlowState) -> Iterable[Transition]:
    n = s.node
    if n == "START":
        for unclosed in (False, True):
            for code in (0, 1, 2):
                yield Transition(
                    f"enter:done-or-not(unclosed={unclosed},rc={code})",
                    dataclasses.replace(s, node="DON_GATE", has_unclosed_stage=unclosed, board_exit_code=code),
                )
        for retained in (False, True):
            for code in (0, 1, 2):
                yield Transition(
                    f"enter:review-forge-fix(retained={retained},rc={code})",
                    dataclasses.replace(s, node="RF_PLAN_A", is_retained_workspace=retained, board_exit_code=code),
                )
        yield Transition("enter:be-delusional", dataclasses.replace(s, node="BD_PROPOSE", owner_approved=False))
        for avail in (True, False):
            yield Transition(
                f"enter:subtractive-engineering(brake={avail})",
                dataclasses.replace(s, node="SE_AUDIT", brake_available=avail, owner_approved=False),
            )
        for real_acc in (False, True):
            yield Transition(
                f"enter:ui-design-user-visible(real_acc={real_acc})",
                dataclasses.replace(s, node="UI_DESIGN_DONE", ui_has_real_acceptance=real_acc),
            )
        return

    if n == "DON_GATE":
        if s.board_exit_code == 0:
            if s.has_unclosed_stage:
                yield Transition("don:state1->yield-superagent", dataclasses.replace(s, node="TERM_SUPERAGENT_STATUS"))
            else:
                yield Transition("don:state2/3->progress-check", dataclasses.replace(s, node="TERM_PROGRESS_CHECK"))
        elif s.board_exit_code == 1:
            yield Transition("don:state4-missing-config->progress-check", dataclasses.replace(s, node="TERM_PROGRESS_CHECK"))
        else:
            yield Transition("don:state5-error->halt", dataclasses.replace(s, node="TERM_ERROR_REPORTED"))
        return

    if n == "RF_PLAN_A":
        if s.board_exit_code == 0:
            if s.is_retained_workspace:
                yield Transition("rf:matched-stage->hand-to-router", dataclasses.replace(s, node="TERM_RF_ROUTED_SUPERAGENT"))
            else:
                yield Transition(
                    "rf:standalone-owner-checked->fix-verify",
                    dataclasses.replace(s, node="TERM_RF_STANDALONE_VERIFIED", owner_approved=True),
                    requires_owner=True,
                )
        elif s.board_exit_code == 1:
            if s.is_retained_workspace:
                yield Transition(
                    "rf:missing-config-retained-or-ambiguous->ask-owner",
                    dataclasses.replace(s, node="TERM_RF_ASK_OWNER"),
                    requires_owner=True,
                )
            else:
                yield Transition(
                    "rf:missing-config-confirmed-standalone->fix-verify",
                    dataclasses.replace(s, node="TERM_RF_STANDALONE_VERIFIED", owner_approved=True),
                    requires_owner=True,
                )
        else:
            yield Transition("rf:query-error->ask-owner", dataclasses.replace(s, node="TERM_RF_ASK_OWNER"))
        return

    if n == "BD_PROPOSE":
        yield Transition("bd:stop-gate", dataclasses.replace(s, node="BD_STOP_GATE"))
        return
    if n == "BD_STOP_GATE":
        yield Transition(
            "bd:owner-approve->standalone",
            dataclasses.replace(s, node="TERM_BD_EXECUTED", owner_approved=True),
            requires_owner=True,
        )
        yield Transition(
            "bd:owner-approve->pstack-slice",
            dataclasses.replace(s, node="TERM_BD_HANDED_TO_PSTACK", owner_approved=True),
            requires_owner=True,
        )
        yield Transition(
            "bd:owner-reject->revise",
            dataclasses.replace(s, node="BD_PROPOSE", owner_approved=False),
            requires_owner=True,
        )
        return

    if n == "SE_AUDIT":
        if not s.brake_available:
            yield Transition("se:brake-unavailable->report-not-run", dataclasses.replace(s, node="TERM_SE_NOT_RUN"))
        else:
            yield Transition("se:brake-verdict->stop-before-dispatch", dataclasses.replace(s, node="SE_STOP_GATE"))
        return
    if n == "SE_STOP_GATE":
        yield Transition(
            "se:owner-confirm->allow-dispatch",
            dataclasses.replace(s, node="TERM_SE_APPROVED", owner_approved=True),
            requires_owner=True,
        )
        yield Transition(
            "se:owner-cancel",
            dataclasses.replace(s, node="TERM_SE_CANCELLED", owner_approved=False),
            requires_owner=True,
        )
        return

    if n == "UI_DESIGN_DONE":
        if s.ui_has_real_acceptance:
            yield Transition("ui:real-acceptance->gate-pass", dataclasses.replace(s, node="TERM_UI_GATE_PASS"))
        else:
            yield Transition("ui:design-only->gate-reject", dataclasses.replace(s, node="TERM_UI_GATE_REJECT"))
        return

    return


# ============================================================================
# Model C: Static Code-vs-Spec Contract Alignment Audit
# ============================================================================

def audit_code_vs_spec() -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []

    constants_py = (REPO_ROOT / ".apm/skills/superagent/scripts/sa/constants.py").read_text(encoding="utf-8")
    commands_py = (REPO_ROOT / ".apm/skills/superagent/scripts/sa/commands.py").read_text(encoding="utf-8")
    stage_py = (REPO_ROOT / ".apm/skills/superagent/scripts/sa/stage.py").read_text(encoding="utf-8")
    sa_md = (REPO_ROOT / ".apm/skills/superagent/SKILL.md").read_text(encoding="utf-8")
    pstack_md = (REPO_ROOT / ".apm/skills/superagent-pstack/SKILL.md").read_text(encoding="utf-8")
    rf_md = (REPO_ROOT / ".apm/skills/review-forge/SKILL.md").read_text(encoding="utf-8")
    don_md = (REPO_ROOT / ".apm/skills/done-or-not/SKILL.md").read_text(encoding="utf-8")
    pr_md = (REPO_ROOT / ".apm/skills/pull-request/SKILL.md").read_text(encoding="utf-8")
    bd_md = (REPO_ROOT / ".apm/skills/be-delusional/SKILL.md").read_text(encoding="utf-8")
    se_md = (REPO_ROOT / ".apm/skills/subtractive-engineering/SKILL.md").read_text(encoding="utf-8")
    ui_md = (REPO_ROOT / ".apm/skills/ui-design/SKILL.md").read_text(encoding="utf-8")
    glossary_md = (REPO_ROOT / "GLOSSARY.md").read_text(encoding="utf-8")

    # 1. SPEC-01: stage-close must check stopped_status FIRST and require non-empty --owner-ack
    if "if not (gate_closable(rec) or stopped_status(rec) or args.owner_ack):" in stage_py:
        findings.append({
            "id": "SPEC-01",
            "severity": "P2 (Spec-vs-Code Mismatch)",
            "location": "sa/stage.py",
            "detail": "cmd_stage_close still allows closing stopped_status stages without --owner-ack.",
        })
    if "if stopped:\n                if not owner_ack:" not in stage_py:
        findings.append({
            "id": "SPEC-01",
            "severity": "P2 (Spec-vs-Code Mismatch)",
            "location": "sa/stage.py",
            "detail": "cmd_stage_close missing stopped_status-first --owner-ack guard.",
        })

    # 2. SPEC-02 / S5: worktree remove failure must keep phase="closed" and return WORKTREE_REMOVE_FAILED
    if "WORKTREE_REMOVE_FAILED" not in stage_py or "worktrees_pending" not in stage_py:
        findings.append({
            "id": "SPEC-02",
            "severity": "P2 (Crash/Failure Recovery Gap)",
            "location": "sa/stage.py",
            "detail": "cmd_stage_close does not preserve closed phase with WORKTREE_REMOVE_FAILED on worktree removal failure.",
        })

    # 3. SPEC-03: Gap 6 non-leakage (expanded vocabulary, allows explicit prohibition context)
    phase2_patterns = [r"fallback\s*chain", r"多模型備援", r"自動降級", r"自動備援", r"自動\s*fallback"]
    prohibit_re = re.compile(r"(?:不做|禁止|絕不|不允許|不引入|no\s+auto|never)", re.I)
    for name, content in [
        ("superagent/SKILL.md", sa_md),
        ("superagent-pstack/SKILL.md", pstack_md),
        ("review-forge/SKILL.md", rf_md),
    ]:
        for ln_no, line in enumerate(content.splitlines(), 1):
            for pat in phase2_patterns:
                if re.search(pat, line, re.I) and not prohibit_re.search(line):
                    findings.append({
                        "id": "SPEC-03",
                        "severity": "P0 (Gap 6 Leakage)",
                        "location": f"{name}:{ln_no}",
                        "detail": f"Matched forbidden Gap 6 pattern `{pat}` outside prohibition context.",
                    })

    # 4. SPEC-04: disable-model-invocation: true on gated skills
    for name, content in [
        ("superagent-pstack/SKILL.md", pstack_md),
        ("done-or-not/SKILL.md", don_md),
        ("be-delusional/SKILL.md", bd_md),
        ("subtractive-engineering/SKILL.md", se_md),
    ]:
        if "disable-model-invocation: true" not in content:
            findings.append({
                "id": "SPEC-04",
                "severity": "P1 (Invocation Guard Missing)",
                "location": name,
                "detail": "Missing `disable-model-invocation: true` in frontmatter.",
            })

    # 5. SPEC-05 / SPEC-05b: Red-Line Approval consistency (--force-with-lease)
    for name, content in [
        ("GLOSSARY.md", glossary_md),
        ("superagent/SKILL.md", sa_md),
        ("pull-request/SKILL.md", pr_md),
        ("superagent-pstack/SKILL.md", pstack_md),
    ]:
        if "--force-with-lease" not in content:
            findings.append({
                "id": "SPEC-05b" if name == "superagent-pstack/SKILL.md" else "SPEC-05",
                "severity": "P2 (Red-Line Inconsistency)",
                "location": name,
                "detail": "Does not explicitly mention `--force-with-lease` in Red-Line Approval.",
            })

    # 6. SPEC-06: ui-design vs superagent acceptance separation
    if ".impeccable/review/" not in sa_md or ".impeccable/review/" not in ui_md:
        findings.append({
            "id": "SPEC-06",
            "severity": "P1 (UI Evidence Boundary Missing)",
            "location": "superagent/SKILL.md / ui-design/SKILL.md",
            "detail": "Missing explicit `.impeccable/review/` rejection for `--user-visible` acceptance.",
        })

    # 7. SPEC-07 / L2: per-round dispatch limit
    if "DEFAULT_MAX_DISPATCHES_PER_ROUND" not in constants_py or "DISPATCH_LIMIT" not in commands_py:
        findings.append({
            "id": "SPEC-07",
            "severity": "P2 (L2 Dispatch Cap Missing)",
            "location": "sa/constants.py / sa/commands.py",
            "detail": "Missing DEFAULT_MAX_DISPATCHES_PER_ROUND or DISPATCH_LIMIT enforcement.",
        })

    # 8. SPEC-08 / S3: dispatch_seq + pending_dispatches + TTL reaping
    if "dispatch_seq" not in commands_py or "dispatch_seq" not in stage_py or "pending_dispatches" not in stage_py:
        findings.append({
            "id": "SPEC-08",
            "severity": "P1 (S3 Race Protection Missing)",
            "location": "sa/commands.py / sa/stage.py",
            "detail": "Missing dispatch_seq or pending_dispatches guard in cmd_dispatch / gate_snapshot / cmd_stage_close.",
        })
    if "def reap_stale_reservations" not in stage_py:
        findings.append({
            "id": "SPEC-09",
            "severity": "P1 (Orphan Reservation Deadlock)",
            "location": "sa/stage.py / sa/commands.py",
            "detail": "Missing reap_stale_reservations() TTL/dead-pid recovery for crashed dispatches.",
        })

    return findings


# ============================================================================
# Main Runner
# ============================================================================

def main() -> int:
    print("=" * 72)
    print("FORMAL VERIFICATION REPORT: agent-home superagent (Phase 2 Gap #9)")
    print("=" * 72)

    # ---- MODEL A: superagent Stage Lifecycle ----
    init_a = StageState(
        phase="none", status="none", round=0, attempt=0, reset_count=0,
        dispatch_count=0, used_acks=frozenset(), live_workers=False, reservation=False,
        reservation_orphaned=False, gate_inflight=False, gate_snap_stale=False,
        checker=False, contract_locked=False, proved=False, risk_high=False, probes=0, verdict="none", probe_ready=False,
        user_visible=False, acceptance_valid=False, gate_pass=False,
        gate_round=0, gate_attempt=0, gate_by_owner=False, worktree_exists=False,
        worktree_dirty=False, wt_remove_blocked=False, kept_worktree=False, pr_exists=False,
        pr_redline_ack=False, pr_merged=False,
    )
    states_a, adj_a, parent_a = explore_model(init_a, stage_next)
    total_trans_a = sum(len(v) for v in adj_a.values())
    print("\n[Model A] superagent Stage Lifecycle (sa/commands.py + sa/stage.py)")
    print(f"  Reachable states     : {len(states_a):,}")
    print(f"  Total transitions    : {total_trans_a:,}")
    print(f"  Reservation reaping  : {HAS_RESERVATION_REAPING}")

    # S5 path check: any transition dropping worktree_exists into archived must be an explicit wt-remove-ok event
    s5_bad_edge = None
    for u, ts in adj_a.items():
        for t in ts:
            v = t.target
            if u.phase != "archived" and v.phase == "archived":
                if u.worktree_exists and not v.worktree_exists and "wt-remove-ok" not in t.action:
                    s5_bad_edge = (u, t.action)
                    break
        if s5_bad_edge:
            break

    invariants_a: dict[str, Callable[[StageState], bool]] = {
        "S1_NoUnapprovedPR": lambda s: (not s.pr_exists) or s.pr_redline_ack,
        "S2_SingleRoundException": lambda s: (s.round <= MAX_ROUNDS) or (len(s.used_acks) >= s.round - MAX_ROUNDS),
        "S3_NoPrematureGatePass": lambda s: (not gate_closable(s)) or (
            not s.live_workers and not s.reservation and s.contract_locked and s.proved
            and (not s.user_visible or s.acceptance_valid)
        ),
        "S4_ClosedNoLiveWorkers": lambda s: (s.phase not in ("closed", "archived")) or (
            not s.live_workers and not s.reservation
        ),
        "S5_NoOrphanedWorktreeOnArchive": lambda s: (
            (s.phase != "archived") or (not s.worktree_exists) or s.kept_worktree
        ),
        "S11_AtMostTwoCrossModelChecks": lambda s: s.probes + int(s.checker) <= MAX_PROBES,
        "S12_CheckOnlyAfterTheCommandsPass": lambda s: (not s.checker) or (s.contract_locked and s.proved),
        "S13_HighRiskNeedsACleanCheckOrTheOwner": lambda s: (
            (not gate_closable(s)) or (not s.risk_high) or s.verdict == "pass" or s.gate_by_owner
        ),
        "S14_AFoundProblemBlocks": lambda s: (not gate_closable(s)) or s.verdict not in ("fail", "fail_old") or s.gate_by_owner,
    }

    print("\n  Safety Invariants:")
    a_failures = 0
    for name, pred in invariants_a.items():
        violating = next((s for s in states_a if not pred(s)), None)
        if violating is None and not (name == "S5_NoOrphanedWorktreeOnArchive" and s5_bad_edge):
            print(f"    [PASS] {name}")
        else:
            if name == "S5_NoOrphanedWorktreeOnArchive" and s5_bad_edge:
                tr = trace_to(s5_bad_edge[0], parent_a) + [s5_bad_edge[1]]
            else:
                tr = trace_to(violating, parent_a)
            print(f"    [FAIL] {name} — counterexample ({len(tr)} steps): {' -> '.join(tr)}")
            a_failures += 1

    deadlocks_a = [s for s, ts in adj_a.items() if s.phase != "archived" and len(ts) == 0]
    print("\n  Liveness & Cycle Checks:")
    if not deadlocks_a:
        print("    [PASS] L1_DeadlockFreedom (0 unexpected deadlocks)")
    else:
        tr = trace_to(deadlocks_a[0], parent_a)
        print(f"    [FAIL] L1_DeadlockFreedom ({len(deadlocks_a)} deadlocks; example: {' -> '.join(tr)})")
        a_failures += 1

    auto_adj_a = {
        s: [t.target for t in ts if not t.requires_owner]
        for s, ts in adj_a.items()
    }
    auto_sccs_a = find_non_trivial_sccs(states_a.keys(), auto_adj_a)
    if not auto_sccs_a:
        print("    [PASS] L2_NoAutonomousInfiniteLoop (0 autonomous cycles)")
    else:
        sample = auto_sccs_a[0]
        sample_set = set(sample)
        cycle_actions = sorted({
            t.action for u in sample for t in adj_a[u]
            if not t.requires_owner and t.target in sample_set
        })
        print(f"    [FAIL] L2_NoAutonomousInfiniteLoop ({len(auto_sccs_a)} autonomous SCCs; "
              f"sample size={len(sample)}, actions={cycle_actions[:8]})")
        a_failures += 1

    # M4: True reachability from a phase=="closed" state to an archived state with worktree removed
    closed_states = [s for s in states_a if s.phase == "closed"]
    m4_recovered = False
    if closed_states:
        q = collections.deque(closed_states)
        seen_closed = set(closed_states)
        while q:
            cur = q.popleft()
            if cur.phase == "archived" and not cur.worktree_exists:
                m4_recovered = True
                break
            for t in adj_a.get(cur, []):
                if t.target not in seen_closed:
                    seen_closed.add(t.target)
                    q.append(t.target)

    milestones_a = {
        "M6_LowRiskMergedWithoutACheck": any(s.pr_merged and not s.risk_high and s.probes == 0 for s in states_a),
        "M7_SecondCheckAfterAFix": any(s.probes == 2 and s.verdict == "pass" and gate_closable(s) for s in states_a),
        "M1_PRCreatedAndMerged": any(s.pr_exists and s.pr_merged and s.phase == "archived" for s in states_a),
        "M2_SingleRoundExceptionUsed": any(s.round == MAX_ROUNDS + 1 and len(s.used_acks) == 1 for s in states_a),
        "M3_HaltedAndOwnerResumed": any(s.attempt == 2 and s.status == "briefing" for s in states_a),
        "M4_CrashMidTidyRecovered": m4_recovered,
        "M5_TwoPhaseGateRaceRejected": any(
            t.action == "verify-gate:commit(reject-stage_unchanged)" for ts in adj_a.values() for t in ts
        ),
    }
    for mname, ok in milestones_a.items():
        print(f"    [{'PASS' if ok else 'FAIL'}] {mname}")
        if not ok:
            a_failures += 1

    # ---- MODEL B: Cross-Skill Flow Automaton ----
    init_b = FlowState(
        node="START", has_unclosed_stage=False, is_retained_workspace=False,
        board_exit_code=0, owner_approved=False, brake_available=True,
        ui_has_real_acceptance=False,
    )
    states_b, adj_b, parent_b = explore_model(init_b, flow_next)
    total_trans_b = sum(len(v) for v in adj_b.values())
    print("\n[Model B] Cross-Skill Flow & Routing Automaton (8 Phase 1 Skills)")
    print(f"  Reachable states     : {len(states_b):,}")
    print(f"  Total transitions    : {total_trans_b:,}")

    invariants_b: dict[str, Callable[[FlowState], bool]] = {
        "S6_DoneOrNotYieldsWhenUnclosed": lambda s: not (
            s.node == "TERM_PROGRESS_CHECK" and s.board_exit_code == 0 and s.has_unclosed_stage
        ),
        "S7_ReviewForgeNeverEditsRetainedWorkspace": lambda s: not (
            s.node == "TERM_RF_STANDALONE_VERIFIED" and s.is_retained_workspace
        ),
        "S8_PreworkStopGatesRequireOwner": lambda s: not (
            s.node in ("TERM_BD_EXECUTED", "TERM_BD_HANDED_TO_PSTACK", "TERM_SE_APPROVED")
            and not s.owner_approved
        ),
        "S9_UnavailableBrakeNeverPasses": lambda s: not (
            s.node == "TERM_SE_APPROVED" and not s.brake_available
        ),
        "S10_UIDesignOnlyNeverPassesUserVisibleGate": lambda s: not (
            s.node == "TERM_UI_GATE_PASS" and not s.ui_has_real_acceptance
        ),
    }

    print("\n  Safety Invariants:")
    b_failures = 0
    for name, pred in invariants_b.items():
        violating = next((s for s in states_b if not pred(s)), None)
        if violating is None:
            print(f"    [PASS] {name}")
        else:
            tr = trace_to(violating, parent_b)
            print(f"    [FAIL] {name} — counterexample: {' -> '.join(tr)}")
            b_failures += 1

    deadlocks_b = [s for s, ts in adj_b.items() if not s.node.startswith("TERM_") and len(ts) == 0]
    auto_adj_b = {s: [t.target for t in ts if not t.requires_owner] for s, ts in adj_b.items()}
    auto_sccs_b = find_non_trivial_sccs(states_b.keys(), auto_adj_b)
    print("\n  Liveness & Cycle Checks:")
    print(f"    [{'PASS' if not deadlocks_b else 'FAIL'}] L1_DeadlockFreedom ({len(deadlocks_b)} deadlocks)")
    print(f"    [{'PASS' if not auto_sccs_b else 'FAIL'}] L2_NoAutonomousInfiniteLoop ({len(auto_sccs_b)} autonomous cycles)")
    if deadlocks_b:
        b_failures += 1
    if auto_sccs_b:
        b_failures += 1

    # ---- MODEL C: Static Code-vs-Spec Contract Audit ----
    findings = audit_code_vs_spec()
    print("\n[Model C] Static Code-vs-Spec Contract Alignment Audit")
    print(f"  Findings: {len(findings)}")
    for f in findings:
        print(f"    - [{f['id']}] {f['severity']} @ {f['location']}")
        print(f"      {f['detail']}")

    print("\n" + "=" * 72)
    print(f"SUMMARY: Model A failures={a_failures}, Model B failures={b_failures}, "
          f"Model C findings={len(findings)}")
    print("=" * 72)
    return 0 if (a_failures == 0 and b_failures == 0 and len(findings) == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
