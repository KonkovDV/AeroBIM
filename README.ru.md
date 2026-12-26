<p align="center">
  <img src="AeroBIM.png" alt="AeroBIM" width="380">
</p>

# AeroBIM

[English version](README.md) · [Интерактивный обзор (GitHub Pages)](https://konkovdv.github.io/AeroBIM/?lang=ru) · [Презентация](https://konkovdv.github.io/AeroBIM/deck/) · [Живой отчёт](https://konkovdv.github.io/AeroBIM/demo/house-with-errors.html) · [Changelog](CHANGELOG.md)

[![CI](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/ci.yml?branch=main&event=push&label=CI)](https://github.com/KonkovDV/AeroBIM/actions/workflows/ci.yml?query=branch%3Amain)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/codeql.yml?branch=main&label=CodeQL)](https://github.com/KonkovDV/AeroBIM/actions/workflows/codeql.yml?query=branch%3Amain)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/KonkovDV/AeroBIM/badge)](https://scorecard.dev/viewer/?uri=github.com/KonkovDV/AeroBIM)
[![Pages](https://img.shields.io/badge/GitHub%20Pages-RU%20%2F%20EN-0f4c81)](https://konkovdv.github.io/AeroBIM/?lang=ru)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Node 22.22.2+](https://img.shields.io/badge/node-22.22.2%2B-339933.svg)](.nvmrc)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Cite: CITATION.cff](https://img.shields.io/badge/cite-CITATION.cff-orange.svg)](CITATION.cff)

**AeroBIM** ищет расхождения на стыках строительного проектного комплекта до того, как файлы уйдут на стройку. По отдельности документы нередко выглядят исправными — модель открывается, лист читается, ведомость сходится сама с собой. Ошибка всплывает при сверке: требование ждёт `REI60`, а стена в IFC несёт `REI30`; площадь на листе расходится с `IfcSpace`; марка стали или шифр меняются между версиями.

Программа выполняет детерминированные проверки по IFC, IDS 1.0, текстовому слою PDF, ведомостям Word/Excel/CSV и объявленным расчётным таблицам, связывает каждую находку с источником (`finding_id`, `source_id`, `evidence_refs`, GUID, этаж/ось или зона листа) и открывает отчёт понятной первой страницей перед техническим журналом. На выходе — HTML, JSON, OASIS SARIF 2.1.0, черновик PDF, детерминированная ведомость объёмов ITO (JSON/CSV) и структурный архив BCF 2.1 / 3.0 с подсветкой элементов по критичности.

## Место в контуре проектирования

| Уровень | За что отвечает |
|---|---|
| Среда общих данных (СОД) | Хранение, права доступа, версии и маршруты согласования |
| Проверка внутри authoring-инструмента | Внутренняя геометрия, атрибуты и коллизии одной модели |
| **AeroBIM** | Сверка между файлами: IFC, IDS 1.0, текстовый слой PDF, спецификации и объявленные расчётные таблицы |

Языковые модели и OCR не управляют итоговым вердиктом: при выключенной и включённой модели `summary.passed` и `summary.outcome` совпадают (`OFF == ON`, подробнее — [`ADR-001`](docs/architecture/ADR-001-verdict-ownership-2026.md)).

## Порядок исходов (fail-closed)

Пропущенная проверка не превращается в зелёную отметку. Свёртка в `package_outcome.py` идёт сверху вниз до первого сработавшего условия:

| `summary.outcome` | Условие | `summary.passed` |
|---|---|---|
| `failed` | Детерминированная ошибка уровня `error` или жёсткая коллизия при включённой политике | `false` |
| `blocked` | Нет таблицы возможностей или обязательная проверка не в статусе `OK` | `false` |
| `review_required` | Неразобранное чтение чертежа, неполный источник или отчёт OpenRebar v2 | `false` |
| `pass_with_warnings` | Обязательные проверки `OK`, ошибок нет, остались предупреждения | `true` |
| `pass` | Обязательные проверки `OK`, ошибок и предупреждений нет | `true` |

Отчёт без таблицы возможностей получает `blocked` на любом профиле.

## Быстрый старт

Для бэкенда и проверки из командной строки нужен только Python **3.12** (без Node и Docker). Node **22.22.2+** требуется только для браузерной оболочки ревью.

### Windows (PowerShell)

```powershell
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,raster]"
.\.venv\Scripts\python.exe -m aerobim.tools.run_demo_ifc_acceptance_gate
```

Тот же запуск доступен через консольную команду `.\.venv\Scripts\aerobim-demo.exe`. Кавычки вокруг `".[dev,raster]"` в PowerShell обязательны. Если `IfcOpenShell` не импортируется на Windows, установите Microsoft VC++ 2015-2022 x64 redistributable и запустите `.\check-launch.bat` из корня репозитория.

### Linux / macOS

```bash
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,raster]"
python -m aerobim.tools.run_demo_ifc_acceptance_gate
```

Для диагностики окружения запустите `./check-launch.sh` из корня репозитория. На встроенном учебном комплекте ожидаем ответ `"passed": false`: в него намеренно заложен дефект (`REQ-FIRE-001` требует `REI60`, а стена `1XYVUKGoDDbREfVxRKsHkl` в модели имеет `REI30`).

### Браузерная оболочка (по желанию)

Запускает FastAPI (`http://127.0.0.1:8080`) и Vite/React (`http://127.0.0.1:5173`) из корня репозитория (нужны готовый `backend/.venv` и Node 22.22.2+):

- Windows PowerShell: `.\start.bat` (префикс `.\` обязателен: голое `start` вызывает `Start-Process`)
- Linux / macOS: `./start.sh`
- Из активного окружения `backend/`: `python -m aerobim.tools.run_review_stand`

Восемь экранов, дымовые скрипты и лимит вьюера 256 МиБ описаны в [`frontend/README.md`](frontend/README.md).

<details>
<summary>uv, хеш-локи, Dev Container и офлайн Docker</summary>

- **Linux / CI lock:** [`backend/requirements-lock.txt`](backend/requirements-lock.txt) (рантайм без опционального AGPL PyMuPDF; на Windows не ставить из-за `uvloop`).
- **Windows lock:** [`backend/requirements-win-lock.txt`](backend/requirements-win-lock.txt) (онлайн для `x86_64`, затем `.\.venv\Scripts\python.exe -m pip install -e . --no-deps`).
- **Dev Container / Codespaces:** [`.devcontainer/`](.devcontainer/) (Python 3.12, Node 22.22.2+, `.[dev,raster]`).
- **Офлайн-сборка Docker:** [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md) (`docker load` + `--network none`).
- Дополнительные экстра `.[clash]`, `.[docling]`, `.[enterprise]` и `.[pdf-agpl]` для базового запуска не требуются.

</details>

## Инженерные решения

- **Единая точка входа IFC.** `IFC2x3`, `IFC4 ADD2` (ISO 16739-1:2018) и `IFC4x3` (ISO 16739-1:2024) открываются только через `ifc_file_open.py` со сверкой числа экземпляров SPF и RocksDB. Модели больше 256 МиБ (до 1,5 ГБ на жёстком профиле) читаются через RocksDB.
- **Локальные схемы IDS 1.0.** `ifctester` подставляет локальные XSD (`allow="local"`) и не делает сетевых запросов к `www.w3.org`.
- **Изолированное чтение PDF.** Текстовый слой и кропы читает PDFium в дочернем процессе с таймаутом и лимитом размера (`pdfminer.six` работает только запасным путём, если PDFium не открыл файл). Скрытый текст определяется по кеглю ≤ 0,05 pt (`FPDFText_GetFontSize`). Кириллические слои не уходят во встроенную OCR.
- **Двойное чтение штампа и калибровка.** Расхождение слоя PDF и OCR (`stamp_dual_read.py`) даёт `ABSTAIN` и `requires_hitl=True`. Статистика считает 95 % интервал Уилсона, ECE, оценку Брайера и Gwet's AC₁ (`publishable` остаётся `false` при `n < 100` или вне размеченного реального корпуса).
- **Десятичная полоса ε и идентичность марок.** Числа сравниваются в `Decimal` (`within_epsilon` / `measured_delta`) без двоичных хвостов float. Омоглифы стали сворачиваются (`С345` = `C345`, латинская `I` не сворачивается). Списки и диапазоны систем (`В2.7,8,9`, `В2.4–В2.6`) совпадают с одиночными марками в `target_ref`.
- **Объявленные расчётные таблицы.** `calculation_table_compare.py` цитирует только полную тройку `element_id × section_id × parameter_id`. При неполной или разной тройке выставляется `NOT_VERIFIED`; `MATCH` сверяет напечатанные значения и не заменяет решатель МКЭ.
- **Последовательный мониторинг.** `e_process_simulation.py` сравнивает смеси Вовка–Ванга, степенные калибраторы и усечённый aGRAPA с наивным правилом `p < α`.
- **Контракт обмена (`1.0.0`) и квитанция `in-toto`.** `exchange_contract.py` не выпускает находку без `finding_id` и `evidence_refs`. Для отказа, ложного срабатывания и уточнения нужна заметка; поле `writes_summary_passed` всегда `false`. Пакеты доказательств содержат `findings.sarif.json` и неподписанную квитанцию `in-toto Statement v1` (`attestation.intoto.json`).
- **Проверка своей папки и учебного дома из 6 файлов (без Redis и Docker):** `./run-demo.sh` (Linux/macOS), `.\run-demo.bat` (Windows) или `python -m aerobim.tools.check_folder "путь/к/папке" --pdf --sarif --bcf 3.0 --ito --json --open`. Повторные запуски работают без интернета; для обновления библиотек передайте `--update`. Готовые отчёты: [`house-with-errors.html`](docs/demo/house-with-errors.html) (7 найденных расхождений и 1 пункт для человека) и [`house-correct.html`](docs/demo/house-correct.html).
- **CI/CD, MCP, ITO и контроль сдвига.** `export_sarif` выгружает OASIS SARIF 2.1.0 с многодокументными RFC 3986 URI, `runs[0].artifacts` и подавлениями `external`. `mcp_server` отдаёт восемь инструментов строго на чтение по JSON-RPC 2.0 (stdio) с изоляцией арендаторов и ACL. `export_information_takeoff` (также `GET /v1/reports/{id}/export/ito`) считает матрицу объёмов в `Decimal` с пересчётом единиц IFC, исключением двойного учёта сборок и поддержкой `IfcSpace`. `conformal_abstention.py` выводит долю пустых множеств и сравнение с базовым гейтом новизны, а `release_agreement_gate.py` закрывает ворота κ/α/AC₁ и суммы матрицы. Подробнее — [`docs/architecture/sota-2026-interoperability-and-assurance.md`](docs/architecture/sota-2026-interoperability-and-assurance.md).
- **Обычный комплект проектировщика (декабрь 2026).** Читает `.docx`, `.xlsx`, `.csv`, PDF и до 64 дополнительных документов (`document_paths`) в одном прогоне; сверяет толщины, площади и количество по марке; сравнивает пределы огнестойкости и сопротивление теплопередаче по смыслу (`REI 90` удовлетворяет `REI 60`); собирает абзацы PDF; сверяет пункты техзадания и перечисляет непонятые вместо тихого пропуска; пишет суть замечаний простыми русскими словами (`report_front.py`); и запускает пакетную загрузку со страницы локально без Redis.

## Честная граница возможностей

| Область | Статус |
|---|---|
| Детерминированные проверки IFC / IDS 1.0 / кросс-док | Подтверждено на фикстурах в CI |
| Изоляция советующих ИИ/VLM (`OFF == ON`) | Подтверждено тестами инвариантности и prompt injection |
| Выгрузка BCF 2.1 / 3.0 (структурный ZIP/XML, T1) | Реализовано; импорт в конкретную СОД (T2) остаётся `NOT_VERIFIED` |
| Разбор нативных `RVT`, `NWD`, `DWG` и `.lir` | Вне охвата; жёсткий отказ `UNSUPPORTED_NATIVE_FORMAT` |
| Независимый расчёт МКЭ | Вне охвата; сверка только объявленных таблиц |
| Точность >90% и SLA ≤30 мин на реальных проектах | Не заявляются; замеры относятся только к фикстурам |
| Федеративные коллизии MEP | `NOT_VERIFIED` до проверки на реальной сводной модели |
| Промышленный OIDC BFF / SSO | `NOT_IMPLEMENTED` (проверка JWT есть; BFF — лабораторный) |
| Цепочка доверия УКЭП | `trust_chain=not_verified` (проверяются только структура и хеш) |

Подробно: [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md) и [`docs/capability-claim-matrix-2026.md`](docs/capability-claim-matrix-2026.md).

## HTTP API (кратко)

`GET /health` и `GET /ready` открыты без токена. Маршруты `/v1/*` требуют bearer-токен или JWT OIDC вне режима разработки.

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/health` · `/ready` | Проверка живучести и готовности |
| `GET` | `/v1/system/capabilities` | Матрица возможностей и ограничений |
| `POST` | `/v1/uploads` | Загрузка файлов с проверкой размера и формата |
| `POST` | `/v1/validate/ifc` | Валидация IFC по требованиям и IDS |
| `POST` | `/v1/analyze/project-package` | Синхронный разбор комплекта |
| `POST` | `/v1/analyze/project-package/submit` | Постановка задачи в Redis для `aerobim.worker` |
| `GET` | `/v1/analyze/project-package/jobs/{job_id}` | Статус фоновой задачи |
| `GET` | `/v1/reports` · `/v1/reports/{id}` | Список и чтение сохранённых отчётов |
| `GET` | `/v1/reports/{id}/coverage` | Карта покрытия проверок по источникам |
| `GET` | `/v1/reports/{id}/revision-diff` | Разница между двумя ревизиями отчёта |
| `GET` | `/v1/reports/{id}/export/{json,html,pdf,sarif,bcf,bundle}` | Экспорт (`?version=3` для BCF 3.0, `?include_sarif=true` для архива) |
| `POST` | `/v1/reports/{id}/review-events` | Решение эксперта (общий сервисный токен решение не ставит) |
| `GET` | `/v1/auth/bff` | Обнаружение входа (по умолчанию `501 NOT_IMPLEMENTED`) |

Только в режиме разработки доступен `POST /v1/demo/seed-fixture` для наполнения оболочки учебным комплектом (не публикуется в OpenAPI).

## Архитектура

Бэкенд связывает **51 Protocol ports**, **83 adapter modules** и **67 DI tokens** внутри `bootstrap_container()` (сверяется с [`docs/evidence/runtime-baseline-latest.json`](docs/evidence/runtime-baseline-latest.json)). Зависимости направлены внутрь по пяти слоям:

```text
core/            DI-контейнер, токены и конфигурация
domain/          Неизменяемые модели, порты Protocol и детерминированные правила
application/     Сценарии анализа, сборка доказательств и сверка противоречий
infrastructure/  IfcOpenShell, IfcTester, PDFium, RapidOCR, BCF, диск/S3, Postgres, Redis
presentation/    FastAPI-маршруты и автономный HTML/PDF-экспорт
```

## Конфигурация

Перечень переменных окружения совпадает с таблицей `## Configuration` в [`README.md`](README.md) и проверяется в CI против `settings.py`.

<!-- AEROBIM_DOCUMENTED_ENV:BEGIN -->
<!-- machine-checked parity list (export_runtime_baseline --check-readme)
AEROBIM_ALLOW_ANONYMOUS_DEV
AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK
AEROBIM_API_BEARER_TOKEN
AEROBIM_API_TENANT_ID
AEROBIM_APP_NAME
AEROBIM_APPLY_PILOT_UPLOAD_CAPS
AEROBIM_BCF_API_BASE_URL
AEROBIM_BCF_API_PROJECT_ID
AEROBIM_BCF_API_TOKEN
AEROBIM_BCF_API_VERSION
AEROBIM_BSI_API_TOKEN
AEROBIM_BSI_VALIDATION_URL
AEROBIM_CLASH_AFFECTS_PASS
AEROBIM_CLASH_MIN_AABB_VOLUME_M3
AEROBIM_CLASH_SKIP_TINY
AEROBIM_CORS_ALLOW_CREDENTIALS
AEROBIM_CORS_ORIGINS
AEROBIM_CROSS_DOC_SEVERITY
AEROBIM_CUSTOMER_PACK_LLM_EGRESS
AEROBIM_CUSTOMER_PACK_LLM_EGRESS_CONSENT_REF
AEROBIM_DB_URL
AEROBIM_DEBUG
AEROBIM_ENV
AEROBIM_GATES_ATTESTED
AEROBIM_HOST
AEROBIM_HTTP_RATE_LIMIT_PER_MINUTE
AEROBIM_HYBRID_PROVIDER_CONFIG
AEROBIM_IFC_PARSE_CACHE_DIR
AEROBIM_KIMI_API_BASE_URL
AEROBIM_KIMI_API_KEY
AEROBIM_KIMI_CACHE_DIR
AEROBIM_KIMI_CACHE_NAMESPACE
AEROBIM_KIMI_CACHE_PROJECT
AEROBIM_KIMI_MODEL
AEROBIM_KIMI_REASONING_EFFORT
AEROBIM_LLM_429_RETRIES
AEROBIM_LLM_ADVISORY_ENABLED
AEROBIM_LLM_ADVISORY_MAX_ISSUES
AEROBIM_LLM_ALLOWED_HOSTS
AEROBIM_LLM_API_KEY
AEROBIM_LLM_AUTH_SCHEME
AEROBIM_LLM_BASE_URL
AEROBIM_LLM_BUDGET_LEDGER
AEROBIM_LLM_BUDGET_TZ
AEROBIM_LLM_DATA_LOGGING_ENABLED
AEROBIM_LLM_FOLDER_ID
AEROBIM_LLM_LOCAL_ENABLED
AEROBIM_LLM_MAX_COMPLETION_TOKENS
AEROBIM_LLM_MAX_CONCURRENT
AEROBIM_LLM_MAX_TOKENS_PER_CALL
AEROBIM_LLM_MAX_TOKENS_PER_DAY
AEROBIM_LLM_MAX_TOKENS_PER_RUN
AEROBIM_LLM_MODEL
AEROBIM_LLM_MODEL_REVISION
AEROBIM_LLM_MODEL_SHA256
AEROBIM_LLM_PROVIDER
AEROBIM_LLM_RESPONSE_FORMAT_MODE
AEROBIM_LLM_SEND_SEED
AEROBIM_LLM_TIMEOUT_SECONDS
AEROBIM_MAX_IFC_BYTES
AEROBIM_MAX_MODEL_BYTES
AEROBIM_MAX_OFFICE_BYTES
AEROBIM_MEP_AABB_FILTER
AEROBIM_MEP_FEDERATED_SCOPE_PATH
AEROBIM_MEP_SCOPE_MEMO_REF
AEROBIM_NORM_RULE_PACK
AEROBIM_OIDC_AUDIENCE
AEROBIM_OIDC_BFF_AUTHORIZE_URL
AEROBIM_OIDC_BFF_CLIENT_ID
AEROBIM_OIDC_BFF_CLIENT_SECRET
AEROBIM_OIDC_BFF_COOKIE_SECRET
AEROBIM_OIDC_BFF_REDIRECT_URI_ALLOWLIST
AEROBIM_OIDC_BFF_TOKEN_URL
AEROBIM_OIDC_ISSUER
AEROBIM_OIDC_JWKS_EXTRA_HOSTS
AEROBIM_OIDC_JWKS_URL
AEROBIM_OIDC_ROLES_CLAIM
AEROBIM_OIDC_TENANT_CLAIM
AEROBIM_PDF_BACKEND
AEROBIM_PORT
AEROBIM_PRIORITY_PROFILE
AEROBIM_REDIS_URL
AEROBIM_REMARK_LOCALE
AEROBIM_REPORT_TTL_DAYS
AEROBIM_REQUIRE_CLASH
AEROBIM_REQUIRE_MEP_SYSTEM_CLASH
AEROBIM_S3_ACCESS_KEY_ID
AEROBIM_S3_BUCKET
AEROBIM_S3_ENDPOINT_URL
AEROBIM_S3_PREFIX
AEROBIM_S3_REGION
AEROBIM_S3_SECRET_ACCESS_KEY
AEROBIM_SIGNOFF_PROFILE
AEROBIM_STORAGE_DIR
AEROBIM_TRUSTED_PROXY_IPS
AEROBIM_VLM_ENABLED
-->
<!-- AEROBIM_DOCUMENTED_ENV:END -->

## Структура репозитория

```text
backend/      FastAPI-сервис, детерминированное ядро, CLI-утилиты и тесты pytest
frontend/     Браузерная оболочка ревью (React 19, Vite 8, Three.js, web-ifc, Vitest 5)
site/         Двуязычный сайт GitHub Pages (RU/EN, без внешних CDN)
samples/      Учебные фикстуры IFC, IDS, чертежей, правил и бенчмарков
docs/         ADR, границы заявлений, воспроизводимость и нормативные заметки
audit/        Отчёт аудита RTA (дек 2026), лицензионные манифесты и JSON-артефакты
scripts/      Проверки гигиены, версий Node, pre-push и вспомогательные скрипты
```

Актуальные счётчики прогона CI:

<!-- AEROBIM_RUNTIME_BASELINE:BEGIN -->
<!-- regenerated by: python -m aerobim.tools.export_runtime_baseline -->
tests_passed: backend=4169, frontend=444; commit 3a49d08fb22b; see docs/evidence/runtime-baseline-latest.json · src ~112660 LOC; tests ~74637 LOC; extraction macro_f1=0.8600000000000001 (fixture corpus; not product accuracy)
<!-- AEROBIM_RUNTIME_BASELINE:END -->

## Документация

| Тема | Ссылка |
|---|---|
| Общий индекс | [`docs/README.md`](docs/README.md) |
| Техническое описание | [`docs/docs.md`](docs/docs.md) |
| Владение вердиктом | [`docs/architecture/ADR-001-verdict-ownership-2026.md`](docs/architecture/ADR-001-verdict-ownership-2026.md) |
| Граница заявлений | [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md) |
| Матрица возможностей | [`docs/capability-claim-matrix-2026.md`](docs/capability-claim-matrix-2026.md) |
| Совместимость IFC | [`docs/ifc-compatibility-matrix.md`](docs/ifc-compatibility-matrix.md) |
| Текстовый слой PDF | [`docs/extraction-integrity-2026.md`](docs/extraction-integrity-2026.md) |
| Сверка расчётов | [`docs/calculation-evidence-boundary-2026.md`](docs/calculation-evidence-boundary-2026.md) |
| Аудит RTA | [`audit/reports/RTA_AUDIT_2026_12.md`](audit/reports/RTA_AUDIT_2026_12.md) |
| Офлайн-контур | [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md) |
| Воспроизводимость | [`docs/REPRODUCIBILITY-2026.md`](docs/REPRODUCIBILITY-2026.md) |
| Оболочка ревью | [`frontend/README.md`](frontend/README.md) |
| Лицензионная политика | [`docs/license-policy-2026.md`](docs/license-policy-2026.md) |

## Участие и безопасность

Перед открытием pull request загляните в [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md) и [`AGENTS.md`](AGENTS.md). Сообщения об уязвимостях отправляются приватно по инструкции в [`.github/SECURITY.md`](.github/SECURITY.md). Вопросы: [`.github/SUPPORT.md`](.github/SUPPORT.md). Правила поведения: [`.github/CODE_OF_CONDUCT.md`](.github/CODE_OF_CONDUCT.md). Цитирование: [`CITATION.cff`](CITATION.cff) / [`docs/CITATION.bib`](docs/CITATION.bib).

## Лицензия

Код репозитория распространяется по лицензии MIT ([`LICENSE`](LICENSE)). Сторонние компоненты сохраняют собственные лицензии: `pypdfium2`, `pdfminer.six`, Pillow и reportlab — пермиссивные; `IfcOpenShell` и `IfcTester` — `LGPL-3.0-or-later`; `web-ifc` — `MPL-2.0`; опциональный `PyMuPDF` (`pdf-agpl`) имеет двойную лицензию `AGPL-3.0` / commercial и исключён из runtime-лока и Docker-образа. Реестр: [`audit/dependency_license_inventory.json`](audit/dependency_license_inventory.json) и [`docs/license-policy-2026.md`](docs/license-policy-2026.md).
