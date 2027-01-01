"""Apply draft settings to the last merged changes of the current repository, to see what they would stop."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "superagent" / "scripts" / "verify_engine.py"
CATEGORIES = ("high_risk_paths", "removed_lines")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout.decode("utf-8", "replace").strip()


def judge(draft: list[str], row: tuple[str, str, str, str]) -> dict[str, object]:
    sha, base, head, subject = row
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        done = subprocess.run([sys.executable, str(ENGINE), "classify", *draft, "--base", base, "--commit", head, "--json", str(out)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if done.returncode not in (0, 1):
            raise SystemExit(f"{sha}: {done.stderr.decode('utf-8', 'replace').strip()}")
        result = json.loads(out.read_text(encoding="utf-8"))
    return {"sha": sha, "subject": subject, "categories": result["risk"]["categories"], "flags": result["tamper_check"]["flags"],
            "recurring": result["recurring"], "probe": result["probe"]["required"], "reasons": result["risk"]["reasons"]}


def merged_changes(branch: str, count: int) -> list[tuple[str, str, str, str]]:
    rows = []
    for line in git("log", "--first-parent", f"-{count * 4}", "--format=%h%x09%p%x09%s%x00", branch).split("\0"):
        parts = line.strip().split("\t")
        if len(parts) < 3 or not parts[1]:
            continue
        sha, parents, subject = parts[0], parts[1].split(), parts[2]
        if len(parents) > 1:
            rows.append((sha, parents[0], parents[1], subject))
        elif subject.endswith(")") and "(#" in subject:
            rows.append((sha, parents[0], sha, subject))
    return rows[:count]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="a draft VERIFY.yaml (default: what each change was judged by, the preset if there was no file)")
    parser.add_argument("--register", help="a draft replay.json whose class rules are applied too")
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--flags", action="store_true", help="also list why each change is high risk, every flag and every line a class rule matched")
    args = parser.parse_args()
    draft = [x for name in ("config", "register") if getattr(args, name) for x in (f"--{name}", str(Path(getattr(args, name)).resolve()))]
    rows = merged_changes(args.branch, args.count)
    if not rows:
        raise SystemExit(f"{args.branch} has no merged pull request")
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        results = list(pool.map(lambda row: judge(draft, row), rows))
    print("| commit | high risk | tamper | recurring | probe | subject |\n|---|---|---|---|---|---|")
    for r in results:
        kinds = ", ".join(sorted({f["kind"] for f in r["flags"]}))
        print(f"| {r['sha']} | {', '.join(dict.fromkeys(r['categories'])) or '-'} | {kinds or '-'} | {', '.join(h['class'] for h in r['recurring']) or '-'} | {'yes' if r['probe'] else '-'} | {r['subject'][:60]} |")
        if args.flags:
            for reason in r["reasons"]:
                print(f"    {reason}")
            for f in r["flags"]:
                print(f"    {f['kind']} {f['path']}: {f['detail']}")
            for h in r["recurring"]:
                print(f"    {h['class']} {h['evidence']} ({h['count']} place(s))")
    total = len(results)
    print(f"\nhigh risk {sum(bool(r['categories']) for r in results)}/{total}, tamper {sum(bool(r['flags']) for r in results)}/{total}, "
          f"probe {sum(bool(r['probe']) for r in results)}/{total}")
    for name in CATEGORIES:
        print(f"{name}: {sum(name in r['categories'] for r in results)}")
    for name in sorted({h["class"] for r in results for h in r["recurring"]}):
        print(f"{name}: {sum(name in [h['class'] for h in r['recurring']] for r in results)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
