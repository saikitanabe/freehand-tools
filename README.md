# freehand-tools

Small, Python 3.9-compatible CLI helpers for agents running inside Freehand (and useful in plain shells).
Installed as symlinks in `~/.local/bin` by `./install.sh`.

| Tool | What it does |
| --- | --- |
| `fh-ctx` | Inspect / validate / safely edit the current Freehand transcript (`list`, `show`, `trim`, `clear-reasoning`, `drop`, `validate`). Discovers the active session by cwd or nearest ancestor dir + session lock; `--session ID|DIR` or `--transcript FILE` override. Every edit writes `transcript.json.fh-ctx.bak` first. |
| `fh-edit` | `fh-edit replace FILE --old ... --new ...` exact-string edits (unique by default, `--all`, `--old-file`/`--new-file`, `--dry-run`, compact diff, atomic write preserving mode) and `fh-edit patch [FILE]` unified diffs via `git apply` (stdin by default, `--dir`, `-p/--strip`, `--reverse`, `--dry-run`). |
| `fh-read` | `fh-read FILE [-n OFFSET] [-l LIMIT] [--all] [--max-width N]` — numbered, bounded file reads; rejects binaries. |
| `fh-grep` | `fh-grep PATTERN [PATHS...] [-i] [-F] [--files-only] [--max-matches N] [--glob G] [--hidden] [--all]` — bounded search (ripgrep if available, Python fallback), skips `node_modules`/build dirs unless `--all`. |
| `fh-image` | `fh-image PATH [--text TEXT] [--max-dim N] [--detail auto|low|high]` — attaches a local PNG/JPEG/GIF/WebP to the transcript as a proper `input_image` part (downscales via `sips` when needed). Visible on the next model call. |
| `fh-todo` | Durable per-project todo list outside the transcript (`add`, `list [--open] [--json]`, `done`, `open`, `edit`, `rm`, `clear --done|--all`, `path`). Stored under `~/.local/share/freehand-tools/todos/` (override `FH_TODO_FILE`). |
| `fh-parallel` | `fh-parallel "cmd1" "cmd2" ...` — runs independent shell commands concurrently with labels, timing, exit codes, per-command timeout, bounded output + full-output temp paths; `--file`, `--max-output`, `--timeout`, `--quiet-empty`. |

Tests: `python3 tests/test_tools.py` (also passes with `/usr/bin/python3` 3.9).

## Example AGENTS.md and where to place it

The repo includes example instruction files under `instructions/`:

- **Global instructions:** `instructions/AGENTS.md` → place/merge at
  `~/.freehand/AGENTS.md`. Freehand injects it into every new session as
  `<user_instructions>` (before the project instructions).
- **Global skill:** `instructions/skills/freehand-tools/SKILL.md` → place at
  `~/.freehand/skills/freehand-tools/SKILL.md`. Every session lists its name and
  description under `<skills>`.
- **Project-only alternative:** copy `instructions/AGENTS.md` to the project's
  `AGENTS.md` or `CLAUDE.md` (loaded for trusted folders), and/or put the skill at
  `<repo>/.agents/skills/freehand-tools/SKILL.md` or
  `<repo>/.freehand/skills/freehand-tools/SKILL.md`.

One command to install the global files (merges into an existing
`~/.freehand/AGENTS.md` with a timestamped backup):

```sh
./install-instructions.sh
```

(`FREEHAND_HOME` overrides `~/.freehand` if you use a custom Freehand home.)

## How the next Freehand session learns about these tools

- `~/.freehand/AGENTS.md` (global user instructions) contains a short paragraph naming all `fh-*` commands and how to get help. Freehand injects it into every new session as `<user_instructions>` (verified with `freehand.session.context_block`).
- `~/.freehand/skills/freehand-tools/SKILL.md` is a Freehand/Agent Skill with the full command cheat sheet. Every session sees its name + description under `<skills>` and can read the file when a task needs it.
- Project-level `AGENTS.md`/`CLAUDE.md` is also loaded if a folder is trusted; copy the paragraph there if you want it only for one project.

## Editing and mirroring these tools

**Source of truth:** this directory (`~/Documents/sources-test/freehand-tools/`). Put all changes here — do not edit `~/.local/bin/fh-*`, because those are symlinks into this directory (changes to the scripts take effect immediately; adding a new command needs `./install.sh`).

Layout and conventions:
- `fh-*` — thin executable launchers that add this directory to `sys.path` and call `<module>.main()`.
- `fh_common.py` — shared transcript discovery/stats/safe-save helpers; `fh_ctx.py`, `fh_image.py`, `fh_edit.py`, `fh_search.py`, `fh_todo.py`, `fh_parallel.py` — implementations.
- Keep everything **Python 3.9-compatible** and stdlib-only: keep `from __future__ import annotations` at the top, avoid 3.10+ syntax, and use `sips` only optionally.
- Update `tests/test_tools.py` for any behavior change. Run the suite with both pythons:
  ```sh
  cd ~/Documents/sources-test/freehand-tools
  python3 tests/test_tools.py && /usr/bin/python3 tests/test_tools.py
  ```
- Adding a new `fh-*` command: create module + launcher, add the name to `install.sh` (so it gets a symlink), document it in `README.md`, and mention it in `~/.freehand/AGENTS.md` and `~/.freehand/skills/freehand-tools/SKILL.md`.
- Instructions live outside this directory: the always-on blurb is `~/.freehand/AGENTS.md` (edit only its "Freehand helper CLIs" section if other instructions exist), and the detailed cheat sheet is `~/.freehand/skills/freehand-tools/SKILL.md`.
- Mirror everything to the M1 (tools, symlinks, tests, and both instruction files) with:
  ```sh
  ./sync-m1.sh
  ```
  It rsyncs this directory to `m1:Documents/sources-test/freehand-tools/`, runs `./install.sh` and the Python 3.9 tests on the M1, then copies `~/.freehand/AGENTS.md` and the `freehand-tools` skill. Manual equivalent if needed:
  ```sh
  rsync -a --delete --exclude '__pycache__' ~/Documents/sources-test/freehand-tools/ m1:Documents/sources-test/freehand-tools/
  ssh m1 'cd ~/Documents/sources-test/freehand-tools && ./install.sh && /usr/bin/python3 tests/test_tools.py'
  rsync -a ~/.freehand/AGENTS.md m1:.freehand/AGENTS.md
  rsync -a ~/.freehand/skills/freehand-tools/SKILL.md m1:.freehand/skills/freehand-tools/SKILL.md
  ```
