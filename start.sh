#!/usr/bin/env bash
# Review shell (API + Vite). Not the headless CLI. Not Next.js.
# From the repository root: ./start.sh
# Vite: 127.0.0.1:5173   API: 127.0.0.1:8080
set -euo pipefail
cd "$(dirname "$0")"
python_posix="backend/.venv/bin/python"
python_win="backend/.venv/Scripts/python.exe"
if [[ -x "$python_posix" ]]; then
  exec "$python_posix" -m aerobim.tools.run_review_stand "$@"
fi
if [[ -x "$python_win" ]]; then
  exec "$python_win" -m aerobim.tools.run_review_stand "$@"
fi
echo "backend/.venv not found. From backend/:"
echo "  python3.12 -m venv .venv"
echo "  .venv/bin/python -m pip install -e \".[dev,raster]\""
echo "Review shell needs Node 22.22.2+. Headless demo CLI (aerobim-demo / run_demo_ifc_acceptance_gate) does not."
exit 1
