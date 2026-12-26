---
title: "Интероперабельность и верификация: SARIF, MCP, ITO, конформное воздержание и in-toto"
status: active
version: "1.0.0"
last_updated: "2026-12-26"
claim_boundary: "Описание инженерных механизмов репозитория. Проверка на реальных проектах заказчика и импорт BCF в конкретную СОД (T2) не заявляются."
---

# Интероперабельность и верификация (выпуск декабря 2026)

Этот документ описывает семь механизмов, добавленных в репозиторий для встраивания проверок openBIM в CI/CD, клиентские ИИ-инструменты, ведомости объёмов и воспроизводимые пакеты доказательств. Ни один из них не нарушает [`ADR-001`](ADR-001-verdict-ownership-2026.md): вычисление `summary.passed` и `summary.outcome` остаётся за детерминированным ядром.

## 1. Выгрузка OASIS SARIF 2.1.0

- Модуль: [`backend/src/aerobim/domain/sarif_export.py`](../../backend/src/aerobim/domain/sarif_export.py)
- CLI: `python -m aerobim.tools.export_sarif --report-id <id>`
- HTTP: `GET /v1/reports/{report_id}/export/sarif` (опционально `?locale=ru|en&include_advisory=true|false`) и параметр `?include_sarif=true` у `GET /v1/reports/{report_id}/export/bundle`.

Каждая находка получает устойчивые `partialFingerprints` (`aerobimFindingId/v1` и `primaryLocationLineHash`), санитизированный относительный URI артефакта без локальных путей хоста и логические координаты (`ifcElement`, `ifcClass`, `ifcBuildingStorey`, `ifcGridAxis`, `targetRef`). Находки из советующего контура (`origin="advisory"` по `resolve_issue_origin`) всегда выгружаются с `level="note"` и `kind="informational"`. Отклонённые экспертом замечания помечаются блоком `suppressions`, сохраняя след аудита.

## 2. Подсветка элементов по критичности в BCF 2.1 и 3.0

- Модули: `bcf_report_exporter.py`, `bcf3_exporter.py`

К уже существовавшему `Selection` в `viewpoint.bcfv` добавлен элемент `Coloring` по схеме buildingSMART (`DC2626` для `error`/`critical`, `D97706` для `warning`/`major`, `2563EB` для `info`/`minor`). В BCF 2.1 элементы `Component` лежат внутри `<Color>`, в BCF 3.0 — обёрнуты в `<Components>`, что проверяется по локальным копиям официальных XSD (`test_bcf_xsd_alignment.py`). Это остаётся структурным экспортом уровня T1; импорт в конкретную СОД (T2) по-прежнему `NOT_VERIFIED`.

## 3. Детерминированная ведомость объёмов (ITO)

- Модуль: [`backend/src/aerobim/domain/information_takeoff.py`](../../backend/src/aerobim/domain/information_takeoff.py)
- CLI: `python -m aerobim.tools.export_information_takeoff --ifc <model.ifc> --format json|csv`

Считывание IFC идёт строго через `open_ifc_session`. Элементы группируются по настраиваемому набору полей (`storey_name`, `ifc_class`, `object_type`, `material`, `fire_rating`, `load_bearing`, `is_external`). Суммы площадей, объёмов и длин считаются в `Decimal`, отсутствующие значения считаются отдельно и не подменяются нулями. Вместе с суммами выводится заполненность свойств (`completeness_ratio`) и канонический SHA-256 таблицы. При экспорте в CSV строковые ячейки с опасными префиксами (`=`, `+`, `-`, `@`, `\t`, `\r`) экранируются апострофом.

## 4. MCP-сервер только для чтения

- Модуль: [`backend/src/aerobim/domain/mcp_protocol.py`](../../backend/src/aerobim/domain/mcp_protocol.py)
- CLI (stdio): `python -m aerobim.tools.mcp_server [--storage-dir ...] [--tenant-id ...] [--allow-ifc-dir ...]`

Реализует JSON-RPC 2.0 (поддержка как `Content-Length`, так и построчного NDJSON) без новых сторонних зависимостей. Сервер отдаёт восемь инструментов с пометкой `readOnlyHint: true`: `list_reports`, `get_report_summary`, `query_findings`, `get_coverage_map`, `explain_package_outcome`, `compare_revisions`, `export_sarif`, `run_information_takeoff`, а также ресурсы `aerobim://reports/{id}` и `aerobim://reports/{id}/sarif`. Доступ проверяется через `normalize_tenant_id` (регистр сохраняется) и `principal_may_access_tenant_id`. Инструментов изменения данных или записи `summary.passed` нет.

## 5. Конформное воздержание и аудит сдвига распределения

- Модуль: [`backend/src/aerobim/domain/conformal_abstention.py`](../../backend/src/aerobim/domain/conformal_abstention.py)

Реализует конечномерный квантиль split-conformal (`ceil((n + 1) * (1 - alpha))`) и переводит конформное p-значение в e-значение через смесь Вовка–Ванга (`calibrate_p_to_e_mixture`). Помимо доли воздержаний вычисляется доля пустых предсказательных множеств (`empty_set_rate`) как явный индикатор сдвига распределения и выполняется сравнение с базовым гейтом новизны при совпадающей доле воздержаний. Флаг `publishable` остаётся `false`, пока нет размеченного корпуса заказчика с `n_cal >= 100` и `n_eval >= 100`.

## 6. Ворота согласия разметчиков (закрытие пункта 1.3 аудита RTA)

- Модуль: [`backend/src/aerobim/domain/release_agreement_gate.py`](../../backend/src/aerobim/domain/release_agreement_gate.py)
- CLI: `python -m aerobim.tools.check_release_agreement_gate --csv <file.csv>` или `--agreement-json <file.json>`

Отказывает (exit code `1`), если артефакт согласия отсутствует, не имеет валидного `source_csv_sha256` и матрицы ошибок, либо не проходит пороги по Cohen's κ (≥ 0.60), Krippendorff's α (≥ 0.67), Gwet's AC₁ (≥ 0.60), числу оценщиков (≥ 2) и числу парных примеров (≥ 50). `export_release_attestation.py` принимает необязательный `--agreement-report`; без него поле `agreement_gate.status` честно фиксируется как `NOT_RUN`.

## 7. Квитанция `in-toto Statement v1` в пакете доказательств

- Модуль: [`backend/src/aerobim/domain/in_toto_attestation.py`](../../backend/src/aerobim/domain/in_toto_attestation.py)

`export_evidence_bundle` дополнительно записывает `findings.sarif.json` и `attestation.intoto.json` (`_type: https://in-toto.io/Statement/v1`). `verify_evidence_bundle` пересчитывает SHA-256 каждого субъекта, отклоняет обход каталогов и сверяет `reproducibility_hash` и `derived_outcome` с манифестом и SARIF-файлом. Квитанция не содержит криптографической подписи (`signature_status: "unsigned_digest_receipt"`): это защита от тихой подмены внутри бандла, а не замена внешнего удостоверяющего центра.
