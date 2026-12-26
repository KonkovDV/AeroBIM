# Changelog

All notable changes to AeroBIM are recorded in this file. Format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

Test counts and fixture metrics are pinned in [`docs/evidence/runtime-baseline-latest.json`](docs/evidence/runtime-baseline-latest.json) rather than duplicated here.

## [Unreleased]

### Added
- **Interactive RU/EN HTML5 presentation** (`site/deck/index.html`, live at `/deck/`), companion notes (`docs/presentation/AeroBIM-2026-Overview.md`), and live training-house HTML/SARIF demo reports (`docs/demo/`, `site/demo/`).
- **Ordinary design package checking (PR #240 core + PR #241 highlights)**: Word/Excel/CSV/PDF intake, up to 64 extra documents (`document_paths`), mark-based cross-file comparison, semantic building grades (`REI 90` satisfies `REI 60`, thermal resistance), paragraph-preserving PDFium reading, narrative clause checking (unparsed clauses block pass), plain-Russian remarks, human-readable HTML front page (`report_front.py`), batch UI upload without Redis on local launches, and `check_folder` / `run-demo` (`--pdf`, `--sarif`, `--open`).
- **OASIS SARIF 2.1.0 export** (`domain/sarif_export.py`, `GET /v1/reports/{id}/export/sarif`, `?include_sarif=true` on atomic bundle, CLI `aerobim.tools.export_sarif`, `SARIF` button in the review shell). Advisory findings always downgrade to `level="note"` / `kind="informational"`; host filesystem paths are stripped; rejected findings carry `suppressions`.
- **BCF 2.1 and 3.0 severity coloring** (`<Coloring>` in `viewpoint.bcfv` validated against local buildingSMART XSDs; structural level T1 only).
- **Deterministic Information Takeoff (ITO)** (`domain/information_takeoff.py`, CLI `export_information_takeoff` in JSON and formula-safe RFC 4180 CSV with exact `Decimal` totals and property fill-rates).
- **Read-only MCP server over stdio** (`domain/mcp_protocol.py`, `tools/mcp_server.py`) exposing eight read-only, tenant-isolated JSON-RPC 2.0 tools (`Content-Length` and NDJSON framing) with zero write paths to `summary.passed`.
- **Split conformal abstention and shift audit** (`domain/conformal_abstention.py`) reporting finite-sample quantiles, SCoRE-style Vovk-Wang e-values, empty-set shift rate, and matched-abstention novelty baseline comparisons (`publishable` stays `false` outside labeled real-project corpora).
- **Dual-rater release agreement gate** (`domain/release_agreement_gate.py`, CLI `check_release_agreement_gate`, optional `--agreement-report` on `export_release_attestation.py`), closing audit item `1.3`.
- **Unsigned `in-toto Statement v1` evidence receipt** (`attestation.intoto.json`) and `findings.sarif.json` inside `export_evidence_bundle`, independently verified by `verify_evidence_bundle`.
- **Bilingual zero-CDN GitHub Pages site** (`site/` + `.github/workflows/pages.yml`) with an interactive fail-closed outcome simulator, Open Graph metadata, and CLI/API/MCP quick-start tabs.
- **Zero-secret repository hygiene gate** (`scripts/check_repo_hygiene.py`) and **OpenSSF Scorecard** workflow (`.github/workflows/scorecard.yml`).
- **GitHub governance files**: `.github/release.yml`, weekly scheduled `baseline-refresh.yml`, grouped Dependabot updates (including `docker`), and required confirmation checks on issue templates.

### Changed
- Tightened `_ReportLike` in `domain/run_manifest.py` to read-only `@property` attributes for `mypy --strict` parity and removed a redundant `# type: ignore` in `run_vertical_slice.py`.
- Rewrote `README.md`, `README.ru.md`, architecture docs, and community guides in plain engineering prose aligned with [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md).
- Hardened GitHub Actions workflows with explicit concurrency, job timeouts, `persist-credentials: false`, `npm run lint`, updated SHA-pinned actions (`setup-python` `v7.1.0`, `setup-node` `v7.2.0`, `upload-artifact` `v7.0.2`, `upload-pages-artifact` `v5.0.1`, `codeql-action` `v4.39.7`), and refreshed frontend minor/patch dependencies.

### Removed
- Legacy contest submission assets, shadow demo modules, and agent-bus scaffolding; repository operates strictly as a standalone open-source project under MIT.

## [0.1.0] - 2026-05-20

### Added
- Initial public release of the deterministic openBIM validation engine, FastAPI service, React/Vite review shell, offline IDS 1.0 schema loading, PDFium child-process extraction, and fail-closed outcome policy (`ADR-001`).
