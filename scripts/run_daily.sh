#!/usr/bin/env bash
# Linux/macOS: run the daily job (use from cron, e.g. "0 10 * * * /path/to/scripts/run_daily.sh")
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
mkdir -p "$ROOT/data/logs"
"$ROOT/.venv/bin/python" -m denguewatch run-daily >> "$ROOT/data/logs/run_daily.log" 2>&1
