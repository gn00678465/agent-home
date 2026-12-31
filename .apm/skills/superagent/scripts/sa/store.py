"""Paths, locking and JSON state of one project's .superagent/<owner>-<repo>/ store."""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import fcntl  # POSIX
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt

# The CLI entry; workers and the hc watcher re-invoke it by absolute path.
SCRIPT = Path(__file__).resolve().parent.parent / "superagent.py"



def utc_now(override_iso: str | None = None) -> datetime:
    if override_iso:
        dt = datetime.fromisoformat(override_iso.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)



def iso_str(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")



def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)



def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)



def read_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default



def emit(args: argparse.Namespace, payload: dict[str, Any], summary: list[str], exit_code: int = 0) -> int:
    if getattr(args, "output", None):
        atomic_write_json(Path(args.output), payload)
        summary = [*summary, f"Output written to: {Path(args.output).resolve()}"]
    for line in summary:
        print(line)
    return exit_code


def stage_phase(repo: Repo, state: dict[str, Any], stage: str) -> str:
    """none / open / closed / archived. The close decision is only `closed` in the state entry, so a writer that
    reads state under the lock sees it; archive/<s>/ only marks a name as used once the entry is gone."""
    rec = (state.get("stages") or {}).get(stage)
    if rec is not None:
        return "closed" if rec.get("closed") else "open"
    return "archived" if repo.archive_dir(stage).exists() else "none"


def refuse_closed(args: argparse.Namespace, stage: str) -> int:
    return emit(args, {"ok": False, "error_code": "STAGE_CLOSED", "stage": stage},
                [f"Error: stage '{stage}' is closed and takes no more writes; "
                 f"`stage-close --stage {stage}` finishes archiving it."], exit_code=1)



def run_cmd(argv: list[str], cwd: Path | None = None, timeout: float = 15.0) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        return {"ok": proc.returncode == 0, "returncode": proc.returncode, "stdout": proc.stdout,
                "stderr": proc.stderr, "elapsed_sec": round(time.monotonic() - t0, 3)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"Command timed out after {timeout}s",
                "elapsed_sec": round(time.monotonic() - t0, 3)}
    except FileNotFoundError as exc:
        return {"ok": False, "returncode": 127, "stdout": "", "stderr": str(exc), "elapsed_sec": 0.0}



def hc_name(text: str) -> str:
    """hc names: 1-32 of a-z 0-9 - _."""
    name = re.sub(r"[^a-z0-9_-]+", "-", text.lower()).strip("-")
    return (name or "worker")[:32]



def default_home() -> Path | None:
    """The git repo holding this script; the home unless SUPERAGENT_HOME overrides it."""
    # Found by `.git`, not by asking git: codex's Windows sandbox runs as another user and git refuses the repo there.
    return next((p for p in SCRIPT.parents if (p / ".git").exists()), None)


def superagent_home() -> Path:
    env = os.environ.get("SUPERAGENT_HOME")
    if env:
        return Path(env).resolve()
    home = default_home()
    if home is None:
        raise RuntimeError(f"Cannot locate superagent home: {SCRIPT} is not inside a git repo; set SUPERAGENT_HOME")
    return home


def heavy_dir() -> Path:
    """Its own folder: a sandboxed worker (codex) can only lock files inside a directory it was given."""
    path = superagent_home() / ".superagent" / "heavy"
    path.mkdir(parents=True, exist_ok=True)
    return path


def worker_dirs(repo: Repo) -> list[Path]:
    """What a worker may write outside its worktree: this project's store and the shared heavy lock."""
    return [repo.dir, heavy_dir()]


_PYTHON_VER_RE = re.compile(r"Python\s+(\d+)\.(\d+)")


@functools.lru_cache(maxsize=1)
def _python3_meets_min(min_version: tuple[int, int] = (3, 10)) -> bool:
    """Return True when `python3` is on PATH and reports version >= min_version."""
    if not shutil.which("python3"):
        return False
    res = run_cmd(["python3", "--version"], timeout=5.0)
    if not res["ok"]:
        return False
    m = _PYTHON_VER_RE.search(f"{res['stdout']} {res['stderr']}")
    return bool(m and (int(m.group(1)), int(m.group(2))) >= min_version)


