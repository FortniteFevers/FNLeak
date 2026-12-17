#!/bin/zsh
set -e
cd "${0:A:h}"
if [[ ! -f dist/index.html ]]; then
    npm run build
fi
exec .venv/bin/python main.py "$@"
