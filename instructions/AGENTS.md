## Freehand helper CLIs

These small CLIs are installed in `~/.local/bin` (source: `~/Documents/sources-test/freehand-tools/`). Prefer them over ad-hoc shell/Python when they fit:

- `fh-ctx` — inspect/validate/trim the current transcript (`fh-ctx list`, `fh-ctx trim IDX --summary ...`); auto-discovers the active session (also from subdirectories).
- `fh-edit` — safe exact-string edits (`fh-edit replace FILE --old ... --new ...`) and unified patches (`fh-edit patch`).
- `fh-read` / `fh-grep` — bounded numbered file reads and capped search results.
- `fh-image` — attach a local image to the transcript as `input_image` (use this instead of hand-writing base64 JSON).
- `fh-todo` — durable per-project todo list outside the transcript.
- `fh-parallel` — run independent shell commands concurrently.

Run `<tool> --help` for options, or read the `freehand-tools` skill at `~/.freehand/skills/freehand-tools/SKILL.md` for the full cheat sheet.

Maintaining these tools: source of truth is `~/Documents/sources-test/freehand-tools/` (README.md → "Editing and mirroring these tools"). Edit there, run `tests/test_tools.py` with both `python3` and `/usr/bin/python3`, and mirror to the M1 with `~/Documents/sources-test/freehand-tools/sync-m1.sh`.
