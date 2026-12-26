#!/usr/bin/env bash
# Optional contributor Dev Container bootstrap (development only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
python3 -m venv .venv
.venv/bin/python -m pip install -U pip
.venv/bin/python -m pip install -e ".[dev,raster]"
cd "$ROOT/frontend"
npm ci
echo "Dev Container extras are .[dev,raster]. Headless demo CLI: python -m aerobim.tools.run_demo_ifc_acceptance_gate from backend/."
echo "Do not export a closed sign-off profile. Closed contour uses the Docker image track."
