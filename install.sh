#!/usr/bin/env bash
# Install a desktop launcher for PulseMon for the current user.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS_DIR="$DATA_HOME/applications"
ENTRY="$APPS_DIR/pulsemon.desktop"

mkdir -p "$APPS_DIR"
EXEC_PATH="$(printf '%s' "$DIR/run.sh" | sed 's/[\\"`$]/\\&/g')"

cat > "$ENTRY" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=PulseMon
Comment=System, GPU & Memory Monitor
Exec="$EXEC_PATH"
Icon=$DIR/assets/pulsemon.png
Terminal=false
Categories=System;Monitor;Utility;
StartupWMClass=PulseMon
EOF

chmod 644 "$ENTRY"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

echo "Installed desktop entry: $ENTRY"
