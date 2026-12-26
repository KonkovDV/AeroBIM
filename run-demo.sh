#!/usr/bin/env bash
# Первый запуск: ставит программу в backend/.venv и проверяет учебный дом.
# Свой проект:   ./run-demo.sh "папка с файлами"
set -euo pipefail

update=0
if [[ "${1:-}" == "--update" ]]; then
  update=1
  shift
fi
folder="${1:-}"
[[ -z "$folder" ]] || folder="$(cd "$folder" && pwd)"
cd "$(dirname "$0")/backend"
export PIP_DISABLE_PIP_VERSION_CHECK=1
python=.venv/bin/python

if [[ ! -x $python ]]; then
  if ! command -v python3.12 >/dev/null 2>&1; then
    echo "Нужен Python 3.12, команда python3.12 не найдена. Скачать: https://www.python.org/downloads/"
    exit 1
  fi
  python3.12 -m venv .venv
fi
if ! $python -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 12))"; then
  echo "В папке backend/.venv другой Python. Удалите её и запустите ещё раз."
  exit 1
fi

if [[ $update -eq 1 ]] || ! $python -c "import aerobim" >/dev/null 2>&1; then
  echo "Ставлю библиотеки. В первый раз это занимает несколько минут."
  $python -m pip install -q -U pip
  $python -m pip install -q -e ".[raster]"
fi
$python -m aerobim.tools.check_local_launch

if [[ -n "$folder" ]]; then
  exec $python -m aerobim.tools.check_folder "$folder" --open
fi
exec $python -m aerobim.tools.demo_package --open
