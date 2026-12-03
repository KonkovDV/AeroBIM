# AGENTS.md

Правила для автоматических исполнителей и людей, которые работают в этом репозитории.

## Перед началом
1. `git fetch origin && git switch main && git pull --ff-only`
2. Возьмите задачу из issues с меткой `agent-bus` без метки `claimed`. Запишите claim JSON-комментарием: роль, `base_sha`, `lease_until` (+60 мин), `attempt`.
3. Перечитайте комментарии. Если кто-то успел раньше, выберите другую задачу.
4. Если свободных задач нет, возьмите следующий шаг из [`docs/plan/HANDOFF_PLAN_2026_12.md`](docs/plan/HANDOFF_PLAN_2026_12.md) и заведите под него issue по тому же протоколу.

## Работа
- Ветка от main: `fix/<ID>-<кратко>` или `feat/<ID>-<кратко>`. База PR — только main.
- Один PR — одна находка. Заголовок: `fix(<ID>): что меняется`.
- Heartbeat в issue каждые 20 минут, пока задача открыта.
- Чужие ветки и `.github/` не меняйте без задачи с меткой `owner-only`.

## Проверки перед PR
```bash
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev-lock.txt && pip install -e . --no-deps
ruff check src tests scripts && ruff format --check src tests scripts && mypy src && pytest
python ../scripts/check_node_versions.py
python ../scripts/lint_claims.py --full-docs
python ../scripts/check_docs_metadata_integrity.py
python -m aerobim.tools.check_markdown_links --root ..
python -m aerobim.tools.export_runtime_baseline --check-readme --skip-artifact-drift
python ../scripts/lint_ai_trace.py
cd ../frontend && npm ci && npm run lint && npm test && npm run build
```
Протокол очереди описан в `docs/GH_AGENT_BUS.md`; проверяйте комментарии командой `python -m aerobim.tools.agent_bus check-comment`. Заявления о возможностях сверяйте с `docs/pilot-claim-boundary-2026.md`.

