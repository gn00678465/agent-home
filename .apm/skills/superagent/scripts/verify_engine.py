#!/usr/bin/env python3
"""PROTOTYPE. Run the verification engine in the current repository, as superagent and a project's CI do."""

import sys

from sa.engine import main

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
    sys.exit(main())
