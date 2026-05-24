#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if ! python3 -c "import flask" 2>/dev/null; then
  python3 -m pip install -r requirements.txt
fi
exec python3 app.py