def runner_argv() -> list[str]:
    """How workers, hooks and the watcher run this script.

    Prefer bare `python3` (>= 3.10) on PATH over `uv run --no-cache` for faster startup and zero uv cache overhead.
    Never embed the Coordinator's `sys.executable` absolute path (breaks codex sandbox workers). Fall back to
    `uv run --no-cache` when `python3` is absent or < 3.10.
    """
    if _python3_meets_min((3, 10)):
        return ["python3"]
    if shutil.which("uv"):
        return ["uv", "run", "--no-cache"]
    return ["python3"]


def home_env_argv() -> list[str]:
    """Commands run by workers and the watcher do not inherit this shell's env, so an overridden home travels with them."""
    env = os.environ.get("SUPERAGENT_HOME")
    return ["env", f"SUPERAGENT_HOME={Path(env).resolve()}"] if env else []


def parse_remote_key(url: str) -> str | None:
    """`git@host:owner/name.git`, `https://host/group/sub/name` -> `owner-name` / `group-sub-name`."""
    url = url.strip()
    m = re.match(r"^[\w.-]+@[\w.-]+:(?P<path>.+)$", url) or re.match(r"^[a-z+]+://[^/]+/(?P<path>.+)$", url)
    if not m:
        return None
    parts = [p for p in re.sub(r"\.git/?$", "", m.group("path").strip("/")).split("/") if p]
    return "-".join(parts) if len(parts) >= 2 else None



def store_key(remote_url: str | None, folder: str) -> str:
    key = (parse_remote_key(remote_url) if remote_url else None) or folder
    return re.sub(r"[^A-Za-z0-9._-]+", "-", key).strip("-") or "repo"


def repo_key(project: Path) -> str:
    # A codex worker in a worktree reads another user's repo; refused, the key would fall back to the folder name
    # and the post would land in a different store. Reading the remote URL runs no hooks, so allow this one call.
    res = run_cmd(["git", "-c", f"safe.directory={project.as_posix()}", "-C", str(project),
                   "remote", "get-url", "origin"], timeout=5.0)
    return store_key(res["stdout"] if res["ok"] else None, project.name)



def _git_path(path: Path, *what: str) -> Path | None:
    res = run_cmd(["git", "-c", f"safe.directory={path.as_posix()}", "-C", str(path),
                   "rev-parse", "--path-format=absolute", *what], timeout=5.0)
    return Path(res["stdout"].strip()).resolve() if res["ok"] else None


def same_git_repo(a: Path, b: Path) -> bool:
    """True for one repository's main checkout and its linked worktrees; a second clone is another repository."""
    common = _git_path(a, "--git-common-dir")
    return common is not None and common == _git_path(b, "--git-common-dir")


def foreign_repo(project: Path, workdir: Path) -> Path | None:
    """The other git repository a worker would be sent into, or None. `workdir` may not exist yet."""
    at = next(p for p in (workdir, *workdir.parents) if p.is_dir())
    top = _git_path(at, "--show-toplevel")
    if top is None or same_git_repo(project, at):
        return None
    # A new worktree may sit in a repository that merely encloses the project too, such as a home folder under git.
    return None if at != workdir and project.is_relative_to(top) else top


class Refused(Exception):
    """This caller may not run the command here: (error code, message)."""


