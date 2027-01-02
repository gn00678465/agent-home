"""The verification engine: judge a change, run its checks, keep and replay the register."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .change import (CASES, REPLAY, Change, UsageError, any_regex, case_files, decode, default_base, git, git_text, has_test, matches, read_blobs, resolve, rules_of,
                     split_inline)
from . import post_merge
from .engine_version import CHECKOUT, describe, local_version
from .tamper_guard import check_tamper, read_reasons
from .verify_yaml import CONFIG, EXTRAS, settings, split_clauses

PLACEHOLDER = re.compile(r"<填寫[^>]*>")
ANSWER = re.compile(r"^Recurrence-Check:\s*(\S+)\s+(?:—|--)\s+(\S.*?)\s*$", re.M)
ANNOUNCED = re.compile(r"^(\S+?)(?::\s*(\S.*?))?\s+(?:—|--)\s+(\S.*)$")
ESCAPED = re.compile(r"^Escaped:\s*(\S+)(?:\s+(?:—|--)\s+(\S.*?))?\s*$", re.M)
STATUS = ("fixed", "open", "accepted")
FOUND = ("review", "main_ci", "smoke", "later_work", "user")
TAIL_LINES = 30
# Checks that run at the same time. Most of them start a compiler or a test runner that uses several cores itself.
JOBS = max(1, min(6, (os.cpu_count() or 1) // 3))


def root_files(ref: str) -> list[str]:
    return git("ls-tree", "-z", "--name-only", ref).decode("utf-8", "surrogateescape").split("\0")


def load_rules(change: Change, override: str | None, register: str | None = None) -> tuple[dict[str, Any], dict[str, Any], str]:
    base = resolve(change.base)
    found = read_blobs(base, [CONFIG])
    source = f"{change.base}:{CONFIG}"
    if override:
        found[CONFIG], source = Path(override).read_text(encoding="utf-8"), override
    try:
        cfg, source = settings(found.get(CONFIG), root_files(base), source)
    except UsageError:
        # A change that adds VERIFY.yaml is judged by the preset that held until now; only where none fits, by its own file.
        if CONFIG in found or CONFIG not in change.status:
            raise
        cfg, source = settings(change.read([CONFIG])[CONFIG], root_files(base), f"{CONFIG} of this change ({change.base} has none yet)")
    if register:
        return cfg, read_register(Path(register).read_text(encoding="utf-8"), register), source
    return cfg, register_at(base, change.base), source


def register_at(rev: str, name: str, cwd: Path | None = None) -> dict[str, Any]:
    """The register of a commit, in the repository of `cwd`. `name` is what messages call the commit."""
    found = read_blobs(rev, [REPLAY, *case_files(rev, cwd)], cwd)
    return read_register(found.pop(REPLAY, None), f"{name}:{REPLAY}", found)


def read_register(text: str | None, source: str, files: dict[str, str] | None = None) -> dict[str, Any]:
    try:
        register = json.loads(text) if text else {}
    except ValueError as exc:
        raise UsageError(f"{source} is not valid JSON: {exc}") from None
    classes, cases = register.get("classes", {}), register.get("cases", [])
    if not isinstance(classes, dict) or not isinstance(cases, list):
        raise UsageError(f"{source} needs an object of classes and a list of cases")
    for path, content in sorted((files or {}).items()):
        try:
            case = json.loads(content)
        except ValueError as exc:
            raise UsageError(f"{path} is not valid JSON: {exc}") from None
        if not isinstance(case, dict) or not case.get("id"):
            raise UsageError(f"{path} holds no case; it needs one object with an id")
        if case["id"] != Path(path).stem:
            raise UsageError(f"{path} holds case {case['id']}; name the file after it")
        cases = [*cases, case]
    return {"classes": classes, "cases": cases}


def own_register(change: Change) -> dict[str, Any]:
    if change.commit:
        return register_at(change.commit, change.commit[:9])
    found = change.read([REPLAY, *(p.as_posix() for p in Path(CASES).glob("*.json"))])
    return read_register(found.pop(REPLAY, None), REPLAY, found)


def base_register(change: Change) -> dict[str, Any]:
    """What the change started from. The newest register also has cases the change never saw, and those are not removed by it."""
    return register_at(change.merge_base, change.merge_base[:9])


def check_register(change: Change, cfg: dict[str, Any], register: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    classes, cases = register["classes"], register["cases"]
    files = change.read(sorted({t["path"] for c in cases for t in c.get("tests", [])}))
    seen: Counter[str] = Counter()
    for case in cases:
        name = str(case.get("id") or "a case without an id")
        for key in ("problem", "pull_request", "class"):
            if not case.get(key):
                problems.append(f"{name} needs {key}" + (", or the word unknown" if key == "pull_request" else ""))
        if case.get("found") not in FOUND:
            problems.append(f"{name}: found must be one of {', '.join(FOUND)}")
        if case.get("status") not in STATUS:
            problems.append(f"{name}: status must be one of {', '.join(STATUS)}")
        if case.get("class") and case["class"] not in classes:
            problems.append(f"{name}: there is no class {case['class']}; add it to classes")
        if case.get("status") == "fixed" and not case.get("tests"):
            problems.append(f"{name} is fixed but names no test")
        if case.get("status") == "accepted" and not case.get("note"):
            problems.append(f"{name} is accepted without a note that says who decided it and why")
        for test in case.get("tests", []):
            if not has_test(files.get(test["path"], ""), test["name"], cfg):
                problems.append(f"{name}: {test['path']} has no {test['name']}")
        seen[case.get("class")] += 1
    problems += [f"two cases have the id {i}" for i, n in Counter(c.get("id") for c in cases).items() if n > 1]
    for name, entry in classes.items():
        if not entry.get("mistake"):
            problems.append(f"class {name} needs mistake: what is done wrong, in one sentence")
        rule = entry.get("rule")
        if seen[name] > 1 and not rule:
            problems.append(f"class {name} has {seen[name]} cases; give it a rule, so that the next one is stopped before the merge")
        if rule:
            problems += [f"the rule of class {name} needs {key}" for key in ("paths", "ask") if not rule.get(key)]
            try:
                re.compile(rule.get("added_lines", ""))
            except re.error as exc:
                problems.append(f"the rule of class {name}: {exc}")
    return problems


def has_inline_tests(change: Change, files: list[str], tamper: dict[str, Any]) -> bool:
    """Whether a project without test files keeps its tests in its source files."""
    if not tamper.get("inline_tests"):
        return False
    return any(split_inline(p, text, tamper)[1] for p, text in change.read([f for f in files if matches(f, tamper["source_files"])]).items())


def check_drift(change: Change, register: dict[str, Any], cfg: dict[str, Any]) -> dict[str, list[str]]:
    """Every path the project itself wrote has to match a file. A preset's path that matches nothing is normal."""
    text = change.read([CONFIG]).get(CONFIG)
    own = settings(text, root_files(change.head), CONFIG)[0]["own_paths"] if text is not None else []
    named = [(CONFIG, p) for p in own]
    for name, rule in rules_of(register).items():
        named += [(f"{REPLAY}: the rule of class {name}", p) for p in rule.get("paths", []) + rule.get("always", [])]
    files = change.files()
    problems = [f"{where} names {p}, and no file matches it; write where the code is now, or remove it"
                for where, p in dict.fromkeys(named) if not any(matches(f, [p]) for f in files)]
    warnings = [] if any(matches(f, cfg["tamper"]["test_files"]) for f in files) or has_inline_tests(change, files, cfg["tamper"]) else \
        [f"no file looks like a test to preset {cfg['preset']}; weakened tests cannot be found"]
    warnings += [f"{REPLAY}: the rule of class {name} has `run`, which nothing reads; the tests of its cases run instead"
                 for name, rule in rules_of(register).items() if rule.get("run")]
    return {"problems": problems, "warnings": warnings}


