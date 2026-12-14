#!/bin/sh
# Mirror freehand-tools + global Freehand instructions to the M1 machine.
# Override the SSH host with FH_SYNC_HOST (default: m1).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
host="${FH_SYNC_HOST:-m1}"

rsync -a --delete --exclude '__pycache__' "$here/" "$host:Documents/sources-test/freehand-tools/"
ssh "$host" 'cd ~/Documents/sources-test/freehand-tools && ./install.sh >/dev/null && /usr/bin/python3 tests/test_tools.py | tail -1'
rsync -a ~/.freehand/AGENTS.md "$host:.freehand/AGENTS.md"
rsync -a ~/.freehand/skills/freehand-tools/SKILL.md "$host:.freehand/skills/freehand-tools/SKILL.md"
echo "synced freehand-tools, AGENTS.md and freehand-tools skill to $host"
