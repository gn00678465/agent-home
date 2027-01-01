from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VERIFY = Path(__file__).resolve().parents[1] / "assets" / "verification" / "verify.py"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout.decode("utf-8", "replace").strip()


def judge(config: str, register: str | None, row: tuple[str, str, str, str]) -> dict[str, object]:
    sha, base, head, subject = row
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        done = subprocess.run([sys.executable, str(VERIFY), "classify", "--config", config, *(["--register", register] if register else []), "--base", base, "--commit", head, "--json", str(out)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if done.returncode not in (0, 1):
            raise SystemExit(f"{sha}: {done.stderr.decode('utf-8', 'replace').strip()}")
        result = json.loads(out.read_text(encoding="utf-8"))
    return {"sha": sha, "subject": subject, "categories": result["risk"]["categories"], "flags": result["tamper_check"]["flags"],
            "recurring": result["recurring"], "probe": result["probe"]["required"], "reasons": result["risk"]["reasons"]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply a draft config.json to the last merged changes of the current repository.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--register", help="a draft replay.json whose class rules are applied too")
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--flags", action="store_true", help="also list every flag and every line a class rule matched")
    args = parser.parse_args()
    config = str(Path(args.config).resolve())
    register = str(Path(args.register).resolve()) if args.register else None
    rows = []
    for line in git("log", "--first-parent", f"-{args.count * 4}", "--format=%h%x09%p%x09%s%x09%b%x00", args.branch).split("\0"):
        parts = line.strip().split("\t")
        if len(parts) < 3 or not parts[1]:
            continue
        sha, parents, subject = parts[0], parts[1].split(), parts[2]
        if len(parents) > 1:
            rows.append((sha, parents[0], parents[1], subject))
        elif subject.endswith(")") and "(#" in subject:
            rows.append((sha, parents[0], sha, subject))
    rows = rows[:args.count]
    if not rows:
        raise SystemExit(f"{args.branch} has no merged pull request")
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        results = list(pool.map(lambda row: judge(config, register, row), rows))
    print("| commit | high-risk categories | tamper | recurring | probe | subject |\n|---|---|---|---|---|---|")
    for r in results:
        kinds = ", ".join(sorted({f["kind"] for f in r["flags"]}))
        print(f"| {r['sha']} | {', '.join(r['categories']) or '-'} | {kinds or '-'} | {', '.join(h['class'] for h in r['recurring']) or '-'} | {'yes' if r['probe'] else '-'} | {r['subject'][:60]} |")
        if args.flags:
            for f in r["flags"]:
                print(f"    {f['kind']} {f['path']}: {f['detail']}")
            for h in r["recurring"]:
                print(f"    {h['class']} {h['evidence']} ({h['count']} place(s))")
    total = len(results)
    print(f"\nhigh risk {sum(bool(r['categories']) for r in results)}/{total}, tamper {sum(bool(r['flags']) for r in results)}/{total}, "
          f"probe {sum(bool(r['probe']) for r in results)}/{total}")
    for name in ("security", "schema", "cross_module", "public_api", "core_ui"):
        print(f"{name}: {sum(name in r['categories'] for r in results)}")
    for name in sorted({h["class"] for r in results for h in r["recurring"]}):
        print(f"{name}: {sum(name in [h['class'] for h in r['recurring']] for r in results)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