def find_recurring(change: Change, cfg: dict[str, Any], register: dict[str, Any], own: dict[str, Any]) -> list[dict[str, Any]]:
    """Classes of earlier mistakes this change comes near. `guards` are the tests that hold the class, and only those run again."""
    log = git("log", "--format=%B%x00", f"{change.merge_base}..{change.head}").decode("utf-8", "replace")
    answers = dict(ANSWER.findall(log))
    product = [p for p in sorted(change.status) if not matches(p, cfg["tamper"]["test_files"])]
    hits = []
    for name, rule in rules_of(register).items():
        paths = [p for p in product if matches(p, rule["paths"])]
        if rule.get("added_lines"):
            rx = re.compile(rule["added_lines"])
            left: Counter[str] = Counter()
            where: dict[str, str] = {}
            for p in paths:
                for line in split_inline(p, change.new.get(p, ""), cfg["tamper"])[0].split("\n"):
                    if rx.search(line):
                        left[line.strip()] += 1
                        where.setdefault(line.strip(), p)
                left.subtract(line.strip() for line in split_inline(p, change.old.get(p, ""), cfg["tamper"])[0].split("\n") if rx.search(line))
            lines = [line for line, n in left.items() if n > 0]
            evidence = f"{where[lines[0]]}: {lines[0]}" if lines else None
        else:
            lines = paths
            evidence = paths[0] if paths else None
        deciding = [p for p in product if matches(p, rule.get("always", []))]
        if deciding and not evidence:
            lines, evidence = deciding, deciding[0]
        if evidence:
            answer = answers.get(name)
            guards = [t for c in own["cases"] if c.get("class") == name and c.get("status") == "fixed" for t in c.get("tests", [])]
            hits.append({"class": name, "mistake": register["classes"][name]["mistake"], "evidence": evidence, "count": len(lines),
                         "ask": rule["ask"], "guards": guards, "answer": answer, "test": find_test(change, cfg, answer) if answer else None})
    return hits


def find_test(change: Change, cfg: dict[str, Any], answer: str) -> dict[str, str] | None:
    for name in re.findall(r"\w+", answer)[:1]:
        listing = git("grep", "-l", "-z", "-w", "-F", "-e", name, *([change.commit] if change.commit else ["--untracked"]), ok=(0, 1))
        found = [f.decode("utf-8", "surrogateescape") for f in listing.split(b"\0") if f]
        paths = [f.partition(":")[2] if change.commit else f for f in found]
        for path, text in change.read([p for p in paths if matches(p, cfg["tamper"]["test_files"] + cfg["tamper"]["source_files"])]).items():
            if has_test(split_inline(path, text, cfg["tamper"])[1], name, cfg):
                return {"path": path, "name": name}
    return None


