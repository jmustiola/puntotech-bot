#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f .env ]]; then
    echo "Falta el archivo .env" >&2
    exit 1
fi

set -a
source .env
set +a

uv run main.py
