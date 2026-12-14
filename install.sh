#!/bin/sh
# Install freehand-tools into ~/.local/bin (or $FH_TOOLS_BIN).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dest="${FH_TOOLS_BIN:-$HOME/.local/bin}"
mkdir -p "$dest"
for t in fh-ctx fh-edit fh-read fh-grep fh-image fh-todo fh-parallel; do
    ln -sf "$here/$t" "$dest/$t"
done
echo "installed freehand-tools into $dest"
ls -l "$dest"/fh-* 2>/dev/null || true
