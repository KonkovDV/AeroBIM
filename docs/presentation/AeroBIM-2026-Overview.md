---
title: "AeroBIM — презентация и заметки докладчика (декабрь 2026)"
status: active
version: "2.0.0"
last_updated: "2026-12-26"
---

# AeroBIM — обзорная презентация (декабрь 2026)

Интерактивная версия (10 слайдов, RU/EN, тёмная/светлая тема, печать в PDF 16:9 прямо из браузера):
**https://konkovdv.github.io/AeroBIM/deck/**

Исходный файл без внешних CDN: [`site/deck/index.html`](../../site/deck/index.html).
Живые примеры отчётов, сгенерированные движком `check_folder`:
- [`docs/demo/house-with-errors.html`](../demo/house-with-errors.html) (и онлайн: https://konkovdv.github.io/AeroBIM/demo/house-with-errors.html)
- [`docs/demo/house-correct.html`](../demo/house-correct.html) (и онлайн: https://konkovdv.github.io/AeroBIM/demo/house-correct.html)

## Структура слайдов

1. **Обложка** — назначение AeroBIM, состав архитектуры (`51 Protocol ports · 83 adapter modules · 67 DI tokens`), инвариант `OFF == ON`.
2. **Проблема стыков** — почему файлы, валидные по отдельности, расходятся между Word, Excel, PDF и IFC.
3. **Живой кейс: учебный дом (6 файлов)** — 7 найденных расхождений (`СТ-1`, помещение `102`, `ДГ-1`, `СТ-2`, `НС-1`, `ДГ-2`) и 1 непонятый пункт про ширину дверей на путях эвакуации, честно оставленный эксперту.
4. **Архитектура и ADR-001** — порядок исходов `failed → blocked → review_required → pass_with_warnings → pass`, единые точки истины и простая первая страница отчёта.
5. **Обычный комплект проектировщика** — чтение `.docx`/`.xlsx`/`.csv`, до 64 дополнительных документов (`document_paths`), сверка по марке, смысловые марки (`REI 90 ≥ REI 60`), абзацы PDFium, текстовые пункты ТЗ и локальная работа без Redis.
6. **Интероперабельность 2026** — OASIS SARIF 2.1.0, BCF 2.1/3.0 `<Coloring>`, Decimal ITO и read-only MCP stdio сервер.
7. **Доказательность и цепочка поставок** — конформное воздержание с `empty_set_rate`, ворота согласия `κ/α/AC₁`, квитанция `in-toto Statement v1`, CodeQL и OpenSSF Scorecard.
8. **Честные границы** — подтверждено на фикстурах CI против `NOT_VERIFIED` и вне охвата (`RVT`/`NWD`/`DWG`/МКЭ).
9. **Запуск** — `run-demo`, `check_folder --pdf --sarif --open`, `mcp_server`, `export_information_takeoff`, Production Compose и Air-gapped Docker.
10. **Лицензии и ссылки** — ядро MIT, SPDX сторонних библиотек, исключение AGPL PyMuPDF из production-образа.

Все числа тестов и фикстурные метрики приводятся только по ссылке на [`docs/evidence/runtime-baseline-latest.json`](../evidence/runtime-baseline-latest.json).
