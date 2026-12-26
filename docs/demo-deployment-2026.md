# Demo Deployment Guide (2026)

> **Claim level:** Engineering runbook. Not a real-project SLA or accuracy claim.
> `AEROBIM_SIGNOFF_PROFILE=customer_pilot_demo` is an honest-scope contour:
> clash/MEP stay `SKIPPED`, never faked. FAILED engines still block `summary.passed`,
> and outbound LLM egress is denied.

---

## Быстрый старт (авто-выбор)

```bash
# Linux / macOS
./deploy/demo/setup-demo.sh

# Windows CMD / Explorer
deploy\demo\setup-demo.bat

# PowerShell
.\deploy\demo\setup-demo.ps1
```

Скрипт автоматически определяет лучший режим: Docker → UI → CLI.

---

## Дерево выбора режима

| Режим | Что нужно | Что показывает | Команда |
|---|---|---|---|
| **A — Headless CLI** | Python 3.12 | Терминал: находки, BCF | `setup-demo.sh cli` |
| **B — UI оболочка** | Python 3.12 + Node 22.22.2+ | Браузер: 3D, лист, HITL | `setup-demo.sh ui` |
| **C — Docker API** | Docker ≥ 24 | API на 127.0.0.1 | `setup-demo.sh docker` |
| **C+ — Docker+UI** | Docker + Node 22.22.2+ | Браузер полный стек | `setup-demo.sh docker-full` |
| **D — Air-gap** | Docker + бандл | API offline | `setup-demo.sh airgap` |

---

## Режим A: CLI без браузера

