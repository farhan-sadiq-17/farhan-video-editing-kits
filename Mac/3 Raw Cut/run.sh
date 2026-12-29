#!/bin/bash
# bash run.sh <step>     (without a step: list of steps)
cd "$(dirname "$0")" || exit 1
PY="$HOME/.ai-video-kit/venv/bin/python"
[ -x "$PY" ] || { echo "Run setup first:  bash setup.command"; exit 1; }
exec caffeinate -i "$PY" -X utf8 tools/kit.py "$@"
