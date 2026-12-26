---
title: "AeroBIM Capability Claim Matrix 2026"
status: active
version: "2.0.0"
last_updated: "2026-12-26"
---

# Capability × Claim Matrix

This matrix separates what is verified by code and tests in this repository from capabilities that remain partial, unverified, or explicitly out of scope. CI-attested test counts live exclusively in [`evidence/runtime-baseline-latest.json`](evidence/runtime-baseline-latest.json); do not duplicate them here.

Live API honesty endpoint: `GET /v1/system/capabilities` (schema `1.3.0`).

## Core directions and honest statuses

| Direction | Implementation | Fixture coverage | External / real-project proof | Notes |
|---|---|---|---|---|
| IFC property & quantity checks (2x3 / 4 / 4x3) | Ready | Unit + integration | Pending labeled corpus | Single entrypoint `ifc_file_open.py` with SPF/RocksDB count check |
| IDS 1.0 validation | Ready | Official bSI suite + local packs | Pending signed org profile | Local XSD mapping (`allow="local"`), no outbound requests |
| Native DWG | Missing (fail-closed) | Explicit rejection | Out of scope | `UNSUPPORTED_NATIVE_FORMAT`; convert to DXF/PDF/IFC externally |
| DXF | Partial (`[cad]` extra) | Fixture TEXT/MTEXT | Not claimed | Never reported as native DWG support |
| Native RVT / NWD / `.lir` | Missing (fail-closed) | Explicit rejection | Out of scope | Closed vendor formats rejected before processing |
| Core PDF text layer & crop | Ready (`pypdfium2`) | Unit + integration | Not render-vs-extract | `pdfminer.six` fallback only if PDFium cannot open; child process |
| Stamp dual-read (PDF vs OCR) | Ready | Synthetic tests | Pending real scans | Disagreement yields `ABSTAIN` and `requires_hitl=True` |
| Calculation table compare | Ready (`xlsx` / `docx`) | Fixture tests | Pending real sets | Triple `element_id × section_id × parameter_id`; never a solver |
| Calculation correctness (FEA solver) | Not implemented | — | Out of scope | Only declared printed values are compared |
| Geometric hard clash | Optional (`[clash]`) | Fixture | Pending real MEP | Requires `ifcclash` configured |
| MEP system-aware clash | Scaffold only | `ENG_FIXTURE` | `NOT_VERIFIED` | `geometry_verified=False` until real federated verification |
| IFC streaming & disk R-tree | Designed only | JSON sidecar only | Not implemented | SPF open cap stays 256 MiB; RocksDB handles larger models |
| BCF 2.1 / 3.0 export (T1) | Ready | Integration | Structural XML/ZIP only | Proven in `audit/evidence/bcf-structural-handoff-*.json` |
| BCF CDE import (T2) | `NOT_VERIFIED` | Empty proof dir | Pending target CDE | Export success does not prove CDE import |
| OIDC JWT validation | Ready | Unit + security tests | IdP config external | Requires `kid`, pinned `RS256`, strict tenant claim |
| OIDC BFF browser login | Stub / lab mode | Unit tests | `NOT_IMPLEMENTED` | Production SSO not claimed |
| Detached signature envelope | Partial | Unit tests | `trust_chain=not_verified` | Hash/structure check only; no CA/QES trust verification |
| Offline deployment | Docker bundle | CI smoke | Bare-metal deferred | `docker load` + `--network none` |

## Claims that remain disallowed without external evidence

- **Accuracy >90% or ≤30 min SLA on real projects.** Fixture `macro_f1` and synthetic benchmarks are regression checks only.
- **Native DWG, RVT, NWD, or `.lir` parsing.** All remain fail-closed.
- **Independent structural recalculation.** `MATCH` means printed numbers agree within Decimal ε.
- **Verified CDE import from BCF export.** Structural T1 does not prove target-system T2.
- **Certified GOST / ISO compliance.** Standards mappings (`GOST R 72514-2026`, `GOST R 72515-2026`, `PNST 841-2023`) are documentation aids, not certifications.
- **LLM/VLM verdict ownership.** Advisory layers can never flip `summary.passed` (`OFF == ON`).
- **Entire bundle is MIT without third-party notices.** Repository code is MIT; dependencies keep their own SPDX licenses (see [`license-policy-2026.md`](license-policy-2026.md)).

## Outcome reducer (`package_outcome.py`)

`summary.passed` is derived strictly from `summary.outcome` (`true` only for `pass` and `pass_with_warnings`):

| `summary.outcome` | Condition |
|---|---|
| `failed` | Deterministic `error` finding, or hard clash while that policy is active |
| `blocked` | Missing capability table or required capability not `OK` |
| `review_required` | Unresolved drawing read, missing provenance, or OpenRebar v2 cap |
| `pass_with_warnings` | Required capabilities `OK`, zero errors, warnings present |
| `pass` | Required capabilities `OK`, zero errors, zero warnings |