def changed_cases(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    old = {c.get("id"): c for c in before["cases"]}
    return [c for c in after["cases"] if old.get(c.get("id")) != c]


def new_cases(change: Change) -> list[dict[str, Any]]:
    if REPLAY not in read_blobs(change.merge_base, [REPLAY]):
        print(f"{change.base} has no {REPLAY} yet; run `verify_engine.py replay` once for the whole register")
        return []
    return changed_cases(base_register(change), own_register(change))


def check_escape(change: Change, cfg: dict[str, Any], before: dict[str, Any], after: dict[str, Any]) -> str | None:
    if not cfg.get("fix_commits") or changed_cases(before, after):
        return None
    log = git("log", "--no-merges", "--format=%B%x00", f"{change.merge_base}..{change.head}").decode("utf-8", "replace")
    messages = [m.strip() for m in log.split("\0")]
    fixes = [m.split("\n")[0] for m in messages if re.search(cfg["fix_commits"], m.split("\n")[0])]
    if not fixes:
        return None
    known = {c.get("id") for c in after["cases"]}
    for name, why in ESCAPED.findall(log):
        if name in known or (name == "none" and why):
            return None
    return f"this change fixes something ({fixes[-1]})"


def assess_risk(change: Change, cfg: dict[str, Any]) -> list[dict[str, str]]:
    product = [p for p in sorted(change.status) if not matches(p, cfg["tamper"]["test_files"])]
    return [{"category": "high_risk_paths", "evidence": p} for p in product if matches(p, cfg["high_risk_paths"])] \
        + [{"category": "removed_lines", "evidence": e} for e in removed_contracts(change, cfg, product)]


def removed_contracts(change: Change, cfg: dict[str, Any], product: list[str]) -> list[str]:
    """Public functions, flags and the like that are gone. What a pattern captures is the name, so a changed description or an
    added one is no removal, and neither is a move inside one folder."""
    gone = []
    for rule in cfg["removed_lines"]:
        rx = re.compile(rule["pattern"])
        left: Counter[tuple[str, str]] = Counter()
        where: dict[tuple[str, str], str] = {}
        for p in product:
            if not matches(p, rule["paths"] or cfg["tamper"]["source_files"]):
                continue
            for side, sign in ((change.old, 1), (change.new, -1)):
                for line in split_inline(p, side.get(p, ""), cfg["tamper"])[0].split("\n"):
                    hit = None if line.lstrip().startswith(("//", "#!", "# ")) else rx.search(line)
                    if hit:
                        key = p.rpartition("/")[0], ".".join(g for g in hit.groups() if g) or line.strip()
                        left[key] += sign
                        if sign > 0:
                            where.setdefault(key, p)
        gone += [f"{where[key]} no longer has {key[1]}" for key, n in left.items() if n > 0]
    return list(dict.fromkeys(gone))


def contract_section(text: str) -> str | None:
    out: list[str] = []
    inside = fenced = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"\s*(```|~~~)", line):
            fenced = not fenced
        elif not fenced and re.match(r"#{1,6}\s", line):
            if inside:
                break
            if re.match(r"#{1,6}\s+Proof Contract\s*$", line):
                inside = True
                continue
        if inside:
            out.append(line)
    return "\n".join(out).strip() if inside else None


def clauses(change: Change, cfg: dict[str, Any]) -> list[str]:
    """The fixed words of the project's own clauses. They come from the base like every rule, so a change cannot drop one."""
    path = cfg["contract_extra"]
    if not path:
        return []
    found = read_blobs(resolve(change.base), [CONFIG, path])
    text = found.get(path) if CONFIG in found else change.read([path]).get(path)
    if text is None:
        raise UsageError(f"{CONFIG} names {path} as contract_extra, and {change.base} has no such file")
    return [w for w in (line.partition("<填寫")[0].strip() for line in split_clauses(text, path)[0].split("\n")) if re.search(r"\w", w)]


