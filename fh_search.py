"""fh-read and fh-grep: bounded file reading and searching for agents."""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".mypy_cache", ".pytest_cache"}


def cmd_read(argv) -> int:
    p = argparse.ArgumentParser(prog="fh-read", description="Read a text file with line numbers and bounds.")
    p.add_argument("file")
    p.add_argument("-n", "--offset", type=int, default=1, help="first line (1-based, default 1)")
    p.add_argument("-l", "--limit", type=int, default=200, help="max lines (default 200)")
    p.add_argument("--all", action="store_true", help="read all lines from offset")
    p.add_argument("--max-width", type=int, default=500, help="clip lines wider than this")
    a = p.parse_args(argv)
    path = Path(a.file)
    if not path.is_file():
        print(f"fh-read: file not found: {path}", file=sys.stderr)
        return 1
    data = path.read_bytes()
    if b"\x00" in data[:8192]:
        print(f"fh-read: binary file: {path}", file=sys.stderr)
        return 1
    lines = data.decode("utf-8", errors="replace").splitlines()
    total = len(lines)
    start = max(1, a.offset)
    if total == 0:
        print(f"# {path}: empty file")
        return 0
    if start > total:
        print(f"# {path}: {total} lines (offset {start} is past the end)")
        return 0
    if a.all:
        end = total
    else:
        end = min(total, start + max(1, a.limit) - 1)
    print(f"# {path}: lines {start}-{end} of {total}")
    for n in range(start, end + 1):
        line = lines[n - 1]
        if len(line) > a.max_width:
            extra = len(line) - a.max_width
            line = line[:a.max_width] + f" …[+{extra} chars]"
        print(f"{n:>6}\t{line}")
    return 0


def _rg_grep(a, paths):
    rg = shutil.which("rg")
    if not rg:
        return None
    cmd = [rg, "--color", "never", "--no-heading"]
    if a.files_only:
        cmd += ["--files-with-matches"]
    else:
        cmd += ["--line-number", "--with-filename"]
    if a.ignore_case:
        cmd.append("-i")
    if a.fixed:
        cmd.append("-F")
    if a.hidden:
        cmd.append("--hidden")
    if a.all:
        cmd.append("--no-ignore")
    else:
        for skip in sorted(SKIP_DIRS):
            cmd += ["-g", f"!{skip}/**", "-g", f"!**/{skip}/**"]
    for g in a.glob:
        cmd += ["-g", g]
    cmd += ["--", a.pattern] + paths
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode == 2:
        print(proc.stderr.strip()[:1000], file=sys.stderr)
        return 2, 0, 0
    raw = [line for line in proc.stdout.splitlines() if line]
    if a.files_only:
        capped = len(raw) > a.max_matches
        files = raw[:a.max_matches]
        for f in files:
            print(f)
        print(f"# {len(files)} files with matches" + (f" (capped at {a.max_matches})" if capped else ""))
        return (0 if files else 1), len(files), len(files)
    capped = len(raw) > a.max_matches
    count = 0
    files = set()
    for line in raw[:a.max_matches]:
        try:
            fname, lineno, text = line.split(":", 2)
        except ValueError:
            print(line[:a.max_width])
            count += 1
            continue
        files.add(fname)
        if len(text) > a.max_width:
            text = text[:a.max_width] + f" …[+{len(text) - a.max_width} chars]"
        print(f"{fname}:{lineno}: {text}")
        count += 1
    print(f"# {count} match(es) in {len(files)} file(s)" + (f" (capped at {a.max_matches})" if capped else ""))
    return (0 if count else 1), count, len(files)


def _py_grep(a, paths):
    try:
        flags = re.IGNORECASE if a.ignore_case else 0
        pat = re.compile(re.escape(a.pattern) if a.fixed else a.pattern, flags)
    except re.error as exc:
        print(f"fh-grep: bad pattern: {exc}", file=sys.stderr)
        return 2, 0, 0
    files = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            for root, dirs, names in os.walk(str(p)):
                if not (a.hidden or a.all):
                    dirs[:] = [d for d in dirs if not d.startswith(".")]
                if not a.all:
                    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                dirs.sort()
                for name in sorted(names):
                    if not (a.hidden or a.all) and name.startswith("."):
                        continue
                    fp = Path(root) / name
                    if a.glob and not any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(str(fp), g) for g in a.glob):
                        continue
                    files.append(fp)
        else:
            print(f"fh-grep: path not found: {raw}", file=sys.stderr)
            return 2, 0, 0
    count = 0
    matched_files = set()
    capped = False
    for fp in files:
        try:
            if fp.stat().st_size > 5_000_000:
                continue
            data = fp.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:4096]:
            continue
        text = data.decode("utf-8", errors="replace")
        display = str(fp)
        for lineno, line in enumerate(text.splitlines(), 1):
            if pat.search(line):
                matched_files.add(display)
                if a.files_only:
                    print(display)
                    break
                if count >= a.max_matches:
                    capped = True
                    break
                shown = line
                if len(shown) > a.max_width:
                    shown = shown[:a.max_width] + f" …[+{len(shown) - a.max_width} chars]"
                print(f"{display}:{lineno}: {shown}")
                count += 1
        if capped:
            break
    nfiles = len(matched_files)
    if a.files_only:
        print(f"# {nfiles} files with matches" + (f" (capped at {a.max_matches})" if capped else ""))
        return (0 if nfiles else 1), nfiles, nfiles
    print(f"# {count} match(es) in {nfiles} file(s)" + (f" (capped at {a.max_matches})" if capped else ""))
    return (0 if count else 1), count, nfiles


def cmd_grep(argv) -> int:
    p = argparse.ArgumentParser(prog="fh-grep", description="Search files with bounded output.")
    p.add_argument("pattern")
    p.add_argument("paths", nargs="*", default=None)
    p.add_argument("-i", "--ignore-case", action="store_true")
    p.add_argument("-F", "--fixed", action="store_true", help="literal string search")
    p.add_argument("--max-matches", type=int, default=100)
    p.add_argument("--files-only", action="store_true")
    p.add_argument("--glob", action="append", default=[], help="filename glob filter (repeatable)")
    p.add_argument("--hidden", action="store_true")
    p.add_argument("--all", action="store_true", help="include ignored/hidden files and dirs")
    p.add_argument("--max-width", type=int, default=300)
    a = p.parse_args(argv)
    paths = a.paths or ["."]
    res = _rg_grep(a, paths)
    if res is None:
        res = _py_grep(a, paths)
    return res[0]


def main(mode: str, argv=None) -> int:
    if mode == "read":
        return cmd_read(sys.argv[1:] if argv is None else argv)
    return cmd_grep(sys.argv[1:] if argv is None else argv)
