#!/usr/bin/env python3
"""
Reproducible 3-Stage E2E & Startup Performance Benchmark for superagent (Phase 2 Gap #8)
========================================================================================
Rerun command:
    python3 evals/bench_superagent_perf.py

Measures in isolated temporary git repos + SUPERAGENT_HOME (zero side effects on repo):
  1. CLI startup latency: `python3` direct vs `uv run --no-cache` (cold + warm median).
  2. 3-Worker parallel probing latency (3 active workers x 100ms mock probe).
  3. Real `watch --loop` (cmd_watch) split-frequency latencies:
     - "Immediate push -> first attempt" (p50 / p95; pass bar <= 5.0s)
     - "Cooldown expiry -> retry trigger" after defer_busy with unchanged board.jsonl (p50 / p95; pass bar <= 5.0s)
     - "Event -> actual delivery" total latency
  4. 3 Parallel Stages (impl + review) E2E wall-clock comparison: `main` (before) vs `HEAD` (after).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / ".apm" / "skills" / "superagent" / "scripts"
SUPERAGENT_PY = SCRIPTS_DIR / "superagent.py"
sys.path.insert(0, str(SCRIPTS_DIR))

from sa import watch as sa_watch  # noqa: E402
from sa.board import post_message  # noqa: E402
from sa.store import Repo, atomic_write_json, iso_str, utc_now  # noqa: E402


def percentile(samples: list[float], pct: float) -> float:
    ordered = sorted(samples)
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def _init_temp_git_repo(proj: Path) -> None:
    proj.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "bench"], cwd=proj, check=True, capture_output=True)
    (proj / "README.md").write_text("bench\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=proj, check=True, capture_output=True)


def bench_startup(env: dict[str, str], runs: int = 3) -> dict[str, dict[str, float]]:
    results: dict[str, dict[str, float]] = {}
    runners: list[tuple[str, list[str]]] = [("python3", ["python3"])]
    if shutil.which("uv"):
        runners.append(("uv_no_cache", ["uv", "run", "--no-cache"]))
    for label, prefix in runners:
        times: list[float] = []
        for _ in range(runs):
            t0 = time.perf_counter()
            subprocess.run([*prefix, str(SUPERAGENT_PY), "--help"], env=env, capture_output=True, check=True)
            times.append((time.perf_counter() - t0) * 1000.0)
        results[label] = {"cold_ms": times[0], "warm_median_ms": statistics.median(times[1:] or times)}
    return results


def bench_parallel_probing(repo: Repo, n_workers: int = 3, probe_delay_s: float = 0.1) -> float:
    now_iso = iso_str(utc_now())
    with repo.lock():
        m = repo.load_members()
        for i in range(n_workers):
            wid = f"bench-w{i}"
            m.setdefault("workers", {})[wid] = {
                "id": wid, "stage": f"s{i}", "round": 1, "attempt": 1, "dispatch_seq": 1,
                "role": "impl", "kind": "write", "ade": "hc", "cli": "claude",
                "backend_ref": wid, "workdir": str(repo.project),
                "report_path": str(repo.stage_dir(f"s{i}") / f"report-{wid}.md"),
                "expected_marker": "IMPL DONE", "watch_logs": [], "status": "active",
                "started_at": now_iso, "last_progress_at": now_iso,
                "last_read_seq": 0, "last_notified_seq": 0, "alert_count": 0,
            }
        repo.save_members(m)

    def slow_probe(w, mock_probes=None):
        time.sleep(probe_delay_s)
        return {"backend_ok": True, "backend_state": "running", "agent_status": "working",
                "screen_hash": f"h-{w['id']}", "screen_lines": ["working"], "subtree_cpu_sec": 1.0,
                "pid": 123, "interactive_match": None, "process_tree": []}

    args = argparse.Namespace(project=str(repo.project), auto_nudge=False, loop=False, mock_probe=None, now=None, output=None)
    t0 = time.perf_counter()
    with mock.patch("sa.watch.probe_worker", side_effect=slow_probe):
        sa_watch.watch_tick(repo, args)
    return (time.perf_counter() - t0) * 1000.0


def bench_real_watch_loop(repo: Repo, trials: int = 3) -> dict[str, float]:
    """Run real cmd_watch(--loop) in a background thread and measure immediate + cooldown-retry p50/p95."""
    fast_poll = 0.25
    retry_cooldown = 0.60
    cfg = repo.load_config()
    cfg.setdefault("watchdog", {}).update({
        "poll_interval_sec": 180,
        "fast_poll_sec": fast_poll,
        "retry_cooldown_sec": retry_cooldown,
        "dormant_idle_ticks": 5,
    })
    atomic_write_json(repo.config, cfg)
    with repo.lock():
        m = repo.load_members()
        m["router"] = {"ade": "hc", "ref": "router-bench", "last_read_seq": 0, "last_notified_seq": 0}
        repo.save_members(m)

    immediate_samples: list[float] = []
    retry_samples: list[float] = []
    delivery_samples: list[float] = []

    trial_state: dict[str, float | int] = {"attempt": 0, "t_event": 0.0, "t_first": 0.0}
    delivered_ev = threading.Event()
    stop_ev = threading.Event()

    def fake_notify(ade, ref, text, **kwargs):
        now_t = time.perf_counter()
        trial_state["attempt"] = int(trial_state["attempt"]) + 1
        if trial_state["attempt"] == 1:
            trial_state["t_first"] = now_t
            immediate_samples.append(now_t - float(trial_state["t_event"]))
            return {"sent": False, "reason": "defer_busy"}
        cooldown_exp = float(trial_state["t_first"]) + retry_cooldown
        retry_samples.append(max(0.0, now_t - cooldown_exp))
        delivery_samples.append(now_t - float(trial_state["t_event"]))
        delivered_ev.set()
        return {"sent": True}

    def fake_probe(w, mock_probes=None):
        return {"backend_ok": True, "backend_state": "running", "agent_status": "working",
                "screen_hash": "ok", "screen_lines": ["ok"], "subtree_cpu_sec": 1.0,
                "pid": 123, "interactive_match": None, "process_tree": []}

    orig_sleep = time.sleep

    def interruptible_sleep(sec: float) -> None:
        if stop_ev.wait(timeout=sec):
            raise SystemExit(0)

    watch_args = argparse.Namespace(project=str(repo.project), auto_nudge=False, loop=True, mock_probe=None, now=None, output=None)
    with mock.patch("sa.watch.notify", side_effect=fake_notify), \
            mock.patch("sa.watch.probe_worker", side_effect=fake_probe), \
            mock.patch("sa.watch.time.sleep", side_effect=interruptible_sleep):
        th = threading.Thread(target=lambda: _run_watch_quiet(watch_args), daemon=True)
        th.start()
        orig_sleep(0.15)  # let initial heavy watch_tick finish and enter fast loop

        for i in range(trials):
            delivered_ev.clear()
            trial_state["attempt"] = 0
            with mock.patch("sa.board.notify", return_value={"sent": False, "reason": "defer_busy"}):
                trial_state["t_event"] = time.perf_counter()
                post_message(repo, "bench-w0", ["router"], "ask", f"loop-trial-{i}")
            assert delivered_ev.wait(timeout=5.0), f"watch --loop did not deliver trial {i} within 5s"

        stop_ev.set()
        th.join(timeout=2.0)

    return {
        "immediate_p50_s": percentile(immediate_samples, 50),
        "immediate_p95_s": percentile(immediate_samples, 95),
        "retry_p50_s": percentile(retry_samples, 50),
        "retry_p95_s": percentile(retry_samples, 95),
        "delivery_p50_s": percentile(delivery_samples, 50),
        "delivery_p95_s": percentile(delivery_samples, 95),
    }


def _run_watch_quiet(args: argparse.Namespace) -> None:
    try:
        sa_watch.cmd_watch(args)
    except SystemExit:
        pass


def _run_3_parallel_stages_e2e(script_path: Path, use_with_default_roles: bool) -> float:
    """Measure total wall-clock for 3 parallel Stages (impl + review setup, dry-run dispatch, board)."""
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        proj = td / "proj"
        home = td / "home"
        _init_temp_git_repo(proj)
        home.mkdir()
        env = {**os.environ, "SUPERAGENT_HOME": str(home)}

        def cli(*a: str) -> None:
            subprocess.run(["python3", str(script_path), *a, "--project", str(proj)],
                           env=env, check=True, capture_output=True)

        t0 = time.perf_counter()
        cli("init", "--use-defaults")
        if use_with_default_roles:
            cli("stage-new", "--stage", "s0", "--goal", "g0", "--with-default-roles", "--confirm")
        else:
            cli("stage-new", "--stage", "s0", "--goal", "g0")
            cli("set-role", "--stage", "s0", "--role", "impl", "--kind", "write", "--confirm")
            cli("set-role", "--stage", "s0", "--role", "review", "--kind", "review", "--confirm")

        def run_stage(idx: int) -> None:
            st = f"s{idx}"
            if idx > 0:
                if use_with_default_roles:
                    cli("stage-new", "--stage", st, "--goal", f"g{idx}", "--with-default-roles")
                else:
                    cli("stage-new", "--stage", st, "--goal", f"g{idx}")
                    cli("set-role", "--stage", st, "--role", "impl", "--kind", "write", "--confirm")
                    cli("set-role", "--stage", st, "--role", "review", "--kind", "review", "--confirm")
            cli("dispatch", "--stage", st, "--role", "impl", "--dry-run")
            cli("dispatch", "--stage", st, "--role", "review", "--dry-run")

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(run_stage, [0, 1, 2]))
        cli("board")
        return time.perf_counter() - t0


def bench_before_vs_after_3stages() -> tuple[float | None, float]:
    """Compare 3 parallel Stages (impl + review) wall-clock on `main` vs current HEAD."""
    after_s = _run_3_parallel_stages_e2e(SUPERAGENT_PY, use_with_default_roles=True)
    before_s: float | None = None
    with tempfile.TemporaryDirectory() as td_str:
        wt_main = Path(td_str) / "main_wt"
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "worktree", "add", "--detach", str(wt_main), "main"],
            capture_output=True, text=True,
        )
        if res.returncode == 0:
            try:
                main_script = wt_main / ".apm" / "skills" / "superagent" / "scripts" / "superagent.py"
                if main_script.is_file():
                    before_s = _run_3_parallel_stages_e2e(main_script, use_with_default_roles=False)
            finally:
                subprocess.run(["git", "-C", str(REPO_ROOT), "worktree", "remove", "--force", str(wt_main)],
                               capture_output=True)
    return before_s, after_s


def main() -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        proj = td / "proj"
        home = td / "home"
        _init_temp_git_repo(proj)
        home.mkdir()
        env = {**os.environ, "SUPERAGENT_HOME": str(home)}
        subprocess.run(["python3", str(SUPERAGENT_PY), "init", "--project", str(proj), "--use-defaults"],
                       env=env, check=True, capture_output=True)
        for i in range(3):
            flags = ["--with-default-roles", "--confirm"] if i == 0 else ["--with-default-roles"]
            subprocess.run(["python3", str(SUPERAGENT_PY), "stage-new", "--project", str(proj),
                            "--stage", f"s{i}", "--goal", f"goal {i}", *flags],
                           env=env, check=True, capture_output=True)

        os.environ["SUPERAGENT_HOME"] = str(home)
        repo = Repo(proj)
        startup = bench_startup(env)
        probe_ms = bench_parallel_probing(repo, n_workers=3, probe_delay_s=0.1)
        loop_lat = bench_real_watch_loop(repo, trials=3)

    before_s, after_s = bench_before_vs_after_3stages()

    print("=" * 72)
    print("SUPERAGENT PHASE 2 PERFORMANCE BENCHMARK (Gap #8)")
    print("=" * 72)
    for k, v in startup.items():
        print(f"  Startup [{k:11s}] : cold={v['cold_ms']:.1f}ms, warm_median={v['warm_median_ms']:.1f}ms")
    print(f"  3-Worker parallel probe (3x100ms)  : {probe_ms:.1f}ms (serial baseline >= 300ms)")
    print(f"  watch --loop immediate -> 1st try  : p50={loop_lat['immediate_p50_s']:.3f}s, p95={loop_lat['immediate_p95_s']:.3f}s (bar <= 5.0s)")
    print(f"  watch --loop cooldown -> retry     : p50={loop_lat['retry_p50_s']:.3f}s, p95={loop_lat['retry_p95_s']:.3f}s (bar <= 5.0s)")
    print(f"  watch --loop event -> delivery     : p50={loop_lat['delivery_p50_s']:.3f}s, p95={loop_lat['delivery_p95_s']:.3f}s")
    if before_s is not None:
        delta_pct = ((after_s - before_s) / before_s) * 100.0
        print(f"  3-Stage parallel E2E (impl+review) : main={before_s:.3f}s -> HEAD={after_s:.3f}s ({delta_pct:+.1f}%)")
    else:
        print(f"  3-Stage parallel E2E (impl+review) : HEAD={after_s:.3f}s (main baseline unavailable)")

    non_degrading = (before_s is None) or (after_s <= before_s * 1.05)
    ok = (
        probe_ms < 250.0
        and loop_lat["immediate_p95_s"] <= 5.0
        and loop_lat["retry_p95_s"] <= 5.0
        and non_degrading
    )
    print(f"  BENCHMARK VERDICT                  : {'PASS' if ok else 'FAIL'}")
    print("=" * 72)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
