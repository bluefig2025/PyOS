"""Count meaningful source separately from upstream, generated files and output."""
import collections
import pathlib
import json
import argparse

ROOT = pathlib.Path(__file__).resolve().parents[1]


def audit():
    totals = collections.defaultdict(lambda: {"files": 0, "lines": 0, "bytes": 0})
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(p in (".git", "__pycache__", "dist") for p in rel.parts):
            continue
        suffix = path.suffix.lower()
        if "build" in rel.parts:
            if suffix not in (".c", ".h", ".py", ".s"):
                continue
            category = "Generated source"
        elif rel.parts[:2] == ("runtime", "micropython"):
            if suffix not in (".c", ".h", ".py", ".s"):
                continue
            category = "Third-party MicroPython source"
        elif rel.as_posix() == "drivers/font.py":
            category = "Third-party embedded font (public domain)"
        elif rel.parts[0] in ("tools", "scripts") or path.name == "Makefile" or suffix in (".mk", ".ld"):
            if suffix not in (".py", ".ps1", ".sh", ".mk", ".ld") and path.name != "Makefile":
                continue
            category = "Build and tooling scripts"
        elif suffix == ".py":
            category = "First-party Python"
        elif suffix in (".c", ".h"):
            category = "First-party C (including headers)"
        elif suffix == ".s":
            category = "First-party Assembly"
        else:
            continue
        data = path.read_bytes()
        totals[category]["files"] += 1
        totals[category]["lines"] += len(data.splitlines())
        totals[category]["bytes"] += len(data)
    return dict(sorted(totals.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = audit()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("Category | Files | Physical lines | Bytes")
        for category, counts in result.items():
            print("%s | %d | %d | %d" % (category, counts["files"], counts["lines"], counts["bytes"]))
        print("Physical line counts include comments and blanks; byte counts avoid formatting bias.")
        print("Build outputs are excluded; generated source is shown only in its own category.")
