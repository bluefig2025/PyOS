"""The line editor and prompts are owned by PyShell."""

import sys

namespace = {"__name__": "__main__"}
while line := sys.stdin.readline():
    if line.rstrip().endswith(":"):
        while (more := sys.stdin.readline()).strip():
            line += more
    try:
        exec(compile(line, "<stdin>", "single"), namespace)
    except Exception as exc:
        import traceback

        traceback.print_exception(exc)
