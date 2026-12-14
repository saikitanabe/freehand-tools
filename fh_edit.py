"""fh-edit: safe exact-string edits and unified-patch application."""
from __future__ import annotations

import argparse
import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def atomic_write(path: Path, text: str) -> None:
    path = Path(path)
    st = path.stat() if path.exists() else None
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if st is not None:
            os.chmod(tmp, st.st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def format_diff(old: str, new: str, path: Path, max_lines: int) -> tuple[int, int, list[str]]:
    old_lines = old.splitlines(keepends=True)
    new_lines = new.splitlines(keepends=True)
    diff = list(difflib.unified_diff(old_lines, new_lines,
                                     fromfile="a/" + str(path), tofile="b/" + str(path), n=2))
    added = sum(1 for l in diff if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff if l.startswith("-") and not l.startswith("---"))
    lines = [l.rstrip("\n") for l in diff]
    if len(lines) > max_lines:
        omitted = len(lines) - max_lines
        lines = lines[:max_lines] + [f"… [{omitted} diff lines omitted]"]
    return added, removed, lines


def cmd_replace(args) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"fh-edit: file not found: {path}", file=sys.stderr)
        return 1
    if args.old_file:
        if args.old or args.new:
            print("fh-edit: use either --old/--new or --old-file/--new-file", file=sys.stderr)
            return 2
        old_text = Path(args.old_file).read_text(encoding="utf-8")
        new_text = Path(args.new_file).read_text(encoding="utf-8") if args.new_file else ""
        pairs = [(old_text, new_text)]
    else:
        if not args.old:
            print("fh-edit: --old (or --old-file) is required", file=sys.stderr)
            return 2
        if len(args.old) != len(args.new):
            print("fh-edit: --old and --new must be given the same number of times", file=sys.stderr)
            return 2
        pairs = list(zip(args.old, args.new))
    try:
        original = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"fh-edit: not a UTF-8 text file: {path}", file=sys.stderr)
        return 1
    text = original
    for n, (old, new) in enumerate(pairs, 1):
        if old == "":
            print(f"fh-edit: edit #{n}: old text is empty", file=sys.stderr)
            return 2
        count = text.count(old)
        if count == 0:
            print(f"fh-edit: edit #{n}: old text not found in {path}", file=sys.stderr)
            return 1
        if count > 1 and not args.all:
            print(f"fh-edit: edit #{n}: old text occurs {count} times in {path}; "
                  "add more context or pass --all", file=sys.stderr)
            return 1
        text = text.replace(old, new) if args.all else text.replace(old, new, 1)
    if text == original:
        print("fh-edit: no changes")
        return 0
    added, removed, diff_lines = format_diff(original, text, path, args.max_diff_lines)
    if args.dry_run:
        print(f"would patch {path} (+{added} -{removed})")
    else:
        atomic_write(path, text)
        print(f"patched {path} (+{added} -{removed})")
    for line in diff_lines:
        print(line)
    return 0


def cmd_patch(args) -> int:
    if args.patchfile in (None, "-"):
        patch = sys.stdin.buffer.read()
        source = "stdin"
    else:
        p = Path(args.patchfile)
        if not p.is_file():
            print(f"fh-edit: patch file not found: {p}", file=sys.stderr)
            return 1
        patch = p.read_bytes()
        source = str(p)
    workdir = Path(args.dir)
    if not workdir.is_dir():
        print(f"fh-edit: directory not found: {workdir}", file=sys.stderr)
        return 1
    git = shutil.which("git")
    if not git:
        print("fh-edit: git is required for applying patches", file=sys.stderr)
        return 1
    base = [git, "apply", f"-p{args.strip}", "--whitespace=nowarn"]
    if args.reverse:
        base.append("--reverse")
    check = subprocess.run([*base, "--check"], input=patch, cwd=str(workdir),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check.returncode != 0:
        print("fh-edit: patch does not apply:", file=sys.stderr)
        sys.stderr.write(check.stderr.decode("utf-8", "replace")[:2000])
        return 1
    if args.dry_run:
        print(f"patch would apply cleanly to {workdir} (from {source})")
        return 0
    proc = subprocess.run(base, input=patch, cwd=str(workdir),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        print("fh-edit: patch failed:", file=sys.stderr)
        sys.stderr.write(proc.stderr.decode("utf-8", "replace")[:2000])
        return 1
    print(f"applied patch to {workdir} (from {source})")
    if args.verbose:
        stat = subprocess.run([git, "apply", f"-p{args.strip}", "--stat"], input=patch,
                              cwd=str(workdir), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        print(stat.stdout.decode("utf-8", "replace").rstrip())
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fh-edit",
        description="Safely edit files: exact-string replacements or unified patches.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("replace", help="exact string replacement(s) in one file")
    p.add_argument("file")
    p.add_argument("--old", action="append", default=[], help="text to find (repeatable)")
    p.add_argument("--new", action="append", default=[], help="replacement (repeatable)")
    p.add_argument("--old-file", help="read the old text from a file")
    p.add_argument("--new-file", help="read the new text from a file (default: empty)")
    p.add_argument("--all", action="store_true", help="replace all occurrences")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-diff-lines", type=int, default=80)

    p = sub.add_parser("patch", help="apply a unified diff (default: stdin)")
    p.add_argument("patchfile", nargs="?", default=None)
    p.add_argument("--dir", default=".")
    p.add_argument("--strip", "-p", type=int, default=1)
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--verbose", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "replace":
        return cmd_replace(args)
    if args.command == "patch":
        return cmd_patch(args)
    return 2
