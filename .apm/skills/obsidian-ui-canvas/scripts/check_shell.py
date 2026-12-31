#!/usr/bin/env python3
"""Fail when a current prototype carries its own copy of the shell, or was missed when the shell was applied.

Usage: python3 check_shell.py <UI-Review folder> | --self-test
Current = the highest version in each page's prototypes/ (base, then v2, v3...) with its states.
"""
import re
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

LANDMARKS = {"aside", "nav", "header", "footer"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.main = 0
        self.outside, self.scripts, self.no_shell = [], [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.no_shell = "data-no-shell" in a
        elif tag == "main":
            self.main += 1
        elif tag == "script":
            self.scripts.append(a.get("src") or "")
        elif tag in LANDMARKS and not self.main:
            self.outside.append(tag)

    def handle_endtag(self, tag):
        if tag == "main":
            self.main -= 1


def current(folder):
    found = {}
    for f in folder.glob("*.html"):
        if m := re.fullmatch(r"(?:base|v(\d+))(?:-.+)?", f.stem):
            found.setdefault(int(m[1] or 1), []).append(f)
    return sorted(found[max(found)]) if found else []


def check(root):
    shell = root / "01-foundation" / "shell.js"
    pages = {d.parent.name: current(d) for d in sorted(root.glob("*/prototypes"))}
    pages = {k: v for k, v in pages.items() if v}
    if not pages:
        return ["no current prototypes found; pass the UI-Review folder"]
    errors = []
    if len(pages) > 1 or shell.exists():
        for f in (f for files in pages.values() for f in files):
            p = Page()
            p.feed(f.read_text(encoding="utf-8"))
            name = f.relative_to(root)
            if p.no_shell:
                continue
            if p.outside:
                errors.append(f"{name}: <{'>, <'.join(p.outside)}> outside <main>; move it to 01-foundation/shell.js")
            elif shell.exists() and not any(s.endswith("01-foundation/shell.js") for s in p.scripts):
                errors.append(f"{name}: does not load 01-foundation/shell.js (a page without the shell needs <html data-no-shell>)")
    return errors


def self_test():
    ok = '<html><script src="../../01-foundation/shell.js"></script><main><nav></nav></main></html>'
    copy = "<html><aside></aside><main></main></html>"
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)

        def put(path, text):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)

        assert check(root)  # wrong folder is not a pass
        put("a/prototypes/base.html", copy)
        assert not check(root)  # one page has nothing to share
        put("b/prototypes/base.html", copy)
        assert len(check(root)) == 2
        put("01-foundation/shell.js", "")
        put("a/prototypes/v2.html", ok)
        put("b/prototypes/v10.html", ok)
        put("b/prototypes/v9.html", copy)  # superseded versions are left alone
        assert not check(root)
        put("a/prototypes/v2-empty.html", "<html><main></main></html>")
        assert len(check(root)) == 1
        put("a/prototypes/v2-empty.html", "<html data-no-shell><main></main></html>")
        assert not check(root)
    print("self-test ok")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--self-test":
        self_test()
    else:
        found = check(Path(sys.argv[1]))
        print("\n".join(found) if found else "shell ok")
        sys.exit(bool(found))
