"""Shared constants: screen heuristics, choices and defaults."""

from __future__ import annotations

import re

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

VOLATILE_LINE_RES = [
    re.compile(r"^\s*[✻✶✳✢●·•]?\s*(Brewed|Sketching|Sautéed|Crunched|Churned|Worked|Thinking|Running)\b.*\d+[ms]", re.I),
    re.compile(r"Cache\s+\d+%\s+\d+:\d+", re.I),
    re.compile(r"\b\d+(\.\d+)?k/\d+(\.\d+)?[mk]\b", re.I),
    re.compile(r"^\s*[─━═\-]{10,}\s*$"),
    re.compile(r"\b5h:\s*[●○]+|\b7d:\s*[●○]+"),
]

INTERACTIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("permission_prompt", re.compile(r"Do you want to proceed|Allow once|Allow for this session|Permission required|Approve this", re.I)),
    ("yn_prompt", re.compile(r"\[y/N\]|\[Y/n\]|\(y/n\)|Press Enter to continue", re.I)),
    ("trust_or_auth", re.compile(r"Do you trust the files|trust this folder|trust the contents|one you trust|Adding a new directory|New MCP server found|Hooks need review|Please login|Sign in to|Enter password|Enter passphrase", re.I)),
    ("quota_or_rate_limit", re.compile(r"rate limit|quota exceeded|usage limit|hit your limit|overloaded|try again at", re.I)),
]

PLACEHOLDER_RE = re.compile(r"<(?:SHA|commit SHA|結束碼|工作目錄|絕對路徑|階段)>|\bTBD\b|\bPLACEHOLDER\b")


CLI_CHOICES = ["claude", "codex", "agy"]


# "none" pins a model that has no effort setting (Orca rejects any effort for claude haiku); it is never passed on.
EFFORT_CHOICES = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]

# Role names are free (the Coordinator names them per task); a role is a worker id prefix, so keep it hc-safe.
ROLE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,23}")
ROLE_KINDS = ["write", "review"]

POST_KINDS = ["brief", "done", "ask", "answer", "note", "alert", "ruling"]

ROUTER = "router"

WATCHER = "watch"

DEFAULT_WATCHDOG = {
    "poll_interval_sec": 180,
    "fast_poll_sec": 2.0,
    "retry_cooldown_sec": 10.0,
    "marker_grace_sec": 30.0,
    "max_probe_workers": 8,
    "state_stall_sec": 180,
    "prompt_stall_sec": 120,
    "silent_hang_sec": 600,
    "cpu_delta_epsilon_sec": 0.5,
    "repeat_cooldown_sec": 600,
    "max_alerts": 3,
    "dormant_idle_ticks": 5,
}

# Fields a new role inherits from its kind. Writing and checking default to different vendors so the check is cross-model.
# dispatch refuses an empty model/effort: an unpinned role inherits whatever the CLI defaults to that day.
DEFAULT_KINDS = {
    "write": {"ade": "hc", "cli": "claude", "model": "opus", "effort": "high"},
    "review": {"ade": "hc", "cli": "codex", "model": "gpt-6.1-terra", "effort": "high"},
}

DEFAULT_MAX_STAGE_RESETS = 2

# Round n = one write pass (impl in round 1, fix after); no round past the cap, reset instead.
DEFAULT_MAX_REVIEW_ROUNDS = 2
ROUND_LIMIT_STATUS = "round_limit"

# Cross-model checks per stage, counted apart from rounds: a fix for CI or a PR comment must not use one up.
MAX_PROBES = 2

# Max dispatches per (stage, attempt, round, role) before requiring Owner --owner-ack (prevents autonomous dispatch loops).
DEFAULT_MAX_DISPATCHES_PER_ROUND = 3

# One heavy command at a time per store, started only with this much memory free: several test suites at once can exhaust it.
HEAVY_MIN_FREE_MB = 6144
HEAVY_POLL_SEC = 1.0

# Round 1 logs have no prefix (or r1_); round n >= 2 writes r<n>_*.log, as in the fix brief template.
ROUND_LOG_RE = re.compile(r"r(\d+)_")
