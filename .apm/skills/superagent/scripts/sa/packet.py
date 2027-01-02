"""What the cross-model checker reads, cut to what belongs to the change.

A project's documents can be longer than the checker's context, and every turn pays for what was read before. So the checker gets
the contract, the diff and the proof as text, and of the documents only what the contract quotes and what the change changed.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .change import UsageError, matches
from .store import run_cmd

LONG_LINE = 600
AROUND = 160
LINE_NUMBERS = re.compile(r"(?<=:)\d+(?:[-,]\d+)*")
DIFF_LIMIT = 120_000
DOCS_LIMIT = 16_000
SENTENCE = re.compile(r".+?(?:[。；]|[.;:](?=\s)|$)\s*", re.S)
WORD = re.compile(r"\s*[^\s，。；、：]+[，。；、：]?|\s+|.", re.S)


def git(project: Path, *args: str) -> str:
    res = run_cmd(["git", "-C", str(project), "-c", "core.quotepath=false", *args], timeout=60.0)
    if not res["ok"]:  # a checker that is shown nothing finds nothing
        raise UsageError(f"git {args[0]}: {res['stderr'].strip()}")
    return res["stdout"]


def edits(a: list[str], b: list[str]) -> list[tuple[int, int, int, int]]:
    """Where two lists differ. What they share at both ends is skipped first, because comparing takes time by length squared."""
    head = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    tail = next((i for i, (x, y) in enumerate(zip(reversed(a[head:]), reversed(b[head:]))) if x != y), min(len(a), len(b)) - head)
    found = SequenceMatcher(None, a[head:len(a) - tail], b[head:len(b) - tail], autojunk=False).get_opcodes()
    return [(head + i1, head + i2, head + j1, head + j2) for tag, i1, i2, j1, j2 in found if tag != "equal"]


def changed_parts(old: str, new: str) -> str:
    """One long line before and after, as the places that differ with a little text around each."""
    a, b = [], []
    last_a = last_b = 0
    olds, news = SENTENCE.findall(old), SENTENCE.findall(new)
    for i1, i2, j1, j2 in [*edits(olds, news), (len(olds), len(olds), len(news), len(news))]:  # by sentence, then by word inside those
        a += olds[last_a:i1] + WORD.findall("".join(olds[i1:i2]))
        b += news[last_b:j1] + WORD.findall("".join(news[j1:j2]))
        last_a, last_b = i2, j2
    out, last = "", 0
    for i1, i2, j1, j2 in edits(a, b):
        between = "".join(b[last:j1])
        if len(between) > 2 * AROUND:
            between = (between[:AROUND] if out else "") + " … " + between[-AROUND:]
        gone, added = "".join(a[i1:i2]), "".join(b[j1:j2])
        if LINE_NUMBERS.sub("", gone) == LINE_NUMBERS.sub("", added):  # a reference to code that moved
            continue
        lead = re.match(r"\s*", added or gone).group(0)
        out += between + lead + (f"[-{gone.strip()}-]" if gone.strip() else "") + (f"{{+{added.strip()}+}}" if added.strip() else "")
        last = j2
    if not out:
        return ""
    rest = "".join(b[last:])
    return out + (rest[:AROUND] + " …" if len(rest) > AROUND else rest)


def cut(line: str, size: int = 200) -> str:
    return line if len(line) <= LONG_LINE else f"{line[:size]} … ({len(line)} characters)"


def readable(diff: str) -> str:
    """A diff whose very long lines show only what changed in them."""
    out: list[str] = []
    gone: list[str] = []
    added: list[str] = []

    def flush() -> None:
        if all(len(line) <= LONG_LINE for line in gone + added):
            out.extend([*(f"-{x}" for x in gone), *(f"+{x}" for x in added)])
        else:
            words = [set(x.split()) for x in added]
            start = 0
            for line in gone:
                have = set(line.split())
                best = max(range(start, len(added)), key=lambda i: len(have & words[i]), default=None)
                if best is None or 2 * len(have & words[best]) < min(len(have), len(words[best])):
                    out.append(f"-{cut(line)}")
                    continue
                out.extend(f"+{cut(x, 1500)}" for x in added[start:best])
                out.extend([f"~{text}"] if (text := changed_parts(line, added[best])) else [])
                start = best + 1
            out.extend(f"+{cut(x, 1500)}" for x in added[start:])
        gone.clear()
        added.clear()

    for line in diff.split("\n"):
        if line.startswith("-") and not line.startswith("--- "):
            if added:
                flush()
            gone.append(line[1:])
        elif line.startswith("+") and not line.startswith("+++ "):
            added.append(line[1:])
        else:
            flush()
            out.append(cut(line))
    flush()
    return "\n".join(out).rstrip("\n") + "\n"


def diff_text(project: Path, span: str, tests: list[str]) -> str:
    """The change, product code first. A copy of a change already shown is only named, and so is what does not fit."""
    parts = []
    for part in re.split(r"(?m)^(?=diff --git )", git(project, "diff", "--no-ext-diff", "--no-renames", span)):
        name = re.search(r"^\+\+\+ b/(.*?)\t?$", part, re.M) or re.search(r"^--- a/(.*?)\t?$", part, re.M) or re.match(r"diff --git a/.*? b/(.*)", part)
        if name:
            path = name.group(1)
            parts.append((2 if path.endswith(".md") else 1 if matches(path, tests) else 0, path, part))
    shown: dict[str, str] = {}
    out, left, room = [], [], DIFF_LIMIT
    for _, path, part in sorted(parts, key=lambda x: x[0]):
        body = part[part.find("\n@@"):] if "\n@@" in part else part
        if body in shown:
            out.append(f"{path}: the same change as in {shown[body]}\n")
            continue
        text = readable(part)
        if len(text) > min(room, DIFF_LIMIT // 2):
            left.append(f"{path}: {len(text)} characters, left out. Read what you need: git -C {project.as_posix()} diff {span} -- {path}\n")
            continue
        shown[body] = path
        room -= len(text)
        out.append(text)
    return "".join(out + left)


def quoted_docs(project: Path, commit: str, contract: str) -> str:
    """What the contract quotes from the documents in the root, in its surroundings: the start of an entry it names, or the sentence."""
    names = [n for n in git(project, "ls-tree", "--name-only", commit).splitlines() if n.endswith(".md") and not n.upper().startswith(("README", "CHANGELOG"))]
    quotes = [q for q in dict.fromkeys(re.findall(r"「([^」\n]{6,})」", contract))]
    texts = {n: git(project, "show", f"{commit}:{n}") for n in names} if quotes else {}
    out, room, seen = [], DOCS_LIMIT, set()
    for quote in quotes:
        for name, text in texts.items():
            entry = re.search(rf"(?m)^(?:#+|[-*]|\d+\.)?[ \t]*(?:\*\*)?{re.escape(quote)}", text)
            at = entry.start() if entry else text.find(quote)
            if at < 0:
                continue
            start = at if entry else max(text.rfind("\n", 0, at) + 1, at - 500)
            end = min(text.find("\n", at) % (len(text) + 1), start + 1500)
            if (name, start) in seen or end - start > room:
                break
            seen.add((name, start))
            room -= end - start
            out.append(f"`{name}`：\n\n> {'… ' if start and text[start - 1] != chr(10) else ''}{text[start:end].strip()}{' …' if text[end:end + 1] not in ('', chr(10)) else ''}\n")
            break
    return "\n".join(out)


def proof_text(path: str) -> str:
    proof = json.loads(Path(path).read_text(encoding="utf-8"))
    lines = [f"- 風險：{r}" for r in (proof.get("risk") or {}).get("reasons", [])]
    for key in ("static_check", "contract_e2e"):
        lines += [f"- 通過（{s.get('seconds')} 秒）：`{s['name'][:200]}`" for s in (proof.get(key) or {}).get("steps", []) if s.get("pass")]
    lines += [f"- 重播：{c['id']} 的測試拿掉修正就失敗" for c in (proof.get("replay") or {}).get("cases", []) if c.get("pass")]
    for f in (proof.get("tamper_check") or {}).get("flags", []):
        lines.append(f"- 改到的既有測試：{f['path']}：{f['detail']}。理由：{f.get('reason')}" + ("（開工前就說明）" if f.get("expected") else ""))
    for h in proof.get("recurring") or []:
        lines.append(f"- 碰到 `{h['class']}`：{h['evidence']}。實作者的回答：{h.get('answer')}" + ("" if h.get("test") else "（沒有指出測試，要自己確認）"))
    return "\n".join(lines) or "- 沒有細項"
