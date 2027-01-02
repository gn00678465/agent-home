"""Does an existing test still expect what it expected before?

It compares the lines that hold an expected value: an assertion, a row of a table, the condition a failure stands under. An old
line is kept when a new one has the same words in the same order and adds nothing that can change the result. So another argument
of a call or a new row is no change, and neither is another layout, comment or failure message."""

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
# A string is \x01<number>\x02 by now. An arrow is no operator, and neither is the `!` of a Rust macro or a `<` without spaces.
TOKEN = re.compile(r"\x01\d+\x02|[A-Za-z_]\w*|\d[\w.]*|->|=>|<-|&&|\|\||[=!<>]=+|(?<=\s)[<>](?=\s)|(?<!\w)!|[-+*/%^~|&;,()\[\]{}\n]")
SKIPPED = {"->", "=>", "<-", ",", "(", ")", "[", "]", "{", "}", "\n"}
OPERATORS = {"&&", "||", "and", "or", "not", "in", "is", "<", ">", "!", *"-+*/%^~|&"}
GUARD = re.compile(r"^\s*(?:\}\s*)?(?:if|elif|else)\b")
# A line that opens a block of statements. Any other unfinished line goes on below, such as a table or the arguments of a call.
BLOCK = re.compile(r"^\s*(?:\}\s*)?(?:if|else|for|while|switch|match|loop|try)\b.*[\s)]\{$|(?:=>|\))\s*\{$|\b(?:func|fn|function)\b.*\{$|:$")
UNFINISHED = re.compile(r"[(\[{,+\\]$")
# A call that checks: what is added to its arguments is added to what it expects.
CHECKS = re.compile(r"(?:\b_?(?:assert|require|expect|check|verify|want)\w*!?|\b(?:assert|require)\.\w+|\.to[A-Z]\w*)$")
LIBRARY = re.compile(r"(?:self\.(assert\w*)|(?:assert|require)\.(\w+)|(?:debug_|prop_)?(assert\w*)!|(?<![\w.])(assert))$")
ONE_VALUE = {"", "true", "false", "isnone", "isnotnone", "nil", "notnil", "noerror", "error", "empty", "notempty", "zero", "notzero", "ok"}
MESSAGE = {"msg", "message"}
STRICTER = {True: {"||", "or"}, False: {"&&", "and"}}  # what may follow a condition to fail, and an assertion to hold


# A call that compares what it is given, or only builds a text or a path of it, so its arguments are as good as the sides of `==`.
COMPARES = re.compile(r"(?:\bfmt\.Sprint\w*|\b(?:file)?path\.(?:Join|FromSlash|ToSlash)|\b(?:strings|bytes|slices|maps|reflect|errors|cmp)\.(?:Contains\w*|HasPrefix|HasSuffix|Count|Equal\w*|DeepEqual|Is|As)|\blen|\bstring|\.(?:startswith|endswith|includes|startsWith|endsWith|starts_with|ends_with|contains))$")


ASKED = re.compile(r"\.\w+\(")  # `(&T{in}).Method()` asks what stands in the brackets


class Token(NamedTuple):
    text: str
    argument: bool  # inside the arguments of a call that does not check
    given: bool = False  # an index, what is called, or an argument of it unless the call compares it
    member: bool = False  # the `b` of `a.b`, and the 0 of `a[0]`


class Line(NamedTuple):
    tokens: tuple[Token, ...]
    guard: bool
    conditions: int  # how many conditions the line stands under
    text: str

    def words(self) -> tuple[object, ...]:
        return (*(t.text for t in self.tokens), self.conditions)


class Test(NamedTuple):
    """A test as it was read. The strings in `lines` are numbers; `show` puts them back."""
    lines: list[str]
    strings: list[str]
    expected: dict[int, Line]

    def show(self, part: str) -> str:
        return re.sub(r"\x01(\d+)\x02", lambda m: self.strings[int(m.group(1))], part)


