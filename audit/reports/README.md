---
title: "Public audit reports"
status: active
version: "3.0.0"
last_updated: "2026-12-26"
---

# Публичные отчёты аудита

В этом каталоге хранятся только технические и лицензионные отчёты, актуальные для самостоятельного репозитория. Временные рабочие дампы в git не публикуются.

| Файл | Назначение |
|---|---|
| [`RTA_AUDIT_2026_12.md`](RTA_AUDIT_2026_12.md) | Декабрьский аудит fail-closed инвариантов, безопасности, прав токенов и воспроизводимости |
| [`CLAIMS_EVIDENCE_MATRIX.md`](CLAIMS_EVIDENCE_MATRIX.md) | Сопоставление инженерных утверждений с доказательствами в коде и тестах |
| [`CDE_BCF_INTEGRATION_GAP_2026_07_31.md`](CDE_BCF_INTEGRATION_GAP_2026_07_31.md) | Разница между структурной выгрузкой BCF (T1) и подтверждённым импортом в СОД (T2) |
| [`DEPENDENCY_LICENSE_AUDIT_2026_07_31.md`](DEPENDENCY_LICENSE_AUDIT_2026_07_31.md) | Аудит лицензий зависимостей (ядро без AGPL) |
| [`HYBRID_AI_FINAL_REPORT_2026_07_28.md`](HYBRID_AI_FINAL_REPORT_2026_07_28.md) | Контур советующего ИИ и изоляция от вердикта (`OFF == ON`) |

Актуальный снимок прогона CI лежит в [`../../docs/evidence/runtime-baseline-latest.json`](../../docs/evidence/runtime-baseline-latest.json).
