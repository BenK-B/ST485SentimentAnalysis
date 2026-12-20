#!/usr/bin/env bash
# One-click setup + run (Mac / Linux). Usage: bash run_mac_linux.sh [--quick]
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "First run: setting up (1-2 minutes)..."
  python3 -m venv .venv
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -r requirements.txt
fi
./.venv/bin/python necec_scraper.py "$@"
