"""Run one heavy command (build, test suite, static analysis) at a time for every project of this store.

The lock lives in the store, not the user profile: Codex's Windows sandbox runs as another user, so a per-user file
would give its workers a second lock.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, BinaryIO

from .constants import HEAVY_MIN_FREE_MB, HEAVY_POLL_SEC
from .store import fcntl, iso_str, superagent_home, utc_now

if fcntl is None:  # pragma: no cover - POSIX never gets here
    import msvcrt

HELD_ENV = "SUPERAGENT_HEAVY_HELD"
EXIT_WAIT_TIMEOUT = 75


def _try_lock(fh: BinaryIO) -> bool:
    try:
        if fcntl:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return False
    return True


def _unlock(fh: BinaryIO) -> None:
    if fcntl:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    else:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def free_mb() -> int | None:
    """Available physical memory, or None where the platform offers no cheap answer."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        *((n, ctypes.c_ulonglong) for n in ("total", "avail", "page_total", "page_avail",
                                                            "virt_total", "virt_avail", "virt_ext"))]
        st = Status(length=ctypes.sizeof(Status))
        return st.avail // (1 << 20) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) else None
    with contextlib.suppress(OSError, ValueError, IndexError):
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    return None


def _die_with_children() -> None:
    """Windows: put this process in a kill-on-close job, so its tests end when it does.

    Killing the holder frees its file lock at once; without the job its test processes would keep running next to the
    next holder's. POSIX needs none of this: children inherit the locked descriptor and keep the lock until they exit.
    """
    if sys.platform != "win32":
        return
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong), ("flags", wintypes.DWORD),
                    ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("active", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6), ("process_mem", ctypes.c_size_t),
                    ("job_mem", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    info = Extended()
    info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    job = k32.CreateJobObjectW(None, None)  # never closed here: the kernel closes it when this process ends
    if not (job and k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and k32.AssignProcessToJobObject(job, k32.GetCurrentProcess())):
        raise OSError(f"cannot tie child processes to this one (winerror {ctypes.get_last_error()})")


def cmd_heavy(args: argparse.Namespace) -> int:
    argv = args.argv[1:] if args.argv[:1] == ["--"] else list(args.argv)
    if not argv:
        print("Error: no command; usage: heavy --project <repo> -- <command> [args...]", file=sys.stderr)
        return 2
    argv[0] = shutil.which(argv[0]) or argv[0]
    if os.environ.get(HELD_ENV):
        # A script already running under the lock calls heavy again: taking the lock twice would wait on itself.
        return subprocess.run(argv).returncode
    root = superagent_home() / ".superagent"
    root.mkdir(parents=True, exist_ok=True)
    owner_file = root / "heavy.owner"
    start = time.monotonic()
    with open(root / "heavy.lock", "a+b") as fh:
        said = None
        while True:
            if _try_lock(fh):
                mem = free_mb()
                if mem is None or mem >= HEAVY_MIN_FREE_MB:
                    break
                _unlock(fh)
                why, detail = "memory", f"only {mem} MB free, need {HEAVY_MIN_FREE_MB}"
            else:
                why, detail = "lock", "another heavy command is running"
                with contextlib.suppress(OSError):
                    detail += f": {owner_file.read_text(encoding='utf-8').strip()}"
            if time.monotonic() - start > args.wait_timeout:
                print(f"Error [HEAVY_WAIT_TIMEOUT]: waited {args.wait_timeout:g}s; {detail}. Nothing ran.", file=sys.stderr)
                return EXIT_WAIT_TIMEOUT
            if why != said:
                print(f"heavy: waiting, {detail}", file=sys.stderr, flush=True)
                said = why
            time.sleep(HEAVY_POLL_SEC)
        waited = time.monotonic() - start
        shown = subprocess.list2cmdline(args.argv)[:300]
        with contextlib.suppress(OSError):
            owner_file.write_text(f"pid {os.getpid()} since {iso_str(utc_now())} in {Path.cwd()}: {shown}\n", encoding="utf-8")
        _die_with_children()
        popen: dict[str, Any] = ({"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == "win32"
                                 else {"pass_fds": (fh.fileno(),)})
        if sys.platform != "win32":
            os.nice(10)
        ran = time.monotonic()
        code = subprocess.run(argv, env={**os.environ, HELD_ENV: "1"}, **popen).returncode
        entry = {"at": iso_str(utc_now()), "project": str(Path(args.project).resolve()), "cwd": str(Path.cwd()), "cmd": shown,
                 "wait_sec": round(waited, 1), "run_sec": round(time.monotonic() - ran, 1), "exit": code}
        with contextlib.suppress(OSError), open(root / "heavy.jsonl", "a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return code