class Repo:
    """Paths of one project's superagent store."""

    # Run once, under the command's first lock: whether the caller may act can change between the check and the write.
    on_first_lock: Callable[[], None] | None = None

    def __init__(self, project: str | Path):
        self.project = Path(project).resolve()
        if not self.project.exists():
            raise FileNotFoundError(f"project path does not exist: {self.project}")
        self.home = superagent_home()
        self.key = repo_key(self.project)
        self.dir = self.home / ".superagent" / self.key
        self.config = self.dir / "config.json"
        self.members = self.dir / "members.json"
        self.state = self.dir / "state.json"
        self.board = self.dir / "board.jsonl"
        self.pushes = self.dir / "pushes.jsonl"  # one line per push attempt: what was sent and what hc saw
        self.stages = self.dir / "stages"
        self.archive = self.dir / "archive"

    def other_owner(self) -> str | None:
        """The project this store already belongs to, when that is not `self.project`. Without a remote the key is only
        the folder name, so two unrelated `app` folders would silently share one board."""
        root = read_json(self.config, {}).get("project_root") if self.config.exists() else None
        if not root or Path(root).resolve() == self.project or not Path(root).exists():
            return None
        if same_git_repo(Path(root), self.project):
            return None
        # Clones of one remote share a store on purpose.
        remotes = [run_cmd(["git", "-C", str(p), "remote", "get-url", "origin"], timeout=5.0)["ok"] for p in (root, self.project)]
        return None if all(remotes) else str(root)

    def stage_dir(self, stage: str) -> Path:
        return self.stages / stage

    def archive_dir(self, stage: str) -> Path:
        return self.archive / stage

    def load_config(self) -> dict[str, Any]:
        if not self.config.exists():
            raise FileNotFoundError(f"Missing config: {self.config}. Run `init` first.")
        return read_json(self.config, {})

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """One lock for every read-modify-write of members/state/board: workers post concurrently."""
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / ".lock", "a+b") as fh:
            if fcntl:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            else:  # pragma: no cover
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
            try:
                check, Repo.on_first_lock = Repo.on_first_lock, None
                if check:
                    check()
                yield
            finally:
                if fcntl:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                else:  # pragma: no cover
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)

    def load_members(self) -> dict[str, Any]:
        return read_json(self.members, {"router": None, "workers": {}})

    def save_members(self, members: dict[str, Any]) -> None:
        atomic_write_json(self.members, members)

    def load_state(self) -> dict[str, Any]:
        return read_json(self.state, {"version": 2, "active_stage": None, "idle_ticks": 0, "stages": {}})

    def save_state(self, state: dict[str, Any]) -> None:
        atomic_write_json(self.state, state)

    def read_board(self) -> list[dict[str, Any]]:
        if not self.board.exists():
            return []
        out = []
        for line in self.board.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out

    def append_board(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Caller holds the lock; seq is the line count + 1."""
        posts = self.read_board()
        entry = {"seq": (posts[-1]["seq"] if posts else 0) + 1, **entry}
        with self.board.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry



def ensure_home_ignored(home: Path) -> dict[str, Any]:
    probe = run_cmd(["git", "-C", str(home), "check-ignore", "-q", ".superagent/probe"], timeout=5.0)
    if probe["returncode"] == 0:
        return {"ignored": True, "added": False}
    gi = home / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.exists() else ""
    sep = "" if not text or text.endswith("\n") else "\n"
    gi.write_text(text + sep + "\n# superagent 每台機器的設定與進度\n.superagent/\n", encoding="utf-8")
    return {"ignored": True, "added": True, "gitignore": str(gi)}


def default_worktree_path(project: Path, stage: str) -> Path:
    """Default isolated worktree under <project>/.worktree/<stage> instead of a sibling of agent-home."""
    return (project / ".worktree" / hc_name(stage)).resolve()


def ensure_project_worktree_excluded(project: Path) -> dict[str, Any]:
    """Ignore .worktree/ via the repo's local .git/info/exclude so the target repo's .gitignore stays untouched."""
    probe = run_cmd(["git", "-C", str(project), "check-ignore", "-q", ".worktree/probe"], timeout=5.0)
    if probe["returncode"] == 0:
        return {"ignored": True, "added": False}
    common = run_cmd(["git", "-C", str(project), "rev-parse", "--git-common-dir"], timeout=5.0)
    if not common["ok"] or not common["stdout"].strip():
        return {"ignored": False, "added": False, "reason": common["stderr"].strip() or "not a git repo"}
    git_dir = Path(common["stdout"].strip())
    if not git_dir.is_absolute():
        git_dir = (project / git_dir).resolve()
    exclude = git_dir / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if any(ln.strip() in (".worktree", ".worktree/") for ln in text.splitlines()):
        return {"ignored": True, "added": False, "exclude": str(exclude)}
    sep = "" if not text or text.endswith("\n") else "\n"
    exclude.write_text(text + sep + "\n# superagent worktrees (local only)\n.worktree/\n", encoding="utf-8")
    return {"ignored": True, "added": True, "exclude": str(exclude)}
