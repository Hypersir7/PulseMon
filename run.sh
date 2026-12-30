#!/usr/bin/env bash
# Launch PulseMon from any directory, preferring the project's local virtualenv.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [[ -x "$DIR/.venv/bin/python" ]]; then
  PYTHON="$DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
else
  echo "PulseMon: Python 3 was not found. Install Python 3.10+ and the dependencies in requirements.txt." >&2
  exit 1
fi

if ! "$PYTHON" -c 'import PyQt6, psutil' >/dev/null 2>&1; then
  echo "PulseMon: missing dependencies for $PYTHON." >&2
  echo "Create a virtualenv and install them with: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

exec "$PYTHON" -m pulsecore.main "$@"
