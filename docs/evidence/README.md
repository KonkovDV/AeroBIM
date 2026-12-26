---
title: "Evidence Fixtures Index"
status: active
version: "3.0.0"
last_updated: "2026-12-26"
---

# Evidence fixtures

Tracked engineering snapshots and CI-attested baseline artifacts for reproducibility. Working dumps stay outside git in `artifacts/` or `.local/`.

| File | Role |
|---|---|
| [`runtime-baseline-latest.json`](runtime-baseline-latest.json) | CI-attested runtime LOC, test counts, and fixture extraction `macro_f1` (`schema 1.4.0`, `attested_by=ci`) |
| [`aecv-bench-eval-latest.json`](aecv-bench-eval-latest.json) | Open AECV bench evaluation (`open_bench_only`, not production accuracy) |
| [`aec-bench-smoke-latest.json`](aec-bench-smoke-latest.json) | Open AEC-Bench inventory smoke |
| [`norm-pack-moexp-coverage-2026-08.md`](norm-pack-moexp-coverage-2026-08.md) · [`.json`](norm-pack-moexp-coverage-2026-08.json) | Official MOEXP IDS coverage snapshot |
| [`norm-pack-moscow-agr-coverage-2026-08.md`](norm-pack-moscow-agr-coverage-2026-08.md) · [`.json`](norm-pack-moscow-agr-coverage-2026-08.json) | Official Moscow AGR IDS coverage snapshot |
| [`norm-pack-spbexp-coverage-2026-08.md`](norm-pack-spbexp-coverage-2026-08.md) · [`.json`](norm-pack-spbexp-coverage-2026-08.json) | Official SPb GAU CGE IDS 1.0 coverage snapshot |
| [`vlm-comparison-2026-08.md`](vlm-comparison-2026-08.md) · [`.json`](vlm-comparison-2026-08.json) | Fixture VLM status snapshot (`comparison_not_run`) |
| [`DATA_STATEMENT_2026_08.md`](DATA_STATEMENT_2026_08.md) | Data availability statement (fixtures vs. missing labeled real-project corpus) |
| [`ifc-open-rss-probe-latest.json`](ifc-open-rss-probe-latest.json) | Fixture-only IFC-open RSS delta |
| [`ifc-release-matrix-2026-08.md`](ifc-release-matrix-2026-08.md) · [`.json`](ifc-release-matrix-2026-08.json) | IFC2X3 / IFC4 / IFC4X3 kernel release matrix |
| [`aec-bench-false-pass-2026-08.md`](aec-bench-false-pass-2026-08.md) · [`.json`](aec-bench-false-pass-2026-08.json) | Open-bench false-pass baseline analysis |
| [`solihin-rule-classes-2026-08.md`](solihin-rule-classes-2026-08.md) · [`.json`](solihin-rule-classes-2026-08.json) | Solihin & Eastman 1–4 classification of in-repo rules |
| [`ids-audit-2026-08.md`](ids-audit-2026-08.md) · [`.json`](ids-audit-2026-08.json) | `XmlIdsDocumentAuditor` run across 50 public jurisdiction IDS files |
| [`stale-norm-scan-2026-08.md`](stale-norm-scan-2026-08.md) · [`.json`](stale-norm-scan-2026-08.json) | Superseded-norm citation scan (`AEROBIM-NORM-SUPERSEDED`) |
| [`agr-exchange-2026-08.md`](agr-exchange-2026-08.md) · [`.json`](agr-exchange-2026-08.json) | Class-1 AGR exchange fixture check |
| [`open-ifc-stress-2026-08.md`](open-ifc-stress-2026-08.md) · [`.json`](open-ifc-stress-2026-08.json) | Open IFC stress-open statistics |
| [`gni-anonymization-pin-2026-08.md`](gni-anonymization-pin-2026-08.md) · [`.json`](gni-anonymization-pin-2026-08.json) | Anonymization script pin (execution skipped) |
| [`federated-clash-planted-2026-08.md`](federated-clash-planted-2026-08.md) · [`.json`](federated-clash-planted-2026-08.json) | Planted federated IfcClash fixture (`mep_system_clash=NOT_VERIFIED`) |
| [`federated-clash-duplex-2026-08.md`](federated-clash-duplex-2026-08.md) · [`.json`](federated-clash-duplex-2026-08.json) | Open-bench duplex ARC vs. MEP IfcClash snapshot |
| [`rt001-dual-rater-simulation-2026-09.md`](rt001-dual-rater-simulation-2026-09.md) · [`.json`](rt001-dual-rater-simulation-2026-09.json) | Dual-rater simulation harness output (simulated, not human raters) |
| [`ifc-bench-v2-smoke-latest.json`](ifc-bench-v2-smoke-latest.json) · [`ifc-bench-v2-smoke-2026-08-04.md`](ifc-bench-v2-smoke-2026-08-04.md) | Open IFC-Bench v2 subset smoke |
| [`pnst909-22-scenario-pairing.json`](pnst909-22-scenario-pairing.json) · [`PNST909_22_SCENARIO_COVERAGE_AXIS_2026_08.md`](PNST909_22_SCENARIO_COVERAGE_AXIS_2026_08.md) | 22-scenario IDS/IFC pairing |
| [`ishigaki-ids-bench-smoke-latest.json`](ishigaki-ids-bench-smoke-latest.json) | Ishigaki gold-IDS XML document audit |
| [`moexp-on-gni-sample-2026-08.md`](moexp-on-gni-sample-2026-08.md) · [`.json`](moexp-on-gni-sample-2026-08.json) | MOEXP IDS run on one open student IFC |
| [`upstream-validate-overlap-2026-08.md`](upstream-validate-overlap-2026-08.md) | Scope overlap with upstream buildingSMART tools |
| [`sla-fixture-p95-2026-08-04.json`](sla-fixture-p95-2026-08-04.json) | Fixture p95 timing snapshot (not a real-project SLA) |
| [`offline-bundle-trial-latest.json`](offline-bundle-trial-latest.json) | Docker offline-bundle trial record |
| [`DEFECT_INJECTION_RECALL_PLAN_2026_09.md`](DEFECT_INJECTION_RECALL_PLAN_2026_09.md) | Mutation-test recall plan |
| [`DEFECT_INJECTION_RECALL_RUN_2026_09.md`](DEFECT_INJECTION_RECALL_RUN_2026_09.md) · [`defect-injection-recall-run-latest.json`](defect-injection-recall-run-latest.json) · [`defect-injection-recall-run-fixture-latest.json`](defect-injection-recall-run-fixture-latest.json) · [`DEFECT_INJECTION_RECALL_SEAM_CLEAN_2026_09.md`](DEFECT_INJECTION_RECALL_SEAM_CLEAN_2026_09.md) | Seam-clean mutation-recall snapshots (`synthetic_only`) |
| [`sla-package-scale-latest.json`](sla-package-scale-latest.json) | Fixture scale inventory |
| [`data-residency-inventory-latest.json`](data-residency-inventory-latest.json) | Storage surfaces and Redis worker notes |
| [`substitution-matrix-latest.json`](substitution-matrix-latest.json) | DI token substitution matrix |
| [`benchmark-report-2026-05-21.md`](benchmark-report-2026-05-21.md) | Benchmark report snapshot |

## Reproducible evidence bundles

From `backend/`:

```bash
python -m aerobim.tools.export_evidence_bundle \
  --pack ../samples/benchmarks/project-package-wall-guid-demo.json \
  --output ../artifacts/evidence-bundle/wall-guid-demo

python -m aerobim.tools.export_evidence_bundle \
  --pack ../samples/benchmarks/project-package-demo.json \
  --output ../artifacts/evidence-bundle/demo-pack
```

See [`../benchmark-evidence-2026.md`](../benchmark-evidence-2026.md), [`../pilot-claim-boundary-2026.md`](../pilot-claim-boundary-2026.md), and [`../../audit/evidence/`](../../audit/evidence/).
