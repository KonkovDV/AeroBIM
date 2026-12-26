---
title: "AeroBIM Reproducibility 2026"
status: active
version: "2.0.0"
last_updated: "2026-12-26"
tags: [aerobim, reproducibility, FAIR, openBIM]
---

# Reproducibility and FAIR Alignment

This page documents how to reproduce AeroBIM checks, benchmarks, and evidence pins from a clean clone.

## Reference pin

| Line | Reference | Use when |
|---|---|---|
| **CI-attested pin** | [`evidence/runtime-baseline-latest.json`](evidence/runtime-baseline-latest.json) (`attested_by=ci`, `claim_level=fixture_engineering`, `publishable=true`) | Citing test counts, LOC, and fixture extraction F1 |
| **Main branch** | `main` | Reading current source code and documentation |

Test counts in `README.md` and `README.ru.md` come strictly from that CI artifact and are refreshed only inside GitHub Actions.

## Standards used in this repository

| Standard | Role |
|---|---|
| [IDS 1.0](https://github.com/buildingSMART/IDS/releases/tag/v1.0.0) | Machine-readable exchange requirements (IfcTester, local XSD schemas) |
| BCF 2.1 / 3.0 | Structural issue handoff ZIP/XML (level T1; CDE import level T2 is `NOT_VERIFIED`) |
| IFC2x3 / IFC4 ADD2 / IFC4x3 ADD2 | Validation substrate — [`ifc-compatibility-matrix.md`](ifc-compatibility-matrix.md) |
| ISO 19650-lite fields | Optional stage, revision, and container metadata on reports |

## Minimal reproduction

From `backend/` (Python 3.12):

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,raster]"
.venv/bin/python -m pytest tests -q
.venv/bin/python -m aerobim.tools.evaluate_extraction --min-macro-f1 0.70
.venv/bin/python -m aerobim.tools.generate_benchmark_report --output-dir ../artifacts/benchmark
.venv/bin/python -m aerobim.tools.run_ablation_study --output ../artifacts/ablation-study-report.json
```

On Windows PowerShell replace `.venv/bin/python` with `.\.venv\Scripts\python.exe` and create the venv with `py -3.12 -m venv .venv`. Generated outputs go into gitignored `artifacts/`.

## Evidence artifacts

| Artifact | Role |
|---|---|
| [`evidence/README.md`](evidence/README.md) | Index of tracked engineering evidence files |
| [`evidence/runtime-baseline-latest.json`](evidence/runtime-baseline-latest.json) | CI-attested LOC, test counts, and fixture `macro_f1` |
| [`evidence/benchmark-report-2026-05-21.md`](evidence/benchmark-report-2026-05-21.md) | Benchmark snapshot |
| [`evidence/sla-pilot-moscow-2026-05-21.json`](evidence/sla-pilot-moscow-2026-05-21.json) | Fixture timing snapshot (not a real-project SLA) |
| [`../audit/evidence/bcf-structural-handoff-2026-07-25.json`](../audit/evidence/bcf-structural-handoff-2026-07-25.json) | BCF structural export (T1) |
| [`../audit/evidence/cde-import-proof/STATUS.json`](../audit/evidence/cde-import-proof/STATUS.json) | CDE import proof (`NOT_VERIFIED`) |
| [`../samples/benchmarks/typical-errors-catalog.json`](../samples/benchmarks/typical-errors-catalog.json) | Typical error catalog scaffold |
| [`../samples/benchmarks/russian-aec-ground-truth.json`](../samples/benchmarks/russian-aec-ground-truth.json) | RU extraction fixture corpus |

## FAIR software self-check

| Principle | Status | Notes |
|---|---|---|
| **Findable** | pass | Public repo, [`CITATION.cff`](../CITATION.cff), [`CITATION.bib`](CITATION.bib) |
| **Accessible** | pass | MIT license for repository code, documented install |
| **Interoperable** | pass | Open JSON, BCF, IDS, IFC formats |
| **Reusable** | pass | Frozen fixture corpus, lockfiles, deterministic core |
| **Tests in CI** | pass | [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) |
| **Claim boundary** | pass | [`pilot-claim-boundary-2026.md`](pilot-claim-boundary-2026.md) |

## Report reproducibility vs. model determinism

Report reproducibility belongs to the deterministic core (`ADR-001`). Advisory LLM/VLM outputs never enter the verdict; they are recorded separately with provenance hashes (see [`ai/LLM_ADVISORY_CONTOUR.md`](ai/LLM_ADVISORY_CONTOUR.md)).

## Explicit limits

1. Metrics in this repository cover synthetic fixtures and open proxy corpora only.
2. No confidential or customer files are stored in git.
3. Automated checks support human review; they do not replace licensed engineering sign-off.
