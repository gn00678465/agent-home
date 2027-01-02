"""What a change is: its files before and after, read from git, and which part of them is tests."""

from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

REPLAY = "verification/replay.json"
# Each problem registered since then is a file of its own: two branches that add to the end of one list always conflict.
CASES = "verification/cases"


class UsageError(Exception):
    pass


def git(*args: str, ok: tuple[int, ...] = (0,)) -> bytes:
    done = subprocess.run(["git", "-c", "core.quotepath=false", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode not in ok:
        raise UsageError(f"git {' '.join(args)}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def git_text(*args: str) -> str:
    return git(*args).decode("utf-8", "replace").strip()


def resolve(ref: str) -> str:
    try:
        return git_text("rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    except UsageError:
        raise UsageError(f"{ref} is not a commit") from None


def default_base() -> str:
    for ref in ("origin/main", "origin/master", "main", "master"):
        try:
            resolve(ref)
            return ref
        except UsageError:
            continue
    raise UsageError("no origin/main or main; pass --base REF")


@lru_cache(maxsize=None)
def glob_regex(pattern: str) -> re.Pattern[str]:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z", re.S)


def matches(path: str, patterns: list[str]) -> bool:
    """Whether one of the patterns fits and none that starts with `!` does."""
    return any(glob_regex(p).match(path) for p in patterns if p[:1] != "!") and not any(glob_regex(p[1:]).match(path) for p in patterns if p[:1] == "!")


def decode(raw: bytes) -> str:
    return raw.decode("utf-8", "replace").replace("\r\n", "\n")


def case_files(rev: str, cwd: Path | None = None) -> list[str]:
    done = subprocess.run(["git", "ls-tree", "-z", "--name-only", rev, "--", f"{CASES}/"], stdout=subprocess.PIPE, check=True, cwd=cwd)
    return [p for p in done.stdout.decode("utf-8", "surrogateescape").split("\0") if p.endswith(".json")]


def read_blobs(rev: str, paths: list[str], cwd: Path | None = None) -> dict[str, str]:
    if not paths:
        return {}
    request = "".join(f"{rev}:{p}\n" for p in paths).encode("utf-8")
    raw = subprocess.run(["git", "cat-file", "--batch"], input=request, stdout=subprocess.PIPE, check=True, cwd=cwd).stdout
    out: dict[str, str] = {}
    at = 0
    for path in paths:
        end = raw.index(b"\n", at)
        header = raw[at:end]
        at = end + 1
        if header.endswith(b" missing"):
            continue
        kind, size = header.split()[-2:]
        body = raw[at:at + int(size)]
        at += int(size) + 1
        if kind == b"blob":
            out[path] = decode(body)
    return out


class Change:
    def __init__(self, base: str, commit: str | None) -> None:
        self.base = base
        self.commit = resolve(commit) if commit else None
        head = self.commit or resolve("HEAD")
        self.head = head
        try:
            self.merge_base = git_text("merge-base", resolve(base), head)
        except UsageError:
            raise UsageError(f"{base} and {commit or 'HEAD'} have no common commit") from None
        listing = git("diff", "--no-renames", "--name-status", "-z", self.merge_base, *([self.commit] if self.commit else []))
        fields = [f.decode("utf-8", "surrogateescape") for f in listing.split(b"\0") if f]
        self.status = dict(zip(fields[1::2], fields[0::2]))
        if not self.commit:
            extra = git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
            self.status.update({f.decode("utf-8", "surrogateescape"): "A" for f in extra if f})
        broken = [p for p in self.status if "\n" in p]
        if broken:
            raise UsageError(f"a changed file has a line break in its name: {broken[0]!r}")
        paths = sorted(self.status)
        self.old = read_blobs(self.merge_base, [p for p in paths if self.status[p] != "A"])
        self.new = self.read([p for p in paths if self.status[p] != "D"])

    def read(self, paths: list[str]) -> dict[str, str]:
        if self.commit:
            return read_blobs(self.commit, paths)
        return {p: decode(Path(p).read_bytes()) for p in paths if Path(p).is_file()}

    def files(self) -> list[str]:
        if self.commit:
            listing = git("ls-tree", "-r", "-z", "--name-only", self.commit)
        else:
            listing = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        names = sorted({f.decode("utf-8", "surrogateescape") for f in listing.split(b"\0") if f})
        return names if self.commit else [n for n in names if Path(n).exists()]


def any_regex(patterns: list[str]) -> re.Pattern[str] | None:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.M) if patterns else None


def count(rx: re.Pattern[str] | None, text: str) -> int:
    return sum(1 for line in text.split("\n") if rx.search(line)) if rx else 0


def split_tests(text: str, functions: re.Pattern[str] | None) -> dict[str, str]:
    blocks: dict[str, list[str]] = {"": []}
    name = ""
    for line in text.split("\n"):
        hit = functions.search(line) if functions else None
        if hit:
            above = blocks[name]
            name = next((g for g in hit.groups() if g), line.strip())
            at = len(above)
            while at and re.match(r"\s*(?:@|#\[)", above[at - 1]):
                at -= 1
            marks = above[at:]  # a decorator or attribute, such as a skip, belongs to the function under it
            del above[at:]
            blocks.setdefault(name, []).extend(marks)
        blocks[name].append(line)
    return {k: "\n".join(v).rstrip() for k, v in blocks.items()}


NOT_CODE = re.compile(r"""//[^\n]*|/\*.*?\*/|(?<!\w)[bc]?r(#*)".*?"\1|"(?:\\.|[^"\\])*"|'(?:\\.[^']*|[^'\\])'""", re.S)


def split_inline(path: str, text: str, tamper: dict[str, Any]) -> tuple[str, str]:
    """(product code, tests) of a file. Rust keeps unit tests in the source file, each item under `#[cfg(test)]`."""
    if matches(path, tamper["test_files"]):
        return "", text
    if not tamper.get("inline_tests") or not matches(path, tamper["source_files"]) or not text:
        return text, ""
    # Same length as the text, so that a brace inside a string or comment does not count and positions still fit.
    code = NOT_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    product, tests, at = [], [], 0
    for start in re.finditer(tamper["inline_tests"], code, re.M):
        if start.start() < at:
            continue
        depth, end = 0, len(code)
        for i in range(start.start(), len(code)):
            depth += (code[i] in "([{") - (code[i] in ")]}")
            if depth <= 0 and (code[i] == "}" or code[i] == ";"):
                end = i + 1
                break
        product.append(text[at:start.start()])
        tests.append(text[start.start():end])
        at = end
    return "".join([*product, text[at:]]), "\n".join(tests)


def has_test(text: str, name: str, cfg: dict[str, Any]) -> bool:
    return name in split_tests(text, any_regex(cfg["tamper"]["functions"]))


def rules_of(register: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {name: c["rule"] for name, c in register["classes"].items() if c.get("rule")}
