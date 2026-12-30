#!/bin/sh
# Gets the tool ready on macOS and Linux. Safe to run again.
set -eu
cd "$(dirname "$0")"
new=""
if ! command -v uv >/dev/null; then
  echo "Installing uv, which runs the tool"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
  new="open a new terminal in this folder, "
fi
uv sync
uv run autoapply doctor
echo "Next: ${new}run claude and type /setup"
