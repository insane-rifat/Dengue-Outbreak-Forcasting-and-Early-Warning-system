#!/usr/bin/env bash
# Build the public static site from the database. Used by the GitHub job and on a laptop.
#   bash scripts/build_site.sh            (online: collects new DGHS reports and weather)
#   OFFLINE=1 bash scripts/build_site.sh  (no internet steps)
# Result: frontend/dist/ (a static website). Every step is idempotent.
set -uo pipefail
cd "$(dirname "$0")/../backend"
python -m denguewatch init-db
python -m denguewatch load-seed                       # official 2026 CSV, weather, community data
python -m denguewatch community-study --if-missing    # train on community, test on official 2026 (once)
if [ "${OFFLINE:-0}" = "1" ]; then
  python -m denguewatch run-daily --offline || echo "daily job reported a problem; continuing with last good data"
else
  python -m denguewatch run-daily || echo "daily job reported a problem (e.g. DGHS site down); continuing with last good data"
fi
rm -rf ../frontend/public/data
python -m denguewatch export-static ../frontend/public/data
cd ../frontend
VITE_STATIC=1 npx vite build --base "${SITE_BASE:-./}"
