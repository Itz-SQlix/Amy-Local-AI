#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

# shellcheck disable=SC1091
source "venv/bin/activate"

if [[ -f "chat.py" ]]; then
	exec python chat.py
else
	exec python chat.py
fi
