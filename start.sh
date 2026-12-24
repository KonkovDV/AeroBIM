#!/usr/bin/env bash
# Страница в браузере: http://127.0.0.1:5173. Сначала один раз ./run-demo.sh.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x backend/.venv/bin/python ]]; then
  echo "Программа ещё не установлена. Сначала запустите ./run-demo.sh"
  echo "Для страницы нужен ещё Node 22.22.2+ с nodejs.org."
  exit 1
fi
exec backend/.venv/bin/python -m aerobim.tools.run_review_stand "$@"