def closings(code: str) -> dict[int, int]:
    """Where each bracket closes; one that does not is not in it."""
    found, opened = {}, []
    for m in re.finditer(r"([(\[{])|[)\]}]", code):
        if m.group(1):
            opened.append(m.start())
        elif opened:
            found[opened.pop()] = m.start()
    return found


def scan(code: str) -> list[list[Token]]:
    """The tokens of each line, without the failure messages of the assertions."""
    out: list[list[Token]] = [[]]
    calls: list[dict[str, int | bool]] = []  # the open brackets; `values` is how many arguments a library's assertion compares
    statement = -1  # how many brackets were open where a Python `assert` began
    dropping = -1  # how many brackets are open around the message that is left out
    last = ""
    ends = closings(code)
    for m in TOKEN.finditer(code):
        text = m.group(0)
        if text in "([{":
            callee = code[max(0, m.start() - 80):m.start()] if text == "(" else ""
            call = bool(re.search(r"[\w!]$", callee)) and last not in OPERATORS | {"assert", "if", "return"}
            values = 0
            if hit := LIBRARY.search(callee):
                name = next(g for g in hit.groups() if g is not None).lower().removeprefix("assert").lstrip("_")
                values = 1 if name in ONE_VALUE else 2
                values += bool(hit.group(2) and re.match(r"\s*(?:t|b|tb|f)\s*,", code[m.end():m.end() + 20]))
            body = text == "{" and BLOCK.search(code[code.rfind("\n", 0, m.start()) + 1:m.end()])  # a test written as an argument, as in it("a", () => {
            inside = bool(calls and calls[-1]["argument"] and not body)
            given = bool(calls and calls[-1]["given"] and not body)
            other = call and not CHECKS.search(callee)
            index = text == "[" and bool(re.search(r"[\w)\]]$", code[max(0, m.start() - 1):m.start()]))
            # `check(got, want)` compares as a statement; in a condition `check` can be what is tested
            asks = call and not (COMPARES.search(callee) or LIBRARY.search(callee) or not other and re.fullmatch(r"\s*[\w.!]+|.*\.to[A-Z]\w*", callee.rpartition("\n")[2]))
            asked = not call and bool(ASKED.match(code, ends.get(m.start(), len(code)) + 1))
            calls.append({"argument": inside or other, "given": given or bool(asks) or index or asked, "values": values, "seen": 1})
        elif text in ")]}":
            if calls:
                calls.pop()
            if len(calls) < dropping:
                dropping = -1
        elif text == "\n":
            out.append([])
            if len(calls) <= statement:
                statement = dropping = -1
        elif text == ",":
            after = code[m.end():m.end() + 200].lstrip()
            if dropping < 0 and len(calls) == statement:
                dropping = len(calls)
            elif calls and calls[-1]["values"]:
                string = re.match(r"[A-Za-z]{0,2}\x01|(?:msg|message)\s*=", after)
                if calls[-1]["seen"] >= calls[-1]["values"] and string and dropping < 0:
                    dropping = len(calls)
                calls[-1]["seen"] += 1
        elif text == "assert" and not out[-1] and code[m.end():m.end() + 1].isspace():
            statement = len(calls)
        if text not in SKIPPED and dropping < 0:
            before, called = code[max(0, m.start() - 2):m.start()], code[m.end():m.end() + 1] == "("
            member = before.endswith(".") or bool(re.search(r"[\w)\]]\[$", before)) and not text.isidentifier()
            out[-1].append(Token(text, bool(calls and calls[-1]["argument"]), called or bool(calls and calls[-1]["given"]), member))
        last = text
    return out