## Инварианты архитектуры и проверки (2026)
- **Владение вердиктом (`ADR-001`):** `summary.passed` вычисляет только детерминированное ядро (`EvidenceAssembler` + `DeterminismGate`). Выходы LLM/VLM и OCR остаются в контуре `advisory` и не меняют вердикт (`OFF == ON`).
- **Единые точки входа и локальные схемы:** модели IFC открываются только через `open_ifc_model` / `open_ifc_file` / `open_ifc_session` (`ifc_file_open.py`) со сверкой числа экземпляров SPF и `RocksDB`; схемы IDS 1.0 XSD загружаются только через `load_offline_ids_schema` / `ensure_ifctester_offline_schema` (`allow="local"`, без сетевых запросов к `www.w3.org`).
- **Текстовый слой PDF:** пометки и сигналы целостности читает PDFium; pdfminer.six — только если PDFium не открыл файл. Родительский процесс лист не разбирает. Строка собирается перекрытием рамок символов со слабиной 1 пункт, а не сравнением нижних краёв: дефис остаётся в марке. Скрытый текст — кегль не выше 0,05 пункта (`FPDFText_GetFontSize`), не высота рамки глифа. Кириллический слой (не меньше 40 кириллических букв и больше чем вдвое против латиницы) не отдаётся во встроенную OCR. Подпись штампа над клеткой (`stamp_caption_above.py`) читается отдельно и не закрывает правило чертежа. Это не сверка отрисовки со слоем и не запись в `summary.passed`. Отдельный разборщик на Rust не добавляется, пока этот путь закрывает фикстуры. Определение: [`docs/extraction-integrity-2026.md`](docs/extraction-integrity-2026.md).
- **Воздержание и калибровка:** расхождение слоя PDF и OCR на штампе 2D (`stamp_dual_read.py`) даёт `ABSTAIN` и `requires_hitl=True`. Отчёт калибровки (`compute_reliability_report.py`) считает интервал Уилсона, ECE и оценку Брайера. Вне корпуса заказчика и при n меньше 100 поле `publishable` ложно.
- **Десятичная полоса ε и идентичность марок:** `within_epsilon` / `measured_delta` сравнивают измерения через `Decimal`, чтобы двоичный хвост не выталкивал значение за ε. Та же полоса обязательна в сверке объявленных расчётных таблиц. Омоглифы марки стали сворачиваются (`С345` = `C345`, латинская `I` не сворачивается). Короткий список и диапазон марок систем (`В2.7,8,9`, `В2.4–В2.6`) совпадают с одной маркой в `target_ref`. Это не коллизия систем и не чужой scorecard.
- **Единица наблюдения сверки расчёта:** цитируется только тройка `element_id × section_id × parameter_id`. Неполная или разная тройка — `observation_status=NOT_VERIFIED`. `MATCH` объявленных значений не есть корректность расчёта и не пишет `summary.passed`.
- **Кривая воздержания:** `abstention_sweep.py` поднимает порог на учебной фикстуре чертежей. Доля `hitl_required` не убывает. ECE и Бриер без меток исхода не считаются.
- **Ансамбль e-процессов:** `e_process_simulation.py` (LCG, seed `20261018`) сравнивает смесь Вовка–Ванга, степенной калибратор и усечённый aGRAPA с наивным правилом $p < \alpha$. Неравенство Вилля — про долю траекторий, не про одну.
- **Таблицы рукописи:** `manuscript_tables.py` копирует число из пина только при `attested_by=ci` и непустом `claim_level`. Генератор базовой линии ставит `claim_level=fixture_engineering`. Пин CI это поле содержит, поэтому ячейки Architecture копируются из него. Числа в таблицу вручную не переписываются.
- **Контракт обмена:** `exchange_contract.py` (`1.0.0`) не выпускает находку без `finding_id` и `evidence_refs`. Решение «отклонить / ложное / уточнить» требует заметку. Поле `writes_summary_passed` всегда ложно. Это не импорт в СОД.
- **Аудит RTA (декабрь 2026):** отсутствие не проходит. Отчёт без таблицы возможностей получает `BLOCKED` на любом профиле. На demo и AGR масштаб единиц, сверка расчёта, количества и IDS должны быть `OK`; IDS пропускается только с объявленной причиной. С неизвестным именем профиля процесс не стартует. Общий токен API только открывает, разбирает и эскалирует находку, решает ревьюер. На вопрос «это находка модели?» отвечает только `resolve_issue_origin` (`advisory_origin.py`). Единица с приставкой держит регистр ГОСТ 8.417: свёртка, которая может спутать милли и мега, не распознаётся, а `inf` и `nan` не проходят допуск. Хеш воспроизводимости связывает GUID элемента, адрес свойства и цепочку источников, отсутствие таблицы возможностей записано явно. Арендатор нормализуется только через `core/security/tenant_id.py`: NFC и обрезка пробелов, регистр держится. Находку из `NOT_VERIFIED` не закрыть, строгость входит в её отпечаток, а дифф ревизий показывает смену строгости. Отчёт OpenRebar v2 даёт исход не выше `REVIEW_REQUIRED`. Список отчётов и заголовок HTML и PDF показывают `summary.outcome`, а не только `summary.passed`. Карта: [`audit/reports/RTA_AUDIT_2026_12.md`](audit/reports/RTA_AUDIT_2026_12.md).
- **Что ещё снаружи:** модули фаз E/M/P в репозитории закрыты. План разметки E5 считает объём и держит `n_labeled=0`, `study_executed=false`. Снаружи остаются ручной таймер E1, живая разметка E5 и подпись методолога. Пин базовой линии уже взят из артефакта CI, с `claim_level=fixture_engineering`. Карта: [`docs/quality/ACADEMIC_ROADMAP_2026_09.md`](docs/quality/ACADEMIC_ROADMAP_2026_09.md) и [`docs/plan/REMEDIATION_PLAN_P0_P2_2026_09.md`](docs/plan/REMEDIATION_PLAN_P0_P2_2026_09.md). Checkpoint `GO` (`regulatory_measurement_mvp`). `customer_go` остаётся `false`, пока открыты RT-001b/c, RT-002c и RT-003c.

## Мердж
Мерджит merge queue после одобрения ревьюера и зелёных проверок. Свой PR не одобряйте. Красный main останавливает все задачи, кроме его починки.

## Чистота
- В коммитах нет трейлеров `Co-authored-by` для ботов и нет фраз вида «generated by».
- В коде нет `print` и `console.log` вне CLI, закомментированного кода, TODO без номера issue, временных файлов.
- В тексте нет личных имён: пишите роль («ревьюер», «владелец»).
- Комментарий объясняет причину, а не пересказывает код.
- Статус работы живёт в issue, а не в файлах репозитория.

## Секреты
Токены и ключи не печатайте и не коммитьте. Реальные персональные данные и документы заказчика в git не добавляйте.