def read_contract(path: str, cfg: dict[str, Any], register: dict[str, Any], sha256: str | None, own: list[str]) -> dict[str, Any]:
    try:
        section = contract_section(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise UsageError(f"cannot read the contract: {exc}") from None
    if section is None:
        return {"sha256": None, "problems": ["there is no Proof Contract section"], "commands": [], "risk": None, "extra_protected": [], "expected": []}
    digest = hashlib.sha256(section.encode("utf-8")).hexdigest()
    blocks = {k: [x.strip() for x in v.split("\n") if x.strip() and not x.strip().startswith("#")]
              for k, v in re.findall(r"^```([\w-]+)[ \t]*\n(.*?)^```", section, re.M | re.S)}
    prose = re.sub(r"^```.*?^```[ \t]*$", "", section, flags=re.M | re.S)
    problems = []
    if PLACEHOLDER.search(section):
        problems.append(f"still to fill in: {PLACEHOLDER.search(section).group(0)}")
    if len(re.sub(r"[\s*\-:：]", "", prose)) < 20:
        problems.append("the inputs, outputs and errors are not described")
    if not blocks.get("proof-commands"):
        problems.append("proof-commands lists no command")
    risk = (blocks.get("risk") or [None])[0]
    if risk not in ("low", "high") or len(blocks["risk"]) != 1:
        problems.append("risk must be low or high")
        risk = None
    listed = set(blocks.get("protected-tests", []))
    dropped = [e["path"] for e in cfg.get("protected_tests", []) if e["path"] not in listed]
    if dropped:
        problems.append(f"protected-tests lacks {', '.join(dropped)}")
    problems += [f"a clause of this project is gone: {w}" for w in own if w not in section]
    expected, unread = read_announced(blocks.get("expected-test-changes", []))
    problems += unread
    answered = dict(re.findall(r"^([^\s:：]+)\s*[:：]\s*(\S.*)$", "\n".join(blocks.get("recurring-mistakes", [])), re.M))
    problems += [f"recurring-mistakes lacks a line \"{name}: <answer>\" ({rule['ask']})" for name, rule in rules_of(register).items() if name not in answered]
    if sha256 and sha256 != digest:
        problems.append("the contract changed after work started")
    extra = [p for p in sorted(listed) if p not in {e["path"] for e in cfg.get("protected_tests", [])}]
    return {"sha256": digest, "problems": problems, "commands": blocks.get("proof-commands", []), "risk": risk,
            "extra_protected": extra, "expected": expected}


def read_announced(lines: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    """Which existing tests the contract says will expect something else, written before the work made them fail."""
    found = [(line, ANNOUNCED.match(line)) for line in lines]
    return ([{"path": m.group(1).strip("`"), "test": (m.group(2) or "").strip("`"), "why": m.group(3)} for _, m in found if m],
            [f"expected-test-changes: {line!r} has no reason; write `<path>: <test> -- <what it will expect, and why>`" for line, m in found if not m])


def check_announced(base: str, expected: list[dict[str, str]], cfg: dict[str, Any]) -> list[str]:
    texts = read_blobs(resolve(base), sorted({e["path"] for e in expected}))
    problems = [f"expected-test-changes: {base} has no {p}" for p in dict.fromkeys(e["path"] for e in expected) if p not in texts]
    return problems + [f"expected-test-changes: {base} has no {e['test']} in {e['path']}" for e in expected if e["test"] and e["path"] in texts
                       and not has_test(split_inline(e["path"], texts[e["path"]], cfg["tamper"])[1], e["test"], cfg)]


def apply_announced(flags: list[dict[str, Any]], expected: list[dict[str, str]]) -> None:
    """An announced change is still shown and still needs its reason in a commit, but it is no surprise and raises no risk.
    Only flags that name what can be announced take part: a removed, weakened or switched-off test never does."""
    for f in flags:
        found = next((e for e in expected if "announce" in f and (e["path"], e["test"]) == (f["path"], f["announce"])), None)
        if found:
            f["expected"] = found["why"]


def surprises(flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [f for f in flags if not f.get("expected")]


def shell() -> str:
    found = shutil.which("sh")
    if not found and os.name == "nt":
        root = Path(git_text("--exec-path")).parents[2]
        found = next((str(p) for p in (root / "bin/sh.exe", root / "usr/bin/sh.exe") if p.is_file()), None)
    if not found:
        raise UsageError("sh is not on PATH")
    return found


def stop(proc: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()


RUNNING: set[subprocess.Popen[bytes]] = set()
RUNNING_LOCK = threading.Lock()


def stop_all() -> None:
    with RUNNING_LOCK:
        for proc in RUNNING:
            stop(proc)


def run_command(name: str, command: str, log: Path, cfg: dict[str, Any], folder: Path | None = None) -> dict[str, Any]:
    limit = cfg.get("timeout_sec", 1800)
    started = time.monotonic()
    error = None
    with log.open("wb") as out:
        proc = subprocess.Popen([shell(), "-c", command], stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=folder,
                                start_new_session=os.name != "nt")
        with RUNNING_LOCK:
            RUNNING.add(proc)
        try:
            code = proc.wait(timeout=limit)
            if code:
                error = f"exit {code}"
        except subprocess.TimeoutExpired:
            stop(proc)
            error = f"no result after {limit} seconds"
        except BaseException:
            stop(proc)
            raise
        finally:
            with RUNNING_LOCK:
                RUNNING.discard(proc)
    text = decode(log.read_bytes())
    nothing, something = cfg.get("ran_nothing"), cfg.get("ran_something")
    if not error and nothing and re.search(nothing, text, re.M) and not (something and re.search(something, text, re.M)):
        error = "the command ran no test"
    result = {"name": name, "run": command, "pass": error is None, "seconds": round(time.monotonic() - started, 1), "log": log.name}
    if error:
        result["error"] = error
        result["output"] = text.rstrip().split("\n")[-TAIL_LINES:]
    return result


def run_all(items: list[dict[str, str]], logs: Path, prefix: str, cfg: dict[str, Any], pool: ThreadPoolExecutor) -> Any:
    """Start every item; calling what comes back waits for them. `seconds` is how long the group took, not the sum of its steps."""
    started = time.monotonic()

    def one(number: int, item: dict[str, str]) -> tuple[dict[str, Any], float]:
        step = run_command(item["name"], item["run"], logs / f"{prefix}-{number}.log", cfg)
        lines = [f"{'ok   ' if step['pass'] else 'FAIL '} {step['name']} ({step['seconds']}s)" + (f": {step['error']}" if "error" in step else ""),
                 *(f"      {line}" for line in step.get("output", []))]
        print("\n".join(lines), flush=True)
        return step, time.monotonic()

    made = [pool.submit(one, i, item) for i, item in enumerate(items, 1)]

    def result() -> dict[str, Any]:
        done = [job.result() for job in made]
        steps = [step for step, _ in done]
        return {"pass": all(s["pass"] for s in steps), "seconds": round(max([at for _, at in done], default=started) - started, 1), "steps": steps}

    return result


def new_proof_file(folder: Path) -> Path:
    number = 1 + max([int(p.stem[6:]) for p in folder.glob("proof-*.json") if p.stem[6:].isdigit()], default=0)
    while True:
        target = folder / f"proof-{number:04d}.json"
        try:
            target.open("x").close()
            return target
        except FileExistsError:
            number += 1


def earlier_flag(folder: Path) -> str | None:
    for path in sorted(folder.glob("proof-*.json")):
        try:
            proof = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return f"{path.name} cannot be read"
        if surprises(proof["tamper_check"]["flags"]) or proof["contract"]["problems"]:
            return f"{path.name} was flagged"
    return None


def classify(change: Change, args: argparse.Namespace, contract: dict[str, Any] | None = None,
             raised: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    cfg, register, source = load_rules(change, args.config, args.register)
    own, before = own_register(change), base_register(change)
    if contract:
        cfg = {**cfg, "protected_tests": cfg.get("protected_tests", [])
               + [{"path": p, "why": "named in the contract"} for p in contract["extra_protected"]]}
    tamper = check_tamper(change, cfg, before, own)
    reasons = read_reasons(change)
    for f in tamper["flags"]:
        f["reason"] = reasons.get(f["path"])
    if contract:
        apply_announced(tamper["flags"], contract["expected"])
    elif any("announce" in f for f in tamper["flags"]):
        tamper["notes"].append("pass --contract to apply what it announced before work")
    tamper["missing_reasons"] = sorted({f["path"] for f in tamper["flags"] if not f["reason"]})
    hits = assess_risk(change, cfg)
    why = [f"{h['category']}: {h['evidence']}" for h in hits]
    if contract and contract["risk"] == "high":
        why.append("the contract says high")
    if contract and contract["problems"]:
        why.append("the contract is not complete")
    if surprises(tamper["flags"]):
        why.append("an existing test was changed or weakened, or a protected file or a model changed")
    if raised:
        why.append(f"flagged earlier: {raised}")
    recurring = find_recurring(change, cfg, register, own)
    faults = check_register(change, cfg, own)
    escape = check_escape(change, cfg, before, own)
    drift = check_drift(change, own, cfg)
    tier = "high" if why else "low"
    probe = list(why) + [f"{h['class']} is not covered by a test: {h['answer']}" for h in recurring if h["answer"] and not h["test"]] + (["asked for with --probe"] if args.probe else [])
    result = {
        "base": change.base, "merge_base": change.merge_base, "commit": change.head, "rules": source, "engine": local_version(),
        "tamper_check": tamper, "risk": {"tier": tier, "categories": [h["category"] for h in hits], "reasons": why},
        "probe": {"required": bool(probe), "reasons": probe},
        "recurring": recurring, "register": {"problems": faults, "unregistered_fix": escape}, "drift": drift,
        "rule_files": [p for p in sorted(change.status) if p in (CONFIG, REPLAY, *(cfg[k] for k in EXTRAS)) or runs_engine(change, p)],
        "pass": not tamper["missing_reasons"] and all(h["answer"] for h in recurring) and not faults and not escape
        and not drift["problems"],
    }
    return result, cfg


def runs_engine(change: Change, path: str) -> bool:
    """A workflow that checks the engine out decides which version judges the next change."""
    return path.startswith(".github/workflows/") and any(CHECKOUT in side.get(path, "") for side in (change.old, change.new))


def report(result: dict[str, Any]) -> None:
    print(f"engine: {describe(result['engine'])}")
    print(f"rules: {result['rules']}")
    print(f"risk_tier: {result['risk']['tier']}")
    for reason in result["risk"]["reasons"]:
        print(f"risk_reason: {reason}")
    for f in result["tamper_check"]["flags"]:
        print(f"tamper: {f['kind']} {f['path']} ({f['detail']}); reason: {f['reason'] or 'MISSING'}"
              + (f"; announced before work: {f['expected']}" if f.get("expected") else ""))
    for path in result["tamper_check"]["missing_reasons"]:
        print(f"fix: put the test back in {path}, or commit with the line: Test-Change-Reason: {path} -- <why>")
    for note in result["tamper_check"]["notes"]:
        print(f"note: {note}")
    for h in result["recurring"]:
        answer = f"test {h['test']['name']}" if h["test"] else h["answer"] or "MISSING"
        print(f"recurring: {h['class']} ({h['mistake']}) {h['evidence']}; {h['count']} place(s); answer: {answer}")
        if not h["answer"]:
            print(f"fix: {h['ask']} Commit with the line: Recurrence-Check: {h['class']} -- <name of the test that shows it, or why it cannot happen here>")
    for problem in result["register"]["problems"]:
        print(f"fix: {REPLAY}: {problem}")
    if result["register"]["unregistered_fix"]:
        print(f"fix: {result['register']['unregistered_fix']}. Add the problem as {CASES}/<id>.json, or commit with the line: "
              "Escaped: <id of its case>, or Escaped: none -- <why it never reached the base branch>")
    for problem in result["drift"]["problems"]:
        print(f"fix: {problem}")
    for warning in result["drift"]["warnings"]:
        print(f"warn: {warning}")
    for path in result["rule_files"]:
        print(f"rule_file: {path} (a person decides)")
    print(f"probe: {'required' if result['probe']['required'] else 'not required'}")


def write_json(path: str | None, data: dict[str, Any]) -> None:
    if path:
        partial = Path(f"{path}.part")
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(partial, path)


def finish(passed: bool) -> int:
    print(f"result: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


def cmd_contract(args: argparse.Namespace) -> int:
    change = Change(args.base, None)
    cfg, register, _ = load_rules(change, args.config, args.register)
    contract = read_contract(args.contract, cfg, register, args.contract_sha256, clauses(change, cfg))
    if not args.contract_sha256:  # later the base can have moved on, and what was locked stays as it is
        contract["problems"] += check_announced(args.base, contract["expected"], cfg)
    for problem in contract["problems"]:
        print(f"contract: {problem}")
    write_json(args.json, contract)
    return finish(not contract["problems"])


def cmd_classify(args: argparse.Namespace) -> int:
    change = Change(args.base, args.commit)
    contract = None
    if args.contract:
        rules, register, _ = load_rules(change, args.config, args.register)
        contract = read_contract(args.contract, rules, register, args.contract_sha256, clauses(change, rules))
        for problem in contract["problems"]:
            print(f"contract: {problem}")
    result, cfg = classify(change, args, contract)
    if args.since:
        since = resolve(args.since)
        changed = git("diff", "--no-renames", "--name-only", "-z", since, change.head).decode("utf-8", "replace").split("\0")
        then_text, now_text = read_blobs(since, [p for p in changed if p]), change.read([p for p in changed if p])
        tests = [p for p in changed if p and (matches(p, cfg["tamper"]["test_files"]) or split_inline(p, then_text.get(p, ""), cfg["tamper"])[1]
                                              != split_inline(p, now_text.get(p, ""), cfg["tamper"])[1])]
        then = register_at(since, since[:9])
        cases = [c["id"] for c in changed_cases(then, own_register(change)) if c.get("id")]
        result["since"] = {"commit": since, "test_files": tests, "cases": cases}
        if not tests:
            result["pass"] = False
            print(f"fix: no test changed since {since[:9]}; add the test that reproduces the problem")
        if not cases:
            result["pass"] = False
            print(f"fix: {CASES} has no new case since {since[:9]}; add the problem with its class, found: review")
    report(result)
    write_json(args.json, result)
    return finish(result["pass"])


def test_command(cfg: dict[str, Any], test: dict[str, str]) -> str:
    if not cfg.get("run_test"):
        raise UsageError(f"{CONFIG} needs run_test, the command that runs one test, with {{name}}, {{dir}} and {{path}}")
    return cfg["run_test"].replace("{name}", test["name"]).replace("{dir}", test["path"].rpartition("/")[0] or ".").replace("{path}", test["path"])


def test_commands(cfg: dict[str, Any], tests: list[dict[str, str]]) -> list[str]:
    """The commands that run these tests: one per folder where the preset can name several at once, otherwise one per test."""
    if not cfg.get("run_tests"):
        return list(dict.fromkeys(test_command(cfg, t) for t in tests))
    groups: dict[str, list[str]] = {}
    for test in tests:
        groups.setdefault(test_command({"run_test": cfg["run_tests"]}, test), []).append(test["name"])
    return [command.replace("{names}", "|".join(dict.fromkeys(names))) for command, names in groups.items()]


def replay_case(case: dict[str, Any], cfg: dict[str, Any], fixed: str, broken: str, folder: Path) -> dict[str, Any]:
    fixed, broken = (resolve(case[key]) if case.get(key) else other for key, other in (("fixed_commit", fixed), ("broken_commit", broken)))
    tree = folder / "tree"
    logs = folder / "logs"
    logs.mkdir(parents=True)
    out: dict[str, Any] = {"id": case["id"], "class": case["class"], "fixed_commit": fixed, "broken_commit": broken, "tests": [], "pass": True}
    git("worktree", "add", "--detach", "--quiet", str(tree), fixed)
    try:
        def run(stage: str) -> list[dict[str, Any]]:
            return [run_command(t["name"], test_command(cfg, t), logs / f"{stage}-{i}.log", cfg, tree) for i, t in enumerate(case["tests"])]

        after = run("fixed")
        changed = git("-C", str(tree), "diff", "--no-renames", "--name-only", "-z", broken, fixed).decode("utf-8", "surrogateescape").split("\0")

        def put_back(paths: list[str]) -> None:
            for path in paths:
                # A source file that holds its own tests goes back without them: the tests of the fix stay.
                mine = split_inline(path, decode((tree / path).read_bytes()), cfg["tamper"])[1] if (tree / path).is_file() else ""
                done = subprocess.run(["git", "-C", str(tree), "checkout", "--quiet", broken, "--", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if done.returncode:
                    (tree / path).unlink(missing_ok=True)
                elif mine and not matches(path, cfg["tamper"]["test_files"]):
                    product = split_inline(path, decode((tree / path).read_bytes()), cfg["tamper"])[0]
                    (tree / path).write_bytes(f"{product.rstrip()}\n\n{mine}\n".encode("utf-8"))

        def no_test_ran(result: dict[str, Any]) -> bool:
            text = decode((logs / result["log"]).read_bytes())
            return result["error"] == "the command ran no test" or bool(cfg.get("did_not_build") and re.search(cfg["did_not_build"], text, re.M))

        put_back([p for p in changed if p and not matches(p, cfg["tamper"]["test_files"])])
        before = run("broken")
        others = [p for p in changed if matches(p, cfg["tamper"]["source_files"]) and matches(p, cfg["tamper"]["test_files"])
                  and p not in {t["path"] for t in case["tests"]}]
        if others and any(no_test_ran(b) for b in before):
            put_back(others)
            before = run("broken-alone")
        for test, good, bad in zip(case["tests"], after, before):
            problem = None
            if not good["pass"]:
                problem = f"fails with the fix too: {good['error']}"
            elif bad["pass"]:
                problem = "passes without the fix, so it does not catch the problem"
            elif no_test_ran(bad):
                problem = "cannot run without the fix; write it against what existed before"
            out["tests"].append({**test, "fixed": good["pass"], "broken": bad["pass"], "problem": problem})
            out["pass"] = out["pass"] and problem is None
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


def merged_fixes(change: Change) -> dict[str, str]:
    found: dict[str, str] = {}
    for sha in git_text("log", "--first-parent", "--reverse", "--format=%H", resolve(change.base), "--", REPLAY, CASES).split():
        for case in register_at(sha, sha[:9])["cases"]:
            if case.get("status") == "fixed" and case.get("id"):
                found.setdefault(case["id"], sha)
    return found


def replay_all(cases: list[dict[str, Any]], cfg: dict[str, Any], change: Change, jobs: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ThreadPoolExecutor(jobs) as pool:
        merged = merged_fixes(change)
        commits = [(merged[c["id"]], f"{merged[c['id']]}^1") if c["id"] in merged else (change.head, change.merge_base) for c in cases]
        made = [pool.submit(replay_case, c, cfg, resolve(good), resolve(bad), Path(tmp) / str(i)) for i, (c, (good, bad)) in enumerate(zip(cases, commits))]
        results = []
        for job in made:
            results.append(job.result())
            for test in results[-1]["tests"]:
                print(f"{'FAIL ' if test['problem'] else 'ok   '} replay {results[-1]['id']} {test['name']}: "
                      f"{test['problem'] or 'passes with the fix, fails without it'}", flush=True)
    return {"pass": all(r["pass"] for r in results), "cases": results}


def cmd_replay(args: argparse.Namespace) -> int:
    change = Change(args.base, args.commit)
    cfg, _, _ = load_rules(change, args.config, args.register)
    register = own_register(change)
    cases = new_cases(change) if args.new else register["cases"]
    if args.case:
        cases = [c for c in cases if c.get("id") in args.case]
        if len(cases) != len(set(args.case)):
            raise UsageError(f"{REPLAY} lacks one of {', '.join(args.case)}")
    faults = check_register(change, cfg, register)
    for fault in faults:
        print(f"fix: {REPLAY}: {fault}")
    if faults:
        return finish(False)
    result = replay_all([c for c in cases if c["status"] == "fixed"], cfg, change, args.jobs)
    write_json(args.json, result)
    return finish(result["pass"])


def cmd_register(args: argparse.Namespace) -> int:
    change = Change(args.base, args.commit)
    cfg, _, _ = load_rules(change, args.config, args.register)
    register = own_register(change)
    faults = check_register(change, cfg, register)
    for name, entry in register["classes"].items():
        mine = [c for c in register["cases"] if c.get("class") == name]
        states = ", ".join(f"{n} {s}" for s, n in Counter(c.get("status") for c in mine).items())
        print(f"class: {name}: {len(mine)} case(s) ({states}); {'has a rule' if entry.get('rule') else 'no rule yet'}")
    for case in register["cases"]:
        if case.get("status") == "open":
            print(f"open: {case['id']}: {case.get('problem')}")
    if args.incident:
        mine = [c for c in register["cases"] if c.get("incident") == args.incident]
        if not mine:
            faults.append(f"no case has incident {args.incident}")
        faults += [f"{c['id']} is still open" for c in mine if c.get("status") == "open"]
    for fault in faults:
        print(f"fix: {REPLAY}: {fault}")
    write_json(args.json, {"problems": faults, **register})
    return finish(not faults)


def tree_state() -> tuple[str, bytes]:
    return resolve("HEAD"), git("status", "--porcelain", "-z")


def report_slow(proof: dict[str, Any], own: list[str], target: int) -> None:
    """A slow proof is no failure, but whoever wrote the command has to see which one it is."""
    if proof["seconds"] <= target:
        return
    steps = [s for part in ("static_check", "contract_e2e") for s in proof[part]["steps"] if s["seconds"] > target / 2]
    named = "; ".join(f"{s['name']} ({s['seconds']}s)" for s in sorted(steps, key=lambda s: -s["seconds"])) or "no single one of them is long"
    print(f"slow: these checks took {proof['seconds']:.0f} seconds, and the target is {target}: {named}")
    if any(s["run"] in own for s in steps):
        print("slow: proof-commands needs only the tests of this change, by name; leave the rest to CI")


def cmd_prove(args: argparse.Namespace) -> int:
    began = time.monotonic()
    started = tree_state()
    change = Change(args.base, None)
    branch = git_text("rev-parse", "--abbrev-ref", "HEAD").replace("/", "-")
    rules, register, _ = load_rules(change, args.config, args.register)
    folder = Path(args.out or f".verify-evidence/proof/{branch}")
    folder.mkdir(parents=True, exist_ok=True)
    contract = read_contract(args.contract, rules, register, args.contract_sha256, clauses(change, rules))
    result, cfg = classify(change, args, contract, earlier_flag(folder))

    target = new_proof_file(folder)
    logs = target.with_name(target.stem.replace("proof", "logs"))
    logs.mkdir(exist_ok=True)
    proof: dict[str, Any] = {
        "commit": started[0], "dirty": bool(started[1]), "base": change.base, "merge_base": change.merge_base,
        "finished_at": None, "engine": result["engine"], "contract": {"sha256": contract["sha256"], "problems": contract["problems"]},
        "static_check": None, "contract_e2e": None, "ui_evidence": None,
        "tamper_check": result["tamper_check"], "risk": result["risk"], "probe": result["probe"],
        "recurring": result["recurring"], "register": result["register"], "drift": result["drift"], "replay": None, "pass": False,
    }
    write_json(str(target), proof)

    os.environ["VERIFY_BASE"] = change.merge_base  # for commands that pick tests by what changed
    chosen = [e for e in cfg["contract_e2e"] if not e["paths"] or any(matches(p, e["paths"]) for p in change.status)]
    skipped = [e for e in cfg["contract_e2e"] if e not in chosen]
    for e in skipped:
        print(f"skip  {e['run']}: nothing changed in {', '.join(e['paths'])}")
    needed = [e["run"] for e in chosen] + (cfg["robust"] if result["risk"]["categories"] else [])
    for h in result["recurring"]:
        needed += test_commands(cfg, h["guards"]) + ([test_command(cfg, h["test"])] if h["test"] and h["test"] not in h["guards"] else [])
    commands = dict.fromkeys(needed + contract["commands"])
    new = [c for c in new_cases(change) if c.get("status") == "fixed" and c.get("tests")]
    replay = {"pass": True, "cases": []}
    with ThreadPoolExecutor(JOBS) as pool:
        try:
            static_done = run_all(cfg.get("static_checks", []), logs, "static", cfg, pool)
            e2e_done = run_all([{"name": c, "run": c} for c in commands], logs, "proof", cfg, pool)
            if new and not result["register"]["problems"]:
                if started[1]:
                    replay["pass"] = False
                    print(f"the new cases in {REPLAY} are replayed from a commit; commit the change and run this again")
                else:
                    replay = replay_all(new, cfg, change, max(1, JOBS // 2))
            static, e2e = static_done(), e2e_done()
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            stop_all()
            raise
    e2e["skipped"] = [e for e in skipped if e["run"] not in commands]
    for problem in contract["problems"]:
        print(f"contract: {problem}")
    moved = tree_state() != started
    if moved:
        print("the working tree changed while the checks ran; run them again")
    proof.update({
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seconds": round(time.monotonic() - began, 1), "static_check": static, "contract_e2e": e2e, "replay": replay,
        "pass": static["pass"] and e2e["pass"] and replay["pass"] and result["pass"] and not contract["problems"] and not moved,
    })
    write_json(str(target), proof)
    report(result)
    report_slow(proof, contract["commands"], cfg["target_sec"])
    print(f"proof: {target.as_posix()}" + ("; commit the change and run this again for a proof of the commit" if proof["dirty"] else ""))
    write_json(args.json, proof)
    return finish(proof["pass"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="verify_engine.py", description="Check a change by commands that pass or fail. Exit 0: pass, 1: fail, 2: wrong use or setup.")
    subs = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run: Any, text: str) -> argparse.ArgumentParser:
        sub = subs.add_parser(name, help=text, description=text)
        sub.add_argument("--base", help="the branch this change goes to (default: origin/main)")
        sub.add_argument("--config", help="use this settings file instead of the one on the base")
        sub.add_argument("--register", help="use the class rules of this file instead of those on the base")
        sub.add_argument("--json", metavar="FILE", help="also write the result to FILE")
        sub.add_argument("--probe", action="store_true", help="ask for the cross-model check whatever the risk")
        sub.set_defaults(run=run)
        return sub

    def add_contract(sub: argparse.ArgumentParser, required: bool = True) -> None:
        sub.add_argument("--contract", required=required, metavar="FILE", help="a file with a Proof Contract section")
        sub.add_argument("--contract-sha256", metavar="HEX", help="the section must still have this hash")

    add_contract(add("contract", cmd_contract, "Check that the contract is complete, before work starts."))
    sub = add("classify", cmd_classify, "Judge the risk and look for weakened tests. Runs no test.")
    add_contract(sub, required=False)
    sub.add_argument("--commit", help="check this commit (default: the working tree)")
    sub.add_argument("--since", metavar="COMMIT", help="also require a changed test and a new case in the register since COMMIT")
    sub = add("prove", cmd_prove, "Run every check on the working tree and write a proof.")
    add_contract(sub)
    sub.add_argument("--out", metavar="DIR", help="where the proofs of this change are kept")
    sub = add("replay", cmd_replay, "Show that the tests of the registered problems pass with each fix and fail without it.")
    sub.add_argument("--commit", help="read the register of this commit (default: the working tree)")
    sub.add_argument("--new", action="store_true", help="only the cases this change adds or edits")
    sub.add_argument("--case", action="append", metavar="ID", help="only this case; can be given more than once")
    sub.add_argument("--jobs", type=int, default=1, metavar="N", help="replay N cases at the same time")
    sub = add("register", cmd_register, "Check the register of problems and list its classes and open cases. Runs no test.")
    sub.add_argument("--commit", help="read the register of this commit (default: the working tree)")
    sub.add_argument("--incident", type=int, metavar="N", help="also require a finished case for issue N")
    post_merge.add_commands(subs.add_parser("post-merge", help="What CI does after a merge.", description=post_merge.ABOUT))
    args = parser.parse_args(argv)
    try:
        if args.command == "post-merge":
            os.chdir(git_text("rev-parse", "--show-toplevel"))
            return post_merge.run_command(args)
        for name in ("contract", "config", "json", "out"):
            if getattr(args, name, None):
                setattr(args, name, str(Path(getattr(args, name)).resolve()))
        os.chdir(git_text("rev-parse", "--show-toplevel"))
        args.base = args.base or default_base()
        return args.run(args)
    except UsageError as exc:
        print(f"verify: {exc}", file=sys.stderr)
        return 2
