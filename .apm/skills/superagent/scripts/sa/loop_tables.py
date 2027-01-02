"""Does a table in the head of a loop, as in `for _, c := range []struct{ in, out string }{...} {`, still expect the same?

Its columns can have any name, so what the body of the loop compares says which of them hold an expected value. Another input in
a row, and another row, are no change."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from typing import NamedTuple

from .expectations import CHECKS, Line, Test, Token, closings, declares, keeps, scan

GO = re.compile(r"\bfor\s+(\w+)(?:\s*,\s*(\w+))?\s*:=\s*range\s+(?:\[[\w.]*\]|(map)\[[\w.\[\]*]+\])(?:\*|\[\w*\]|map\[\w+\])*(?:(struct)\s*(?=\{)|([\w.]+)\s*(?=\{))")
OTHERS = re.compile(r"\bfor\s*(?:\(\s*(?:const|let|var)\s)?\s*([\w ,()\[\]{}:]{1,200}?)\s+(?:in|of)\s+(?:&|vec!)?(?=[\[({])")  # Python, TypeScript and Rust
SETS = re.compile(r"(?:^|\b(if|for)\b|;)[ \t]*(?:(?:const|let|mut|var)\s+)*(\w+(?:\s*,\s*\w+)*)\s*:?=(?!=)[ \t]*", re.M)
CALLS_A_CHECK = re.compile(CHECKS.pattern.removesuffix("$") + r"\(")
NOTHING = {'""', "''", "``", "0", "false", "False", "nil", "None", "null", "undefined"}  # what a column that is not written can stand for

Tokens = tuple[Token, ...]


class Row(NamedTuple):
    columns: tuple[str, ...]
    values: tuple[Tokens | None, ...]  # None: the row does not give this column
    compared: tuple[bool, ...]
    text: str

    def same_as(self, i: int, other: Row) -> Tokens | None:
        """What the other row has in column `i` of this one; a column can have got another name or another place."""
        if self.columns[i] in other.columns:
            return other.values[other.columns.index(self.columns[i])]
        return other.values[i] if len(self.columns) == len(other.columns) else None


def split(code: str, separators: str = ",") -> list[str]:
    """What stands between the separators that are in no bracket."""
    out, depth, start = [], 0, 0
    for i, c in enumerate(code):
        depth += (c in "([{") - (c in ")]}")
        if depth == 0 and c in separators:
            out.append(code[start:i])
            start = i + 1
    return [p.strip() for p in (*out, code[start:]) if p.strip()]


def held(element: str) -> list[str] | None:
    """The columns of an element that is a row of its own, such as `{1, 2}`, `(1, 2)` or `T{in: 1}`; a call is a value."""
    at = re.match(r"(?:&?[\w.]+(?=\{))?(?=[\[({])", element)
    return split(element[at.end() + 1:-1]) if at and closings(element).get(at.end()) == len(element) - 1 else None


def body_of(code: str, ends: dict[int, int], head: int, end: int) -> tuple[int, str]:
    """The statements of the loop that begins at `head` and whose table closes at `end`, and where they begin."""
    opens = re.compile(r"(?:\.\w+\(\))?[\s)]*([{:])").match(code, end + 1)
    if not opens:
        return end, ""
    if opens.group(1) == "{":
        return opens.end(), code[opens.end():ends.get(opens.end() - 1, len(code))]
    indent = head - code.rfind("\n", 0, head) - 1
    lines = code[opens.end():].split("\n")
    stop = next((i for i, line in enumerate(lines) if i and line.strip() and len(line) - len(line.lstrip()) <= indent), len(lines))
    return opens.end(), "\n".join(lines[:stop])


def names(tokens: list[Token] | Tokens) -> set[str]:
    """What is compared here: `x`, or `c.x` for a part of it."""
    found = set()
    for i, t in enumerate(tokens):
        if t.member and i:
            if not (tokens[i - 1].given or t.given and t.text.isidentifier()):
                found.add(f"{tokens[i - 1].text}.{t.text.strip(chr(34) + chr(39))}")
        elif not t.given and t.text.isidentifier() and not (i + 1 < len(tokens) and tokens[i + 1].member):
            found.add(t.text)
    return found


def value_end(code: str, ends: dict[int, int], at: int, head: bool) -> int:
    """Where the value that begins at `at` ends; in the head of a block the `{` after a space opens that block."""
    while at < len(code) and code[at] not in "\n;":
        if code[at] in "([{":
            if head and code[at] == "{" and code[at - 1].isspace() and not code[:at].rstrip().endswith("struct"):
                break
            at = ends.get(at, len(code))
        at += 1
    return at


def compared(test: Test, first: int, body: str) -> set[str]:
    """The names whose value decides whether the test fails, also when another variable carries it there."""
    sets, carried, ends = [], set(), closings(body)
    for m in SETS.finditer(body):
        end = value_end(body, ends, m.end(), bool(m.group(1)))
        value = body[m.end():end]
        sets.append((set(re.findall(r"\w+", m.group(2))), names([t._replace(text=test.show(t.text)) for part in scan(value) for t in part])))
        if not CALLS_A_CHECK.search(value) and not re.search(r"\b(?:want|expect)", m.group(2)):
            at = first + body.count("\n", 0, m.start() + 1)
            carried.update(i for i in range(at, at + value.count("\n") + 1) if not (i in test.expected and test.expected[i].guard))
    found = {n for i, line in test.expected.items() if first <= i <= first + body.count("\n") and i not in carried for n in names(line.tokens)}
    while more := {n for targets, values in sets if targets & found for n in values} - found:
        found |= more
    return found


def loops(code: str, ends: dict[int, int]) -> list[tuple[int, int, list[str], list[str] | None, bool]]:
    """(where it begins, where its table opens, what it calls an element, the columns of an element when the head says them, whether
    an element is `key: value`) of each loop over a table."""
    found = []
    for m in GO.finditer(code):
        key, value, is_map, struct, kind = m.groups()
        opens, columns = m.end(), None
        declared = re.search(rf"\btype\s+{re.escape(kind)}\s+struct\s*(?=\{{)", code) if kind else None
        if struct or declared:
            at = m.end() if struct else declared.end()
            fields = split(code[at + 1:ends.get(at, len(code))], ";\n")
            columns = [n for f in fields for n in re.split(r"\s*,\s*", re.match(r"\w*(?:\s*,\s*\w+)*", f).group(0))]
        if struct:
            brace = re.compile(r"\s*(?=\{)").match(code, ends.get(m.end(), len(code)) + 1)
            opens = brace.end() if brace else len(code)
        if is_map or value:
            found.append((m.start(), opens, [key, value or "_"] if is_map else [value], columns, bool(is_map)))
    for m in OTHERS.finditer(code):
        inner = re.fullmatch(r"[(\[{]\s*(.*?)\s*[)\]}]", m.group(1))
        variables = [v.rpartition(":")[2].strip() for v in split(inner.group(1) if inner else m.group(1))]
        if all(re.fullmatch(r"\w+", v) for v in variables):
            found.append((m.start(), m.end(), variables, None, code[m.end():m.end() + 1] == "{"))
    return found


def read_rows(test: Test) -> tuple[list[Row], int]:
    """The rows that hold an expected value, and how many loops over a table there are."""
    code, out = "\n".join(test.lines), []
    ends = closings(code)
    found = loops(code, ends)

    def words(value: str) -> Tokens:
        return tuple(t._replace(text=test.show(t.text)) for line in scan(value) for t in line)

    for begin, opens, variables, known, is_map in found:
        end = ends.get(opens, len(code))
        start, body = body_of(code, ends, begin, end)
        uses = compared(test, code.count("\n", 0, start), body)
        table: list[tuple[dict[str, str], str]] = []
        for element in split(code[opens + 1:end]):
            row, rest, variable = {}, element, variables[-1]
            if is_map:
                row[variables[0]] = split(element, ":")[0]
                rest = element[len(row[variables[0]]):].lstrip(" \t\n:")
            values = held(rest)
            several = not is_map and len(variables) > 1
            if values is None or not (several or any(u.startswith(f"{variable}.") for u in uses)):
                row[variable] = rest
            else:
                for i, column in enumerate(values):
                    named = re.match(r"(\w+|\x01\d+\x02)\s*:(?![:=])\s*", column)
                    place = (known or (variables if several else []))[i:i + 1] or [str(i)]
                    name = test.show(named.group(1)).strip("\"'") if named else place[0]
                    row[name if several else f"{variable}.{name}"] = column[named.end():] if named else column
            table.append((row, element))
        columns = list(dict.fromkeys([*(f"{variables[-1]}.{c}" for c in known or []), *(c for row, _ in table for c in row)]))
        marks = tuple(c in uses or any(u.startswith(f"{c}.") for u in uses) for c in columns)
        if any(marks):
            short = tuple(c.partition(".")[2] or str(variables.index(c)) for c in columns)
            out += [Row(short, tuple(words(row[c]) if c in row else None for c in columns), marks, " ".join(test.show(element).split())) for row, element in table]
    return out, len(found)


def changed_rows(old: Test, new: Test, old_text: str, new_text: str, retired: set[str]) -> list[str]:
    """The old rows that no new row stands for."""
    (before, loops_before), (after, loops_after) = read_rows(old), read_rows(new)
    known = set(re.findall(r"[A-Za-z_]\w*", new_text))

    def plain(row: Row) -> tuple[object, ...]:
        return tuple(v and tuple(t.text for t in v) for v in row.values)

    def holds(was: Tokens | None, now: Tokens | None) -> bool:
        a, b = ([t.text for t in v or ()] for v in (was, now))
        if was is None or now is None or not a:
            return a == b or len(a + b) == 1 and (a + b)[0] in NOTHING
        return keeps([w for w in a if not (w in retired or w.isidentifier() and w not in known and declares(old_text, w))], Line(now, False, 0, ""))

    def expects(a: Row, b: Row) -> bool:
        return all(holds(v, a.same_as(i, b)) for i, v in enumerate(a.values) if a.compared[i])

    def asks(a: Row, b: Row) -> bool:
        return not all(a.compared) and all([t.text for t in v or ()] == [t.text for t in a.same_as(i, b) or ()] for i, v in enumerate(a.values) if not a.compared[i])

    both = Counter(map(plain, before)) & Counter(map(plain, after))

    def without(rows: list[Row]) -> list[Row]:
        left, rest = both.copy(), []
        for row in rows:
            if left[plain(row)]:
                left[plain(row)] -= 1
            else:
                rest.append(row)
        return rest

    left, free, gone = without(before), without(after), []

    def pair(fits: Callable[[Row, Row], bool], into: list[str] | None = None) -> None:
        for row in left[:]:
            if other := next((n for n in free if fits(row, n)), None):
                left.remove(row)
                free.remove(other)
                if into is not None:
                    into.append(row.text)

    pair(lambda a, b: asks(a, b) and expects(a, b))
    pair(asks, gone)  # the same input, another result
    pair(expects)
    everywhere = "\0".join(["", *(new.show(t.text) for line in scan("\n".join(new.lines)) for t in line), ""])
    moved_out = loops_after < loops_before  # the table got a name, or a function of its own
    return gone + [row.text for row in left if not (moved_out and "\0".join(["", *(w for v in plain(row) if v for w in v), ""]) in everywhere)]
