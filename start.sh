#!/usr/bin/env sh
# WHEREABOUTS one-command start (macOS / Linux). Thin wrapper around scripts/start.py
# Usage: ./start.sh [--no-browser] [--skip-install] ...
set -eu
cd "$(dirname "$0")"
exec python3 scripts/start.py "$@"
