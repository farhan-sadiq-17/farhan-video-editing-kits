#!/bin/bash
# One-time setup. The three kits share it, so running it once is enough. Safe to run again.
cd "$(dirname "$0")" || exit 1
HOME_KIT="$HOME/.ai-video-kit"; export PATH="$HOME/.local/bin:$PATH"
fail() { echo; echo "SETUP FAILED: $1"; exit 1; }
[ "$(uname -m)" = arm64 ] || fail "this kit needs an Apple Silicon Mac (M1 or newer)."
echo "1/3  Python tool (uv)"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh || fail "could not install uv. Check the internet connection."
command -v uv >/dev/null || fail "uv was not found after the installation. Open a new Terminal and try again."
echo "2/3  Python and packages (a few hundred MB, only once)"
[ -x "$HOME_KIT/venv/bin/python" ] || uv venv --python 3.12 "$HOME_KIT/venv" || fail "could not create the Python environment."
uv pip install --python "$HOME_KIT/venv/bin/python" -r requirements.txt || fail "could not install the packages."
echo "3/3  Check"
bash run.sh doctor || fail "the check above did not pass."
echo; echo "SETUP DONE."
