# AGENTS.md

Engineering rules and architectural invariants for contributors and automated agents working in this repository.

## Workflow
- Work on a dedicated branch from `main` (for example `fix/<area>-<short>` or `feat/<area>-<short>`). Base pull requests on `main` only.
- Keep each pull request focused on a single change or finding.
- Do not modify `.github/` workflow security gates or `governance/trusted_signing_keys/` unless the task explicitly asks for it.
- Never commit secrets, personal data, private project documents, native CAD/BIM binaries (`.rvt`, `.nwd`, `.dwg`, `.lir` except `samples/cad/placeholder-source.dwg`), or blobs larger than 50 MiB.

## Local checks before opening a PR
From the repository root (PowerShell: separate commands with `;` and check `$LASTEXITCODE`):

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,raster]"
.venv/bin/python -m ruff check src tests scripts
.venv/bin/python -m ruff format --check src tests scripts
.venv/bin/python -m mypy src/aerobim --strict --ignore-missing-imports
.venv/bin/python -m pytest tests -q

.venv/bin/python ../scripts/check_node_versions.py
.venv/bin/python ../scripts/check_repo_hygiene.py
.venv/bin/python -m aerobim.tools.check_markdown_links --root ..
.venv/bin/python -m aerobim.tools.export_runtime_baseline --check-readme --skip-artifact-drift
.venv/bin/python scripts/verify_ruff_s_band_inventory.py
.venv/bin/python scripts/verify_no_private_tracked_paths.py

cd ../frontend
npm ci
npm run lint
npm test -- --run
npm run build
```

Verify capability claims against [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md) and never duplicate CI test-count integers outside `docs/evidence/runtime-baseline-latest.json`.

## Architectural invariants
- **Verdict ownership (`ADR-001`):** Only the deterministic core (`EvidenceAssembler` + `DeterminismGate` + `package_outcome.py`) computes `summary.passed` and `summary.outcome`. LLM/VLM and OCR outputs stay in the `advisory` contour and never change the verdict (`OFF == ON`).
- **Single entry points and offline schemas:** Open IFC models only through `open_ifc_model` / `open_ifc_file` / `open_ifc_session` (`ifc_file_open.py`) with SPF-vs-`RocksDB` entity count reconciliation. Load IDS 1.0 XSD schemas only through `load_offline_ids_schema` / `ensure_ifctester_offline_schema` (`allow="local"`, no network requests to `www.w3.org`).
- **PDF text layer:** Annotations and integrity signals are read via PDFium in a child process (`pdfminer.six` only as fallback if PDFium cannot open the file). Lines assemble by box overlap with 1 pt slack so hyphens stay attached. Hidden text means font size ≤ 0.05 pt (`FPDFText_GetFontSize`). Cyrillic-dominant layers (≥ 40 Cyrillic letters and > 2× Latin count) bypass bundled OCR. Title-block captions above cells (`stamp_caption_above.py`) are stored separately and never satisfy or fail a drawing rule. Definition: [`docs/extraction-integrity-2026.md`](docs/extraction-integrity-2026.md).
- **Abstention and calibration:** Disagreement between the PDF text layer and OCR on 2D stamps (`stamp_dual_read.py`) yields `ABSTAIN` with `requires_hitl=True`. Calibration (`compute_reliability_report.py`) computes Wilson intervals, ECE, and Brier score; `publishable` stays `false` outside a labeled real-project corpus or when `n < 100`.
- **Decimal ε band and mark identity:** `within_epsilon` / `measured_delta` compare numbers via `Decimal` so binary float tails never push boundary values past ε. Steel grade homoglyphs fold (`С345` = `C345`, Latin `I` never folds). Short riser lists and ranges (`В2.7,8,9`, `В2.4–В2.6`) match single marks in `target_ref`.
- **Calculation comparison unit:** Cite only the triple `element_id × section_id × parameter_id`. An incomplete or mismatched triple reports `observation_status=NOT_VERIFIED`. `MATCH` checks declared printed values only; it does not re-run a structural solver or set `summary.passed`.
- **Abstention sweep and e-processes:** `abstention_sweep.py` sweeps thresholds on the fixture deck (`hitl_required` share is non-decreasing; ECE/Brier stay `null` without outcome labels). `e_process_simulation.py` (LCG, seed `20261018`) compares Vovk–Wang mixtures, power calibrators, and truncated aGRAPA against naive $p < \alpha$.
- **Manuscript tables:** `manuscript_tables.py` copies numbers from the CI pin only when `attested_by=ci` and `claim_level` is non-empty. Never copy baseline numbers into markdown tables by hand.
- **Exchange contract:** `exchange_contract.py` (`1.0.0`) refuses findings without `finding_id` and `evidence_refs`. Reject / false-positive / clarify decisions require a note, and `writes_summary_passed` is always `false`.
- **Fail-closed audit invariants (Dec 2026):** Absence never passes. A report without a capability table gets `BLOCKED` on every profile. On `customer_pilot_demo` and `moscow_agr_2026`, unit scale, calculation compare, quantities, and IDS must be `OK` (IDS may skip only with `IDS validation not requested`). Unknown profile names fail startup. Shared API bearer tokens may only open, triage, or escalate findings — decisions require a reviewer. Only `resolve_issue_origin` (`advisory_origin.py`) answers whether a finding came from the model. SI-prefixed units preserve GOST 8.417 case (`m` ≠ `M`); `inf` and `nan` fail tolerance. Reproducibility hashes bind element GUID, property address, source chain, and explicit absence of capability tables. Tenant IDs normalize exclusively via `core/security/tenant_id.py` (NFC + strip, case preserved). Findings in `NOT_VERIFIED` cannot be closed; severity participates in finding fingerprints and revision diffs. OpenRebar v2 reports cap outcome at `REVIEW_REQUIRED`. Report listings, HTML, and PDF show `summary.outcome` alongside `summary.passed`. Details: [`audit/reports/RTA_AUDIT_2026_12.md`](audit/reports/RTA_AUDIT_2026_12.md).

## Commit hygiene
- No bot `Co-authored-by` trailers and no "generated by" wording.
- No stray `print` or `console.log` outside CLI tools, no commented-out code, no TODO without an issue reference, no temporary artifacts.
- Refer to roles ("reviewer", "maintainer", "owner") rather than personal names in prose.
