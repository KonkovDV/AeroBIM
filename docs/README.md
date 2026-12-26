---
title: "AeroBIM Documentation Index"
status: active
version: "4.0.0"
last_updated: "2026-12-26"
tags: [aerobim, documentation, openbim, architecture]
---

# Документация AeroBIM

Здесь собрана техническая документация проекта: архитектурные решения, границы заявлений, протоколы измерений, правила развёртывания и результаты инженерных проверок.

Если вы открываете репозиторий впервые, начните с [`../README.md`](../README.md) (EN) или [`../README.ru.md`](../README.ru.md) (RU). Запустить учебную проверку без браузера можно командой `python -m aerobim.tools.run_demo_ifc_acceptance_gate` из `backend/`. Для работы в браузере откройте [`../frontend/README.md`](../frontend/README.md).

## Основные документы

| Документ | О чём |
|---|---|
| [`docs.md`](docs.md) | Техническое описание: задача, архитектура, сквозной сценарий и ограничения |
| [`pilot-claim-boundary-2026.md`](pilot-claim-boundary-2026.md) | Что подтверждено в репозитории и чего мы не заявляем без внешней разметки |
| [`capability-claim-matrix-2026.md`](capability-claim-matrix-2026.md) | Матрица возможностей и статусов по направлениям проверок |
| [`architecture/ADR-001-verdict-ownership-2026.md`](architecture/ADR-001-verdict-ownership-2026.md) | Почему `summary.passed` вычисляет только детерминированное ядро (`OFF == ON`) |
| [`architecture/ADR-005-customer-data-handling-2026.md`](architecture/ADR-005-customer-data-handling-2026.md) | Правила работы с закрытыми данными и запрет публикации в git |
| [`architecture/NATIVE_AUTODESK_INGEST_BOUNDARY_2026.md`](architecture/NATIVE_AUTODESK_INGEST_BOUNDARY_2026.md) | Почему нативные RVT, NWD и DWG отклоняются без тихого пропуска |
| [`architecture/sota-2026-interoperability-and-assurance.md`](architecture/sota-2026-interoperability-and-assurance.md) | SARIF 2.1.0, read-only MCP, ITO, конформное воздержание, ворота согласия и `in-toto` |
| [`presentation/AeroBIM-2026-Overview.md`](presentation/AeroBIM-2026-Overview.md) | Заметки докладчика и ссылка на интерактивную RU/EN презентацию (`site/deck/`) |
| [`demo/house-with-errors.html`](demo/house-with-errors.html) | Живой отчёт по учебному дому с 7 расхождениями и 1 пунктом для человека |
| [`extraction-integrity-2026.md`](extraction-integrity-2026.md) | Разбор текстового слоя PDF через PDFium, дочерний процесс и правила скрытого текста |
| [`calculation-evidence-boundary-2026.md`](calculation-evidence-boundary-2026.md) | Сверка объявленных расчётных таблиц (`element_id × section_id × parameter_id`) |
| [`ifc-compatibility-matrix.md`](ifc-compatibility-matrix.md) | Поддержка IFC 2x3, IFC4 ADD2 и IFC4x3 ADD2 |
| [`license-policy-2026.md`](license-policy-2026.md) | Лицензии ядра и сторонних зависимостей (опциональный `pdf-agpl` вне runtime lock) |
| [`REPRODUCIBILITY-2026.md`](REPRODUCIBILITY-2026.md) | Как воспроизвести прогон, хеш-пины и артефакты CI |
| [`demo-deployment-2026.md`](demo-deployment-2026.md) | Локальный запуск CLI, UI-оболочки, Docker и офлайн-сборки |
| [`offline-deployment-2026.md`](offline-deployment-2026.md) | Закрытый контур через Docker tar-бандл |
| [`KNOWN_BUGS.md`](KNOWN_BUGS.md) | Известные ограничения и открытые технические пункты |
| [`../audit/reports/RTA_AUDIT_2026_12.md`](../audit/reports/RTA_AUDIT_2026_12.md) | Карта декабрьского аудита безопасности и fail-closed инвариантов |
| [`evidence/README.md`](evidence/README.md) | Каталог сохранённых инженерных артефактов и CI baseline |
| [`../audit/reports/README.md`](../audit/reports/README.md) | Индекс публичных отчётов аудита |

## Разделы

- `architecture/` — ADR и проектные решения по контурам, данным, BCF и CAD-границам
- `ai/` — политика советующего LLM/VLM контура и приватности
- `dataset/` — описание открытых прокси-корпусов и проверенных примеров
- `evidence/` — зафиксированные JSON/MD артефакты, включая `runtime-baseline-latest.json`
- `pilot/` — протоколы измерения качества, разметки, RASE и BCF T2
- `profiles/` — описание открытых профилей правил (например `SPB_CGE_PROFILE.md`)
- `quality/` — научный обзор, стандарты ГОСТ Р 72514/72515, ПНСТ 841, RASE SP 63
- `security/` — модель угроз и сборка без внешних моделей
