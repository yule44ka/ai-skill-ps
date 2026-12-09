#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ $# -gt 1 || ( $# -eq 1 && $1 != --with-crawler ) ]]; then
    echo "Usage: $0 [--with-crawler]" >&2
    exit 2
fi

ps_python="${PS_PYTHON:-python3.12}"
if [[ -x .venv/bin/python ]]; then
    ps_python=.venv/bin/python
fi

if ! command -v "$ps_python" >/dev/null; then
    echo "Install Python 3.12 or set PS_PYTHON to its executable." >&2
    exit 1
fi
if ! "$ps_python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))'; then
    echo "Python 3.12 is required. Move any older .venv aside before rerunning setup." >&2
    exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
    "$ps_python" -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m ps_agent.knowledge

if [[ ${1:-} == --with-crawler ]]; then
    .venv/bin/python -m playwright install chromium
fi

if ! command -v codex >/dev/null; then
    echo "Install the Codex CLI to use both Codex Skill modes." >&2
fi
echo "Start the app with .venv/bin/python -m ps_agent.web"
