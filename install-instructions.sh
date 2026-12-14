#!/bin/sh
# Install the example AGENTS.md and freehand-tools skill into ~/.freehand.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dst="${FREEHAND_HOME:-$HOME/.freehand}"
mkdir -p "$dst/skills/freehand-tools"
if [ -f "$dst/AGENTS.md" ]; then
    if grep -q "Freehand helper CLIs" "$dst/AGENTS.md"; then
        echo "AGENTS.md already contains the Freehand helper CLIs section"
    else
        cp "$dst/AGENTS.md" "$dst/AGENTS.md.bak.$(date +%Y%m%d-%H%M%S)"
        printf '\n' >> "$dst/AGENTS.md"
        cat "$here/instructions/AGENTS.md" >> "$dst/AGENTS.md"
        echo "appended helper section to $dst/AGENTS.md (backup kept)"
    fi
else
    cp "$here/instructions/AGENTS.md" "$dst/AGENTS.md"
    echo "installed $dst/AGENTS.md"
fi
cp "$here/instructions/skills/freehand-tools/SKILL.md" "$dst/skills/freehand-tools/SKILL.md"
echo "installed $dst/skills/freehand-tools/SKILL.md"