### Требования
- Python 3.12 (из [python.org](https://www.python.org/), не Microsoft Store)
- git clone

### Windows
```powershell
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,raster]"
.\.venv\Scripts\python.exe -m aerobim.tools.run_demo_ifc_acceptance_gate
```

### Linux / macOS
```bash
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,raster]"
python -m aerobim.tools.run_demo_ifc_acceptance_gate
```

### Ожидаемый результат
`summary.passed=false` — норма. Учебный комплект содержит посаженные дефекты.

### Troubleshooting A
| Проблема | Решение |
|---|---|
| `py -3.12 not found` | Скачайте CPython 3.12 с python.org, не из Microsoft Store |
| `IfcOpenShell import error` (Windows) | Установите Microsoft VC++ 2015-2022 x64 Redistributable |
| `No module named aerobim` | Запускайте через `backend\.venv\Scripts\python.exe` (или активируйте venv), не системный `python` |
| Предупреждения в pip | Не стопают запуск. Ошибка exit 2 останавливает |
| Кириллица в пути (Windows) | Положите клон в `C:\AeroBIM` |
| Диагностика | `.\check-launch.bat` (Windows) / `./check-launch.sh` (Linux/macOS) |

---

## Режим B: UI оболочка

### Требования
- Python 3.12
- Node 22.22.2+, npm
- venv уже создан (шаг режима A выполнен хотя бы один раз)

### Windows
```powershell
# из корня клона
.\start.bat
```

### Linux / macOS
```bash
./start.sh
```

### Или одной командой
```bash
./deploy/demo/setup-demo.sh ui
```

API: `http://127.0.0.1:8080` · UI: `http://127.0.0.1:5173`

### Troubleshooting B
| Проблема | Решение |
|---|---|
| `backend/.venv not found` | Сначала создайте venv (см. режим A) |
| Порт 8080 занят | Остановите предыдущий `start.bat` / `aerobim-backend` Docker и запустите снова |
| `npm` не найден | Установите [Node.js 22 LTS](https://nodejs.org/) |
| CORS-ошибки | `AEROBIM_CORS_ORIGINS` должен включать адрес Vite |

---

## Режим C: Docker

### Требования
- Docker Engine ≥ 24 или Docker Desktop
- Docker Compose plugin (v2: `docker compose`)

### Одной командой
```bash
./deploy/demo/setup-demo.sh docker
```

### Вручную
```bash
# Сборка и запуск
# (--build можно опустить после первого запуска)
docker compose -f docker-compose.demo.yml up --build -d

# Проверка
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/v1/system/capabilities

# Логи
docker compose -f docker-compose.demo.yml logs -f

# Остановка
docker compose -f docker-compose.demo.yml down

# Полный сброс (удаление отчётов)
docker compose -f docker-compose.demo.yml down -v
```

### Добавление UI (Vite на хосте)
```bash
./deploy/demo/setup-demo.sh docker-full
# или вручную:
cd frontend && npm ci && VITE_API_BASE_URL=http://127.0.0.1:8080 npm run dev
```

### Windows
```bat
deploy\demo\setup-demo.bat docker
rem PowerShell:
.\deploy\demo\setup-demo.ps1 -Mode docker
.\deploy\demo\setup-demo.ps1 -Mode docker-full
```

### Troubleshooting C
| Проблема | Решение |
|---|---|
| `Cannot connect to Docker daemon` | Запустите Docker Desktop |
| `port is already allocated` | `docker compose -f docker-compose.demo.yml down` и повторите |
| `volume is in use` | `docker compose -f docker-compose.demo.yml down -v` |
| `permission denied /data/reports` | `docker compose -f docker-compose.demo.yml down -v` (удаляет volume) |
| `docker-compose: command not found` | Используйте `docker compose` (v2 plugin) |

---

## Сеть показа

Анонимный API этого стека слушает только `127.0.0.1`. В локальную сеть его не публикуем. Оболочка открывается на порту 5173. Порт 3000 этому показу не принадлежит.

---

## Режим D: Air-gap / закрытый контур

Подробно: [`docs/offline-deployment-2026.md`](offline-deployment-2026.md)

### Подготовка (online, один раз)
```bash
cd backend
python -m aerobim.tools.offline_bundle build
python -m aerobim.tools.offline_bundle verify
python -m aerobim.tools.offline_bundle smoke
```

Бандл: `artifacts/offline-bundle/` (содержит tar, SBOM, `install_offline.sh`, `install_offline.ps1`).

### Установка (air-gap)
```bash
# Linux / macOS
cp -r artifacts/offline-bundle/ /path/to/airgap/host/bundle/
# на закрытом хосте:
bash bundle/install_offline.sh

# Windows
# Перенесите artifacts/offline-bundle/ на USB / SMB
powershell -ExecutionPolicy Bypass -File bundle\install_offline.ps1

# Или через setup-demo:
./deploy/demo/setup-demo.sh airgap
```

### Ограничения air-gap
- `install_offline.sh` / `install_offline.ps1` ставят закрытый контур образа. Профиль `customer_pilot_demo` они не включают. Честный SKIPPED коллизий и MEP относится к режимам A–C.
- Без Docker air-gap не работает (bare-metal wheelhouse OUT_OF_SCOPE)
- LLM/VLM оффлайн — недоступны (запрещено по умолчанию)
- Redis в single-container air-gap не нужен: комплект со страницы проверяется в процессе API, по одному. Перезапуск контейнера останавливает текущую проверку, её запускают заново

---

## Сброс демо между сессиями

```bash
# venv-режим (A/B)
./deploy/demo/reset-demo.sh

# Docker-режим (C)
./deploy/demo/reset-demo.sh docker
# или вручную:
docker compose -f docker-compose.demo.yml down -v

# Всё
./deploy/demo/reset-demo.sh all
```

Windows: `deploy\demo\reset-demo.bat [venv|docker|all]`

---

## Смок-тест API

```bash
./deploy/demo/validate-demo.sh
```

Windows: `deploy\demo\validate-demo.bat`

Проверяет: `/health`, `/v1/system/capabilities`, `/v1/reports`.

---

## Ключевые переменные демо

| Переменная | Значение демо | Примечание |
|---|---|---|
| `AEROBIM_SIGNOFF_PROFILE` | `customer_pilot_demo` | `moscow_agr_2026` — акцент Москвы |
| `AEROBIM_ENV` | `development` | Не менять на `production` для демо |
| `AEROBIM_ALLOW_ANONYMOUS_DEV` | `true` | Только `development`. Для защищённого демо убрать + `AEROBIM_API_BEARER_TOKEN` |
| `AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK` | `true` в Docker | Обязателен, если `AEROBIM_HOST=0.0.0.0` внутри контейнера при публикации только на `127.0.0.1` |
| `AEROBIM_REMARK_LOCALE` | `ru` | `en` — замечания на английском |
| `AEROBIM_CORS_ORIGINS` | `http://127.0.0.1:5173` | Только Vite. Порт 3000 не используем |
| `AEROBIM_HOST` | `127.0.0.1` | Анонимный API остаётся на петле |
| `AEROBIM_PDF_BACKEND` | `pdfium` | Не менять для демо |
| `AEROBIM_LLM_ADVISORY_ENABLED` | `false` | Запрещено на `customer_pilot*` |
| `AEROBIM_STORAGE_DIR` | `var/reports` | Для Docker — `/data/reports` (volume) |

Полная таблица переменных: `README.md` (`AEROBIM_*` section).

---

## Настройка .env.demo.local

```bash
cp .env.demo .env.demo.local
# Отредактируйте .env.demo.local:
# AEROBIM_SIGNOFF_PROFILE=customer_pilot_demo  # или moscow_agr_2026
# AEROBIM_HOST=127.0.0.1
# AEROBIM_CORS_ORIGINS=http://127.0.0.1:5173
```

`.env.demo.local` — в `.gitignore`, не коммитить.

---

## Честность показа

| Сценарий | Сказать заказчику |
|---|---|
| `summary.passed=false` на учебном комплекте | Так и задумано: программа нашла посаженные дефекты |
| SKIPPED в capabilities | Коллизии и MEP вне области показа. Результат не подменяется |
| FAILED блокирует `summary.passed` | Детерминированное ядро, LLM не пишет флаг |
| `customer_go = false` | Пилот не завершён |
| Логи BCF | `GET /v1/reports/{id}/export/bcf` / `?version=3` |

---

## Сценарии демо-дня (7 кадров)

- `customer_go` stays **false** until real-project proof; see `docs/pilot-claim-boundary-2026.md`.

| Кадр | Что запустить | Команда |
|---|---|---|
| 3 | Цифры (0,86 / 10/10 / 1/8) | `python -m aerobim.tools.run_demo_ifc_acceptance_gate` |
| 4 | Узел 30/40 мм → BCF | То же — `summary.passed=false` | 
| 4+ | IFC acceptance gate | `python -m aerobim.tools.run_demo_ifc_acceptance_gate` |
| 4+ | Vertical slice | `python -m aerobim.tools.run_demo_vertical_slice` |
| UI | 3D-модель + превью листа | Режим B или C+ |

---

## Ограничения demo-режимов

- `customer_pilot_demo` и `moscow_agr_2026` — `development`/`test` only
- Не запускайте `AEROBIM_SIGNOFF_PROFILE=customer_pilot` / `production` на первом клоне
- Анонимный API `AEROBIM_ALLOW_ANONYMOUS_DEV=true` работает только в `ENV=development`
- Анонимный API на не-loopback bind без `AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK=true` — отказ старта (AB-P0-05)
- Compose demo публикует порт только на `127.0.0.1:8080` — не менять на `0.0.0.0:8080` / `8080:8080`
- LLM-исходящий запрещён (`AEROBIM_CUSTOMER_PACK_LLM_EGRESS=deny`)
- `requirements-lock.txt` — Linux/CI lock, на Windows не ставить

---

## Связанные документы

| Документ | Описание |
|---|---|
| [`docs/offline-deployment-2026.md`](offline-deployment-2026.md) | Air-gap Docker (и1 CLOSED) |
| [`deploy/demo/README.md`](../deploy/demo/README.md) | Быстрый гайд / дерево выбора |
| [`backend/.env.example`](../backend/.env.example) | Полная таблица переменных |
| [`README.md`](../README.md) | Try it / Configuration / HTTP API |
| [`frontend/README.md`](../frontend/README.md) | Настройка фронтенда |
| [`docs/pilot-claim-boundary-2026.md`](pilot-claim-boundary-2026.md) | Граница заявлений |
| [`docs/architecture/ADR-001-verdict-ownership-2026.md`](architecture/ADR-001-verdict-ownership-2026.md) | Почему LLM не пишет summary.passed |
