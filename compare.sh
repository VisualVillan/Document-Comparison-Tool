#!/usr/bin/env sh
# Thesis Version Compare - launcher for macOS and Linux
cd "$(dirname "$0")" || exit 1

if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Python 3 was not found. Install it from https://www.python.org/downloads/"
  exit 1
fi

echo ""
echo "  Starting the comparer... it will open in your browser."
echo "  Press Ctrl+C here to stop it."
echo ""
exec "$PY" app.py
