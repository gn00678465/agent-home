#!/usr/bin/env python3
"""用 TLC 窮舉 evals/tla/ 的規格：修正後要全部通過，關掉任何一項修正都要找得到反例。

需要 Java 11 以上與 tla2tools.jar（https://github.com/tlaplus/tlaplus/releases）：
    TLA2TOOLS=/path/tla2tools.jar JAVA=/path/java python3 evals/superagent_tla.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SPECS = Path(__file__).resolve().parent / "tla"
FIXES = {"RecheckInLock": True, "ResetNotified": True, "MarkSameRouter": True}
SAFETY = ["TypeOK", "INV1_OnlyTheRecordedCoordinatorWrites", "INV2_NoSilentTakeover",
          "INV3_NotifiedMeansToldToThisCoordinator"]
LIVE = "LIVE_EveryPostReachesTheCoordinator"


def teams(size: tuple[int, int, int], live: bool = False, invariants: list[str] | None = None, **off: bool) -> tuple[str, str]:
    agents, posts, takeovers = size
    names = ", ".join(f"a{i}" for i in range(agents))
    consts = {"Agents": f"{{{names}}}", "None": "None", "MaxPosts": posts, "MaxTakeovers": takeovers,
              **{k: str(v).upper() for k, v in {**FIXES, **off}.items()}}
    lines = ["SPECIFICATION Spec", "CHECK_DEADLOCK FALSE", "CONSTANTS", *(f"  {k} = {v}" for k, v in consts.items())]
    lines += [f"INVARIANT {i}" for i in (invariants or SAFETY)] + ([f"PROPERTY {LIVE}"] if live else [])
    return "Teams", "\n".join(lines)


def store(recheck: bool) -> tuple[str, str]:
    return "Store", ("SPECIFICATION Spec\nCHECK_DEADLOCK FALSE\nCONSTANTS\n  Projects = {p1, p2, p3}\n  None = None\n"
                     f"  RecheckInLock = {str(recheck).upper()}\nINVARIANT TypeOK\nINVARIANT INV4_OneProjectPerStore\n")


# (名稱, 規格, 預期違反的性質；None 是要通過)
RUNS = [
    ("修正後：3 位 agent、2 則留言、2 次接手", teams((3, 2, 2)), None),
    ("修正後：2 位 agent、3 則留言、3 次接手", teams((2, 3, 3)), None),
    ("修正後，加上最終送達", teams((2, 2, 2), live=True), None),
    ("修正後：同名資料夾", store(True), None),
    ("關掉：鎖內再確認身分", teams((2, 2, 1), RecheckInLock=False), SAFETY[1]),
    ("關掉：換人時退回通知進度", teams((2, 2, 1), ResetNotified=False), SAFETY[3]),
    ("關掉：換人後不記已通知", teams((2, 2, 1), MarkSameRouter=False), SAFETY[3]),
    ("關掉後兩項：最終送達", teams((2, 1, 1), live=True, invariants=["TypeOK"], ResetNotified=False, MarkSameRouter=False), LIVE),
    ("關掉：鎖內再確認紀錄屬於誰", store(False), "INV4_OneProjectPerStore"),
]


def check(run: tuple[str, tuple[str, str], str | None]) -> tuple[bool, str]:
    name, (module, cfg), want = run
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "run.cfg"
        config.write_text(cfg, encoding="utf-8")
        out = subprocess.run([os.environ.get("JAVA", "java"), "-XX:+UseParallelGC", "-Xmx2g", "-cp", os.environ["TLA2TOOLS"], "tlc2.TLC",
                              "-workers", "2", "-noGenerateSpecTE", "-metadir", tmp, "-config", str(config), str(SPECS / f"{module}.tla")],
                             capture_output=True, text=True, timeout=600).stdout
    broken = re.search(r"Invariant (\w+) is violated|Temporal propert(?:y (\w+) was|ies were) violated", out)
    got = broken and (broken[1] or broken[2] or LIVE)
    states = re.findall(r"([\d,]+) distinct states found", out)
    done = "Model checking completed. No error has been found." in out
    ok = done if want is None else got == want
    text = f"{'PASS' if ok else 'FAIL'}  {name}：" + (f"{states[-1]} 個狀態，無違反" if done else f"違反 {got}" if got else "TLC 沒有跑完")
    if want and got == want:
        steps = re.findall(r"^State \d+: <(\w+(?:\([^)]*\))?)", out, re.M)
        text += "\n        " + " → ".join(steps)
    return ok, text if ok else text + "\n" + out[-3000:]


def main() -> int:
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, RUNS))
    print("\n".join(text for _, text in results))
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
