"""Does an existing test still expect what it expected before?

It compares the lines that hold an expected value: an assertion, a row of a table, the condition a failure stands under. An old
line is kept when a new one has everything it had, so an added argument or a new row is no change, and neither is another layout,
comment or failure message."""

from __future__ import annotations

import re
from collections import Counter
from typing import NamedTuple

DOUBLE, SINGLE, CHAR = r'"(?:\\.|[^"\\\n])*"', r"'(?:\\.|[^'\\\n])*'", r"'(?:\\.[^'\n]*|[^'\\\n])'"
SLASHES = r"//[^\n]*|/\*.*?\*/"
# (comments, strings) by file name ending. A quote is a string in one language and a lifetime in the next.
LEXERS = {
    ".go": (SLASHES, rf"`[^`]*`|{DOUBLE}|{CHAR}"),
    ".rs": (SLASHES, rf'\b[bc]?r(?P<hashes>#*)".*?"(?P=hashes)|"(?:\\.|[^"\\])*"|{CHAR}'),
    ".py": (r"#[^\n]*", rf'""".*?"""|\'\'\'.*?\'\'\'|{DOUBLE}|{SINGLE}'),
    "": (SLASHES, rf"`(?:\\.|[^`\\])*`|{DOUBLE}|{SINGLE}"),
}
GUARD = re.compile(r"^\s*(?:\}\s*)?(?:if|elif|else)\b")
# A line that opens a block of statements. Any other unfinished line goes on below, such as a table or the arguments of a call.
BLOCK = re.compile(r"^\s*(?:\}\s*)?(?:if|else|for|while|switch|match|loop|try)\b.*[\s)]\{$|(?:=>|\))\s*\{$|\b(?:func|fn|function)\b.*\{$|:$")
UNFINISHED = re.compile(r"[(\[{,+\\]$")
ONLY_IF = "only if"  # one for each condition around a line
WEAKER = {True: {"&&", "and", ONLY_IF}, False: {"||", "or", ONLY_IF}}


class Line(NamedTuple):
    tokens: tuple[str, ...]
    guard: bool
    text: str


def expected_lines(path: str, text: str, functions: re.Pattern[str] | None, expectations: re.Pattern[str] | None,
                   asserts: re.Pattern[str] | None) -> list[Line]:
    comments, strings = next(v for ending, v in LEXERS.items() if path.endswith(ending))
    kept: list[str] = []

    def hide(m: re.Match[str]) -> str:
        if m.lastgroup == "comment":
            return ""
        kept.append(m.group(0))
        return f"\x01{len(kept) - 1}\x02"

    code = re.sub(rf"(?P<comment>{comments})|(?P<string>{strings})", hide, text, flags=re.S)
    code = re.sub(r"(\+)[ \t]*\n\s*|(?<=\x02)[ \t]*\n\s*(?=\x01)", r"\1 ", code)  # one string that is written on several lines
    token = re.compile(r"\x01\d+\x02|[A-Za-z_]\w*|\d[\w.]*|&&|\|\||[=!<>]=+|[<>!;]")

    def show(part: str) -> str:
        return re.sub(r"\x01(\d+)\x02", lambda m: kept[int(m.group(1))], part)

    def read(line: str, guard: bool, above: list[int]) -> Line:
        found = token.findall(line)
        # `if got := f(x); got != 1 {`: what comes before the condition is how the value is made, unless it is the expected one
        if guard and ";" in found and not (expectations and expectations.search(line.rpartition(";")[0])):
            found = found[len(found) - found[::-1].index(";"):]
        around = sum(bool(GUARD.search(lines[n])) for n in above) + (guard and bool(re.match(r"\s*(?:\}\s*else|elif)\b", line)))
        return Line((*(show(t) for t in found if t != ";"), *[ONLY_IF] * around), guard, show(line.strip()))

    out: dict[int, Line] = {}
    lines = [x.rstrip() for x in code.split("\n")]
    open_lines: list[tuple[int, int]] = []  # (indent, number) of the lines this one stands under
    for i, line in enumerate(lines):
        if not line:
            continue
        indent = len(line) - len(line.lstrip())
        while open_lines and open_lines[-1][0] >= indent:
            open_lines.pop()
        above = [n for _, n in open_lines if not (functions and functions.search(show(lines[n])))]
        if expectations and not (functions and functions.search(show(line))):
            if expectations.search(line):
                out[i] = read(line, False, above)
            else:
                for n in reversed(above):
                    if BLOCK.search(lines[n]) or not UNFINISHED.search(lines[n]):
                        break
                    if expectations.search(lines[n]):
                        out[i] = read(line, False, above)
                        break
        if asserts and asserts.search(line):
            for at, n in enumerate(above):
                if GUARD.search(lines[n]):
                    out[n] = read(lines[n], True, above[:at])
        open_lines.append((indent, i))
    return [out[i] for i in sorted(out) if out[i].tokens]


def declares(text: str, name: str) -> bool:
    return bool(re.search(rf"(?:^|[(\s,]){name}\b[\w\s,]*(?::?=(?!=)|\b(?:in|of)\b)|^\s*(?:\w+, )*{name}\b(?:, \w+)* +[\w\[\]*.]+$", text, re.M))


def changed_expectations(old: list[Line], new: list[Line], old_text: str, new_text: str, retired: set[str]) -> list[str]:
    """The old lines no new line stands for. `retired` are names the change took out of the project, so a test has to drop them."""
    if [t for line in old for t in line.tokens] == [t for line in new for t in line.tokens]:
        return []
    words = set(re.findall(r"[A-Za-z_]\w*", new_text))
    same = Counter(line.tokens for line in old) & Counter(line.tokens for line in new)

    def without(lines: list[Line]) -> list[Line]:
        left, rest = same.copy(), []
        for line in lines:
            if left[line.tokens]:
                left[line.tokens] -= 1
            else:
                rest.append(line)
        return rest

    added, gone = without(new), []
    for line in without(old):
        for other in added:
            lost = [t for t in (Counter(line.tokens) - Counter(other.tokens))
                    if not (t == ONLY_IF or t in retired or t.isidentifier() and t not in words and declares(old_text, t))]
            more = Counter(other.tokens) - Counter(line.tokens)
            longer = not line.guard and any(t[0] in "\"'`" or t[-1] in "\"'`#" for t in more)  # another text in the expected value
            if not lost and not longer and not more.keys() & WEAKER[line.guard]:
                added.remove(other)
                break
        else:
            gone.append(line.text)
    return gone
