#!/usr/bin/env bash
# Stafette auf macOS/Linux starten:  ./start.sh
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r backend/requirements.txt
if [ ! -f .venv/stt-versucht ]; then
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r backend/requirements-stt.txt || true
  touch .venv/stt-versucht
fi
exec .venv/bin/python run.py
