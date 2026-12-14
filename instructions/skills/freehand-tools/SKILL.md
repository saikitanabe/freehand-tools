---
name: freehand-tools
description: Command reference for the fh-* helper CLIs - safe transcript inspection/editing (fh-ctx), exact edits and patches (fh-edit), bounded read/grep, image injection into the transcript (fh-image), durable per-project todos (fh-todo), and parallel shell commands (fh-parallel).
---
# freehand-tools cheat sheet

All commands are in `~/.local/bin` (also at `~/Documents/sources-test/freehand-tools/`).
They are Python 3.9+ stdlib-only. Run `<tool> --help` for full flags.

## fh-ctx — transcript inspector/pruner
Auto-discovers the active Freehand session for the cwd or nearest ancestor dir (prefers the session whose turn lock is held). Override with `--session <id|dir>` or `--transcript <file>`.
- `fh-ctx list [--start N --end N] [--preview N]` — index, role, kind, chars, ~tokens, preview.
- `fh-ctx show IDX [--raw]` — one item as JSON (image data URIs redacted unless `--raw`).
- `fh-ctx trim IDX [--keep-head 300 --keep-tail 300] [--summary TEXT]` — shrink a tool/text item.
- `fh-ctx clear-reasoning [IDX...]` — drop `reasoning_content` fields.
- `fh-ctx drop IDX... [--force]` — delete items; refuses to break tool call/result pairing unless `--force`.
- `fh-ctx validate [--strict]` — check JSON structure and tool pairing.
Every edit validates JSON, writes atomically, and leaves `transcript.json.fh-ctx.bak`. Changes are picked up by Freehand on the next model call.

## fh-edit — safe file edits
- `fh-edit replace FILE --old 'old' --new 'new' [--all] [--dry-run]` — exact match; unique by default; repeatable `--old/--new` pairs; also `--old-file/--new-file`. Prints a diff, writes atomically, preserves mode.
- `fh-edit patch [FILE] [--dir DIR] [-p N] [--reverse] [--dry-run]` — unified diff from FILE or stdin via `git apply` (works outside git repos).

## fh-read / fh-grep — bounded reading and searching
- `fh-read FILE [-n OFFSET] [-l LIMIT] [--all] [--max-width 500]` — numbered lines with a header; rejects binary files.
- `fh-grep PATTERN [PATHS...] [-i] [-F] [--files-only] [--max-matches 100] [--glob G] [--hidden] [--all]` — uses ripgrep if present, Python fallback otherwise; skips hidden/build dirs (`node_modules`, `.git`, `dist`, ...) unless `--all`; truncates wide lines and caps matches.

## fh-image — attach an image to the transcript
- `fh-image PATH [--text TEXT] [--max-dim 1024] [--detail auto|low|high]` — PNG/JPEG/GIF/WebP; downscales via `sips` if needed; appends a user item with a proper `input_image` part (visible next call).

## fh-todo — durable per-project todos (outside the transcript)
- `fh-todo add TEXT...` · `fh-todo list [--open] [--json]` · `fh-todo done ID...` · `fh-todo open ID...` · `fh-todo edit ID TEXT...` · `fh-todo rm ID...` · `fh-todo clear [--done|--all]` · `fh-todo path`
Stored under `~/.local/share/freehand-tools/todos/` (override `FH_TODO_FILE`).

## fh-parallel — concurrent independent commands
- `fh-parallel "cmd one" "cmd two" [--timeout 120] [--max-output 12000] [--quiet-empty] [--file cmds.txt]`
Each command runs with `bash -lc` in parallel; prints labelled exit code/time/output in original order; truncates long outputs and saves full text to a temp path.

## Maintaining these tools
Source of truth: `~/Documents/sources-test/freehand-tools/` (see `README.md` → "Editing and mirroring these tools").
Edit the scripts there — `~/.local/bin/fh-*` are symlinks into that directory. Keep code Python 3.9-compatible
(`from __future__ import annotations`, stdlib only), update `tests/test_tools.py`, and run it with both
`python3 tests/test_tools.py` and `/usr/bin/python3 tests/test_tools.py`. If you add a command, add it to
`install.sh`, `README.md`, `~/.freehand/AGENTS.md` and this skill. Mirror everything to the M1 with
`~/Documents/sources-test/freehand-tools/sync-m1.sh` (rsyncs the tools, re-installs symlinks, runs the 3.9 tests
there, and copies `~/.freehand/AGENTS.md` + this SKILL.md to `m1`).