def read_test(path: str, text: str, functions: re.Pattern[str] | None, expectations: re.Pattern[str] | None,
              asserts: re.Pattern[str] | None) -> Test:
    comments, strings = next(v for ending, v in LEXERS.items() if path.endswith(ending))
    kept: list[str] = []

    def hide(m: re.Match[str]) -> str:
        if m.lastgroup == "comment":
            return ""
        kept.append(m.group(0))
        return f"\x01{len(kept) - 1}\x02"

    code = re.sub(rf"(?P<comment>{comments})|(?P<string>{strings})", hide, text, flags=re.S)
    code = re.sub(r"(\+)[ \t]*\n\s*|(?<=\x02)[ \t]*\n\s*(?=\x01)", r"\1 ", code)  # one string that is written on several lines
    lines, tokens = [x.rstrip() for x in code.split("\n")], scan(code)

    out: dict[int, Line] = {}
    test = Test(lines, kept, out)
    show = test.show

    def read(n: int, guard: bool, above: list[int]) -> Line:
        found = tokens[n]
        # `if got := f(x); got != 1 {`: what comes before the condition is how the value is made, unless it is the expected one
        ends = [i for i, t in enumerate(found) if t.text == ";"]
        if guard and ends and not (expectations and expectations.search(lines[n].rpartition(";")[0])):
            found = found[ends[-1] + 1:]
        around = sum(bool(GUARD.search(lines[a])) for a in above) + (guard and bool(re.match(r"\s*(?:\}\s*else|elif)\b", lines[n])))
        return Line(tuple(t._replace(text=show(t.text)) for t in found if t.text != ";"), guard, around, show(lines[n].strip()))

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
                out[i] = read(i, False, above)
            else:
                for n in reversed(above):
                    if BLOCK.search(lines[n]) or not UNFINISHED.search(lines[n]):
                        break
                    if expectations.search(lines[n]):
                        out[i] = read(i, False, above)
                        break
        if asserts and asserts.search(line):
            for at, n in enumerate(above):
                if GUARD.search(lines[n]):
                    out[n] = read(n, True, above[:at])
        open_lines.append((indent, i))
    return test._replace(expected={i: out[i] for i in sorted(out) if out[i].tokens})


def declares(text: str, name: str) -> bool:
    return bool(re.search(rf"(?:^|[(\s,]){name}\b[\w\s,]*(?::?=(?!=)|\b(?:in|of)\b)|^\s*(?:\w+, )*{name}\b(?:, \w+)* +[\w\[\]*.]+$", text, re.M))


def keeps(old: list[str], new: Line) -> bool:
    """Whether `new` has the words of the old line in their order, and adds nothing that can change the result."""
    at, added = 0, []
    for i, token in enumerate(new.tokens):
        if at < len(old) and token.text == old[at]:
            at += 1
        else:
            added.append(i)
    if at < len(old):
        return False
    words = [t.text for t in new.tokens]
    n = len(old)
    if words[:n] == old and words[n:n + 1] and words[n] in STRICTER[new.guard]:
        return True
    more_rows = old[:1] == ["for"]  # a table in the head of a loop: another string there is another case
    return not any(words[i] in OPERATORS or re.match(r"[=!<>\d]", words[i]) or not more_rows and re.search(r"[\"'`]#*$", words[i]) for i in added if not new.tokens[i].argument)


def changed_expectations(old: list[Line], new: list[Line], old_text: str, new_text: str, retired: set[str]) -> list[str]:
    """The old lines no new line stands for. `retired` are names the change took out of the project, so a test has to drop them."""
    if [(line.conditions, t.text) for line in old for t in line.tokens] == [(line.conditions, t.text) for line in new for t in line.tokens]:
        return []
    known = set(re.findall(r"[A-Za-z_]\w*", new_text))
    same = Counter(line.words() for line in old) & Counter(line.words() for line in new)

    def without(lines: list[Line]) -> list[Line]:
        left, rest = same.copy(), []
        for line in lines:
            if left[line.words()]:
                left[line.words()] -= 1
            else:
                rest.append(line)
        return rest

    added, gone = without(new), []
    for line in without(old):
        words = [t.text for t in line.tokens if not (t.text in retired or t.text.isidentifier() and t.text not in known and declares(old_text, t.text))]
        for other in added:
            if other.conditions <= line.conditions and keeps(words, other):
                added.remove(other)
                break
        else:
            gone.append(line.text)
    return gone
