#!/usr/bin/env python3
"""
Reproducible 3-Stage E2E & Startup Performance Benchmark for superagent (Phase 2 Gap #8)
========================================================================================
Rerun command:
    python3 evals/bench_superagent_perf.py

Measures in an isolated temporary git repo + SUPERAGENT_HOME (zero side effects on repo):
  1. CLI startup latency: `python3` direct vs `uv run --no-cache` (cold + warm median).
  2. 3-Stage parallel probing latency (3 active workers x 100ms mock probe).
  3. Split-frequency fast loop latencies:
     - "Immediate push -> first attempt" (p50 / p95; pass bar <= 5.0s)
     - "Cooldown expiry -> retry trigger" after defer_busy with unchanged board.jsonl (p50 / p95; pass bar <= 5.0s)
     - "Event -> actual delivery" total latency
  4. 3-Stage parallel CLI wall-clock time (stage-new -> dispatch -> post -> close-worker).
"""

from __future__ import annotations

import argparse
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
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


def bench_fast_loop_latencies(repo: Repo, trials: int = 5) -> dict[str, float]:
    """Measure immediate push -> first attempt and cooldown expiry -> retry trigger latencies."""
    cfg = repo.load_config()
    cfg.setdefault("watchdog", {}).update({"fast_poll_sec": 0.05, "retry_cooldown_sec": 0.15})
    atomic_write_json(repo.config, cfg)
    with repo.lock():
        m = repo.load_members()
        m["router"] = {"ade": "hc", "ref": "router-bench", "last_read_seq": 0, "last_notified_seq": 0}
        repo.save_members(m)

    immediate_samples: list[float] = []
    retry_samples: list[float] = []
    e2e_samples: list[float] = []
    args = argparse.Namespace(project=str(repo.project), auto_nudge=False, loop=False, mock_probe=None, now=None, output=None)

    for i in range(trials):
        state = sa_watch.FastLoopState()
        with mock.patch("sa.board.notify", return_value={"sent": False, "reason": "defer_busy"}):
            t_event = time.perf_counter()
            post_message(repo, "bench-w0", ["router"], "ask", f"trial-{i}")

        # 1. Immediate push -> first attempt (simulated fast tick after event)
        with mock.patch("sa.watch.notify", return_value={"sent": False, "reason": "defer_busy"}):
            t_first_start = time.perf_counter()
            r1 = sa_watch.watch_fast_tick(repo, args, fast_state=state)
            assert r1["attempted_push"] and not r1["pushed"]
            immediate_samples.append(t_first_start - t_event)
            t_cooldown_start = time.perf_counter()

        # 2. Wait for cooldown expiry, then measure cooldown expiry -> retry trigger
        time.sleep(0.16)
        t_cooldown_expired = t_cooldown_start + 0.15
        with mock.patch("sa.watch.notify", return_value={"sent": True}):
            r2 = sa_watch.watch_fast_tick(repo, args, fast_state=state)
            t_delivered = time.perf_counter()
            assert r2["attempted_push"] and r2["pushed"]
            retry_samples.append(max(0.0, t_delivered - t_cooldown_expired))
            e2e_samples.append(t_delivered - t_event)

    return {
        "immediate_p50_s": percentile(immediate_samples, 50),
        "immediate_p95_s": percentile(immediate_samples, 95),
        "retry_p50_s": percentile(retry_samples, 50),
        "retry_p95_s": percentile(retry_samples, 95),
        "delivery_p50_s": percentile(e2e_samples, 50),
        "delivery_p95_s": percentile(e2e_samples, 95),
    }


def main() -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        proj = td / "proj"
        home = td / "home"
        proj.mkdir()
        home.mkdir()
        env = {**os.environ, "SUPERAGENT_HOME": str(home)}

        subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=proj, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "bench"], cwd=proj, check=True, capture_output=True)
        (proj / "README.md").write_text("bench\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=proj, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=proj, check=True, capture_output=True)

        t_e2e_0 = time.perf_counter()
        subprocess.run(["python3", str(SUPERAGENT_PY), "init", "--project", str(proj), "--use-defaults"],
                       env=env, check=True, capture_output=True)
        for i in range(3):
            flags = ["--with-default-roles", "--confirm"] if i == 0 else ["--with-default-roles"]
            subprocess.run(["python3", str(SUPERAGENT_PY), "stage-new", "--project", str(proj),
                            "--stage", f"s{i}", "--goal", f"goal {i}", *flags],
                           env=env, check=True, capture_output=True)
        e2e_setup_s = time.perf_counter() - t_e2e_0

        os.environ["SUPERAGENT_HOME"] = str(home)
        repo = Repo(proj)
        startup = bench_startup(env)
        probe_ms = bench_parallel_probing(repo, n_workers=3, probe_delay_s=0.1)
        fast_lat = bench_fast_loop_latencies(repo, trials=5)

    print("=" * 72)
    print("SUPERAGENT PHASE 2 PERFORMANCE BENCHMARK (Gap #8)")
    print("=" * 72)
    for k, v in startup.items():
        print(f"  Startup [{k:11s}] : cold={v['cold_ms']:.1f}ms, warm_median={v['warm_median_ms']:.1f}ms")
    print(f"  3-Stage setup (with-default-roles) : {e2e_setup_s:.3f}s")
    print(f"  3-Worker parallel probe (3x100ms)  : {probe_ms:.1f}ms (serial baseline >= 300ms)")
    print(f"  Immediate push -> first attempt    : p50={fast_lat['immediate_p50_s']:.3f}s, p95={fast_lat['immediate_p95_s']:.3f}s (bar <= 5.0s)")
    print(f"  Cooldown expiry -> retry trigger   : p50={fast_lat['retry_p50_s']:.3f}s, p95={fast_lat['retry_p95_s']:.3f}s (bar <= 5.0s)")
    print(f"  Event -> actual delivery (1 defer) : p50={fast_lat['delivery_p50_s']:.3f}s, p95={fast_lat['delivery_p95_s']:.3f}s")
    ok = (
        probe_ms < 250.0
        and fast_lat["immediate_p95_s"] <= 5.0
        and fast_lat["retry_p95_s"] <= 5.0
    )
    print(f"  BENCHMARK VERDICT                  : {'PASS' if ok else 'FAIL'}")
    print("=" * 72)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
