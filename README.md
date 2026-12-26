<p align="center">
  <img src="AeroBIM.png" alt="AeroBIM" width="380">
</p>

# AeroBIM

[Русская версия](README.ru.md) · [Live Overview (GitHub Pages)](https://konkovdv.github.io/AeroBIM/) · [Presentation](https://konkovdv.github.io/AeroBIM/deck/) · [Live Sample Report](https://konkovdv.github.io/AeroBIM/demo/house-with-errors.html) · [Changelog](CHANGELOG.md)

[![CI](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/ci.yml?branch=main&event=push&label=CI)](https://github.com/KonkovDV/AeroBIM/actions/workflows/ci.yml?query=branch%3Amain)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/codeql.yml?branch=main&label=CodeQL)](https://github.com/KonkovDV/AeroBIM/actions/workflows/codeql.yml?query=branch%3Amain)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/KonkovDV/AeroBIM/badge)](https://scorecard.dev/viewer/?uri=github.com/KonkovDV/AeroBIM)
[![Pages](https://img.shields.io/badge/GitHub%20Pages-RU%20%2F%20EN-0f4c81)](https://konkovdv.github.io/AeroBIM/)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Node 22.22.2+](https://img.shields.io/badge/node-22.22.2%2B-339933.svg)](.nvmrc)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Cite: CITATION.cff](https://img.shields.io/badge/cite-CITATION.cff-orange.svg)](CITATION.cff)

**AeroBIM** checks the seams between files in a construction design package before those files reach the site. Each file can look fine on its own — the IFC opens cleanly, the PDF sheet is legible, the schedule totals match themselves — and still disagree across boundaries: a wall carries `REI30` in the model while the requirement asks for `REI60`, a room area diverges between the sheet and `IfcSpace`, or a steel grade drifts between revisions.

AeroBIM runs deterministic cross-file checks across IFC, IDS 1.0, PDF text layers, Word/Excel/CSV schedules, and declared calculation tables, ties every finding to its source (`finding_id`, `source_id`, `evidence_refs`, GUID, storey/axis, or sheet region), and hands a plain-language front page plus technical record to a human reviewer. Export produces HTML, JSON, OASIS SARIF 2.1.0, a PDF coverage draft, deterministic Information Takeoff (JSON/CSV), and structural BCF 2.1 / 3.0 ZIP files with severity coloring.

## Where AeroBIM fits

| Layer | Responsibility |
|---|---|
| Common Data Environment (CDE) | Storage, access control, versions, approval routes |
| Authoring-tool model checker | Internal geometry, attributes, and clashes inside one model |
| **AeroBIM** | Cross-file consistency across IFC, IDS 1.0, PDF text layers, schedules, and declared calculation tables |

Language models and OCR never own the pass/fail decision. Turning advisory models off or on leaves `summary.passed` and `summary.outcome` identical (`OFF == ON`, see [`ADR-001`](docs/architecture/ADR-001-verdict-ownership-2026.md)).

## Fail-closed outcomes

Missing checks do not turn into green badges. The reducer in `package_outcome.py` evaluates outcomes top to bottom and stops on the first match:

| `summary.outcome` | When it triggers | `summary.passed` |
|---|---|---|
| `failed` | Deterministic `error` finding, or hard clash while clash policy is active | `false` |
| `blocked` | Missing capability table or required capability not `OK` | `false` |
| `review_required` | Unresolved drawing read, missing provenance, or OpenRebar v2 cap | `false` |
| `pass_with_warnings` | Required checks `OK`, zero errors, warnings remain | `true` |
| `pass` | Required checks `OK`, zero errors, zero warnings | `true` |

A report without a capability table is always `blocked` on every profile.

## Quick start

Python **3.12** runs the backend and headless CLI without Node or Docker. Node **22.22.2+** is needed only for the browser review shell.

### Windows (PowerShell)

```powershell
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,raster]"
.\.venv\Scripts\python.exe -m aerobim.tools.run_demo_ifc_acceptance_gate
```

Or run the installed console script `.\.venv\Scripts\aerobim-demo.exe`. Keep the quotes around `".[dev,raster]"` in PowerShell. If `IfcOpenShell` fails to import on Windows, install the Microsoft VC++ 2015-2022 x64 redistributable and run `.\check-launch.bat` from the repository root to diagnose the setup.

### Linux / macOS

```bash
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,raster]"
python -m aerobim.tools.run_demo_ifc_acceptance_gate
```

Run `./check-launch.sh` from the repository root for environment diagnostics. On the built-in demo pack, `"passed": false` is the expected result — the pack carries a planted defect (`REQ-FIRE-001` expects `REI60`, wall `1XYVUKGoDDbREfVxRKsHkl` carries `REI30`).

### Browser review shell (optional)

Start both FastAPI (`http://127.0.0.1:8080`) and Vite/React (`http://127.0.0.1:5173`) from the repository root once `backend/.venv` exists and Node 22.22.2+ is installed:

- Windows PowerShell: `.\start.bat` (keep `.\`; bare `start` invokes `Start-Process`)
- Linux / macOS: `./start.sh`
- Inside `backend/` venv: `python -m aerobim.tools.run_review_stand`

See [`frontend/README.md`](frontend/README.md) for the eight screens, smoke scripts, and the 256 MiB browser viewer limit.

<details>
<summary>uv, hashed lockfiles, Dev Container, and air-gapped Docker</summary>

- **Linux / CI hashed lock:** [`backend/requirements-lock.txt`](backend/requirements-lock.txt) (runtime, excludes optional AGPL PyMuPDF; do not install on Windows because of `uvloop`).
- **Windows hashed lock:** [`backend/requirements-win-lock.txt`](backend/requirements-win-lock.txt) (online install for `x86_64`, then `.\.venv\Scripts\python.exe -m pip install -e . --no-deps`).
- **Dev Container / Codespaces:** [`.devcontainer/`](.devcontainer/) (Python 3.12, Node 22.22.2+, `.[dev,raster]`).
- **Air-gapped Docker bundle:** [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md) (`docker load` + `--network none`).
- Optional extras `.[clash]`, `.[docling]`, `.[enterprise]`, and `.[pdf-agpl]` are not required for the commands above.

</details>

## Core engineering choices

- **Single IFC entry point.** `IFC2x3`, `IFC4 ADD2` (ISO 16739-1:2018), and `IFC4x3` (ISO 16739-1:2024) open only via `ifc_file_open.py` with SPF-vs-RocksDB entity count reconciliation. Models above 256 MiB up to 1.5 GB use RocksDB on disk.
- **Offline IDS 1.0 schemas.** `ifctester` loads local W3C XSD mappings (`allow="local"`), making zero outbound requests to `www.w3.org`.
- **Isolated PDFium reading.** Annotations and integrity signals run inside a child process with timeout and size caps (`pdfminer.six` only as fallback if PDFium cannot open the file). Hidden text means font size ≤ 0.05 pt (`FPDFText_GetFontSize`). Cyrillic-dominant layers bypass bundled OCR.
- **Stamp dual-read & calibration.** Vector PDF text vs. OCR disagreement on 2D stamps (`stamp_dual_read.py`) returns `ABSTAIN` and `requires_hitl=True`. Calibration uses Wilson 95% intervals, equal-mass ECE, Brier score, and Gwet's AC₁ (`publishable` stays `false` when `n < 100` or outside labeled real-project data).
- **Decimal tolerance & mark identity.** Measurements compare via `Decimal` (`within_epsilon` / `measured_delta`) so float tails never break boundary checks. Steel grade homoglyphs fold (`С345` = `C345`; Latin `I` never folds). Riser lists and ranges (`В2.7,8,9`, `В2.4–В2.6`) match single marks in `target_ref`.
- **Declared calculation tables.** `calculation_table_compare.py` cites only the complete triple `element_id × section_id × parameter_id`. Missing or mismatched triples return `NOT_VERIFIED`; `MATCH` checks printed numbers only and never claims solver verification.
- **Sequential monitoring.** `e_process_simulation.py` compares Vovk–Wang mixtures, power calibrators, and truncated aGRAPA martingales against naive `p < α` rules.
- **Exchange contract (`1.0.0`) & attestation.** `exchange_contract.py` refuses findings without `finding_id` and `evidence_refs`. Reject / false-positive / clarify decisions require a note, and `writes_summary_passed` is always `false`. Evidence bundles emit `findings.sarif.json` and an unsigned `in-toto Statement v1` receipt (`attestation.intoto.json`).
- **Check a folder or the 6-file training house (no Redis, no Docker):** `./run-demo.sh` (Linux/macOS), `.\run-demo.bat` (Windows), or `python -m aerobim.tools.check_folder "path/to/folder" --pdf --sarif --bcf 3.0 --ito --json --open`. Pass `--update` to `run-demo` when refreshing dependencies; repeated runs work offline once installed. See the generated sample reports: [`house-with-errors.html`](docs/demo/house-with-errors.html) (7 planted defects + 1 clause left for a person) and [`house-correct.html`](docs/demo/house-correct.html).
- **CI/CD, MCP, takeoff & shift audit.** `export_sarif` emits OASIS SARIF 2.1.0 with multi-document RFC 3986 URIs, `runs[0].artifacts`, and `external` review suppressions. `mcp_server` exposes eight strictly read-only JSON-RPC 2.0 tools over stdio with tenant ACL isolation. `export_information_takeoff` (also `GET /v1/reports/{id}/export/ito`) builds Decimal-exact ITO matrices with IFC unit scaling, assembly deduplication, and `IfcSpace` support. `conformal_abstention.py` reports empty-set shift rates and matched novelty baselines, while `release_agreement_gate.py` enforces κ/α/AC₁ thresholds and confusion-matrix sums before release claims. See [`docs/architecture/sota-2026-interoperability-and-assurance.md`](docs/architecture/sota-2026-interoperability-and-assurance.md).
- **Ordinary package checking (Dec 2026).** Reads `.docx`, `.xlsx`, `.csv`, PDF, and up to 64 extra documents (`document_paths`) in one run; matches thickness, area, and counts by element mark; compares fire ratings and thermal resistance semantically (`REI 90` satisfies `REI 60`); rebuilds justified PDF paragraphs; verifies narrative spec clauses and lists unparsed clauses instead of passing silently; writes plain-Russian remarks with a designer-readable HTML front page (`report_front.py`); and runs batch UI uploads directly in the API process when Redis is unset locally.

## Honest scope and limitations

Verified in this repository vs. explicitly out of scope:

| Area | Status |
|---|---|
| Deterministic IFC / IDS 1.0 / cross-document checks | Verified on fixtures in CI |
| Advisory LLM/VLM isolation (`OFF == ON`) | Verified by invariance & prompt-injection suites |
| BCF 2.1 / 3.0 export (structural ZIP/XML, level T1) | Verified; target CDE import (level T2) is `NOT_VERIFIED` |
| Native `RVT`, `NWD`, `DWG`, and `.lir` parsing | Out of scope; rejected with `UNSUPPORTED_NATIVE_FORMAT` |
| Independent FEA / structural recalculation | Out of scope; declared table values only |
| Real-project accuracy >90% or ≤30 min SLA | Not claimed; repo metrics cover fixtures only |
| Federated MEP system clash | `NOT_VERIFIED` pending real coordinated MEP model |
| Production OIDC BFF / SSO | `NOT_IMPLEMENTED` (JWT validation exists; BFF is stub/lab) |
| QES / detached signature trust chain | `trust_chain=not_verified` (envelope hash check only) |

See [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md) and [`docs/capability-claim-matrix-2026.md`](docs/capability-claim-matrix-2026.md) for full details.

## HTTP API (summary)

`GET /health` and `GET /ready` are unauthenticated. `/v1/*` routes require a bearer token or OIDC JWT outside development anonymous mode.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` · `/ready` | Liveness and readiness |
| `GET` | `/v1/system/capabilities` | Live capability matrix and scope boundary |
| `POST` | `/v1/uploads` | Multipart upload with size and format checks |
| `POST` | `/v1/validate/ifc` | Validate IFC against requirements and IDS |
| `POST` | `/v1/analyze/project-package` | Synchronous package analysis |
| `POST` | `/v1/analyze/project-package/submit` | Queue job in Redis for `aerobim.worker` |
| `GET` | `/v1/analyze/project-package/jobs/{job_id}` | Poll background job |
| `GET` | `/v1/reports` · `/v1/reports/{id}` | List and fetch persisted reports |
| `GET` | `/v1/reports/{id}/coverage` | Per-source check coverage map |
| `GET` | `/v1/reports/{id}/revision-diff` | Delta between two saved revisions |
| `GET` | `/v1/reports/{id}/export/{json,html,pdf,sarif,bcf,bundle}` | Export reports (`?version=3` for BCF 3.0, `?include_sarif=true` for bundle) |
| `POST` | `/v1/reports/{id}/review-events` | Append reviewer decision (shared service token cannot decide) |
| `GET` | `/v1/auth/bff` | Auth discovery (default `501 NOT_IMPLEMENTED`) |

In development only, `POST /v1/demo/seed-fixture` loads the repository fixture pack for the review shell; it is absent in OpenAPI and non-dev builds.

## Architecture

The backend exposes **51 Protocol ports**, **83 adapter modules**, and **67 DI tokens** in `bootstrap_container()` (verified against [`docs/evidence/runtime-baseline-latest.json`](docs/evidence/runtime-baseline-latest.json)). Dependencies point inward across five layers:

```text
core/            DI container, tokens, configuration
domain/          Immutable models, Protocol ports, deterministic rules
application/     Use cases, evidence assembly, contradiction checks
infrastructure/  IfcOpenShell, IfcTester, PDFium, RapidOCR, BCF, Disk/S3, Postgres, Redis
presentation/    FastAPI routes, standalone HTML/PDF export
```

## Configuration

A local clone runs on defaults. CI checks the table against `settings.py` both ways.

<details>
<summary>Full <code>AEROBIM_*</code> table</summary>

| Variable | Default | Description |
|---|---|---|
| `AEROBIM_HOST` | `127.0.0.1` | Bind address |
| `AEROBIM_PORT` | `8080` | Bind port |
| `AEROBIM_DEBUG` | `false` | Debug mode (also enables localhost CORS defaults when origins unset) |
| `AEROBIM_STORAGE_DIR` | `var/reports` | Report persistence directory |
| `AEROBIM_CORS_ORIGINS` | *(auto)* | Comma-separated CORS origins |
| `AEROBIM_CORS_ALLOW_CREDENTIALS` | *(auto)* | `true` in development/test for a finite origin list; `customer_pilot`/`production` require explicit `true` |
| `AEROBIM_ENV` | `development` | Environment name; non-dev requires bearer/OIDC (fail-closed) |
| `AEROBIM_SIGNOFF_PROFILE` | *(auto)* | `customer_pilot` and `production` are closed customer contours: capabilities fail closed and outbound advisory LLM calls are forbidden. `customer_pilot_demo` and `moscow_agr_2026` are **honest-scope** contours (development/test only): clash/MEP/bSI-submit stay out of scope (honest SKIPPED, not faked); unit scale, calculation match, quantities and IDS must still be OK, as on the hard contours (IDS may be skipped only with the declared reason `IDS validation not requested`); FAILED engines still block; LLM egress still forbidden. A report without a capability table is BLOCKED on every profile. `moscow_agr_2026` cites DGP-R-1/26 CIM AGR, not demo convenience. Unset outside development resolves to `production`. Also accepts `development` and `fixture` |
| `AEROBIM_API_BEARER_TOKEN` | *(unset)* | Bearer for `/v1/*`; required unless `AEROBIM_ALLOW_ANONYMOUS_DEV` |
| `AEROBIM_ALLOW_ANONYMOUS_DEV` | `false` | Opt-in anonymous API in development/test only (`from_env`) |
| `AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK` | `false` | Ack anonymous + non-loopback bind (Docker: ports map to `127.0.0.1` only) |
| `AEROBIM_CLASH_AFFECTS_PASS` | `false` | Soft only in development/fixture; forced `true` under pilot/production sign-off |
| `AEROBIM_CLASH_SKIP_TINY` | `true` | Skip degenerate/tiny IFC products before IfcClash; all-skipped still FAILED |
| `AEROBIM_CLASH_MIN_AABB_VOLUME_M3` | `1e-6` | AABB volume threshold used when `AEROBIM_CLASH_SKIP_TINY` is on |
| `AEROBIM_REQUIRE_CLASH` | `false` | Soft only in development/fixture; forced under pilot/production |
| `AEROBIM_REQUIRE_MEP_SYSTEM_CLASH` | `false` | When true, MEP `NOT_VERIFIED` blocks Shared-gate pass |
| `AEROBIM_MEP_FEDERATED_SCOPE_PATH` | *(unset)* | Federated MEP scope JSON (VERIFIED customer or ENG_FIXTURE) |
| `AEROBIM_MEP_AABB_FILTER` | `true` | Optional AABB broadphase for MEP matrix pairs; still `geometry_verified=False` |
| `AEROBIM_PDF_BACKEND` | `pdfium` | Core PDF: `pdfium` / `none`; optional legacy `pymupdf` only with `pdf-agpl` |
| `AEROBIM_MAX_IFC_BYTES` | `268435456` | Max **SPF in-memory** IFC open: 256 MiB. Comparable to the buildingSMART Validation Service cap of 256 MB on an uncompressed `.ifc`, not the same unit. Files above this and up to the model ingest cap open via IfcOpenShell RocksDB |
| `AEROBIM_MAX_OFFICE_BYTES` | `268435456` (dev); `500000000` on `customer_pilot`/`production` unless `AEROBIM_APPLY_PILOT_UPLOAD_CAPS=0` | Office ingest cap (PDF/Office), 500 MB decimal when applied |
| `AEROBIM_MAX_MODEL_BYTES` | `268435456` (dev); `1500000000` on `customer_pilot`/`production` unless `AEROBIM_APPLY_PILOT_UPLOAD_CAPS=0` | Model ingest **and disk-analyze** cap (IFC/ZIP/CAD), 1.5 GB decimal when applied. WASM viewer stays 256 MiB |
| `AEROBIM_APPLY_PILOT_UPLOAD_CAPS` | `true` under `customer_pilot`/`production`; ignored in development | Apply the stated 500 MB / 1.5 GB caps. SPF open stays 256 MiB; 1.5 GB IFC uses RocksDB |
| `AEROBIM_CROSS_DOC_SEVERITY` | `warning` | Severity for cross-document contradictions: `error` (blocking), `warning`, `info` |
| `AEROBIM_REMARK_LOCALE` | `ru` | Remark template language for deterministic generators (`ru` / `en`) |
| `AEROBIM_PRIORITY_PROFILE` | `default` | Review order (`default` or `customer`). `customer` is the pilot weighting. A warning does not sort above an error. The score does not change the package flag |
| `AEROBIM_DB_URL` | *(unset)* | Optional Postgres URL for report summary indexing. Bootstrap issues `CREATE`/`ALTER`, so production should migrate schema out of band and then grant a DML-only role |
| `AEROBIM_REPORT_TTL_DAYS` | *(unset)* | Optional TTL for persisted report payloads; unset means unlimited retention |
| `AEROBIM_S3_BUCKET` | *(unset)* | Optional S3/MinIO bucket for object storage |
| `AEROBIM_S3_ENDPOINT_URL` | *(unset)* | Optional MinIO/custom S3 endpoint |
| `AEROBIM_S3_REGION` | `us-east-1` | Signing region for S3-compatible storage |
| `AEROBIM_S3_ACCESS_KEY_ID` | *(unset)* | Optional access key for S3-compatible storage |
| `AEROBIM_S3_SECRET_ACCESS_KEY` | *(unset)* | Optional secret key for S3-compatible storage |
| `AEROBIM_S3_PREFIX` | `aerobim` | Prefix applied to object keys in S3-compatible storage |
| `AEROBIM_LLM_ADVISORY_ENABLED` | `false` | Development only: opt-in OpenAI-compatible advisory model. Never sets `summary.passed`; reports `ready=false` under `customer_pilot` and `production`. The deprecated alias `AEROBIM_LLM_LOCAL_ENABLED` still works but warns at boot |
| `AEROBIM_LLM_BASE_URL` | *(unset; Studio default when provider=`yandex-ai-studio`)* | Loopback or RF HTTPS OpenAI-compat base (`…/v1`); SSRF-gated at boot |
| `AEROBIM_LLM_API_KEY` | *(unset)* | Optional bearer for Studio; never logged / never in `audit_event` |
| `AEROBIM_LLM_PROVIDER` | `qwen-local` | Provider label (`qwen-local` / `yandex-ai-studio`) |
| `AEROBIM_LLM_MODEL` | `Qwen3.6-27B` | Local bare id, or Yandex `gpt://{folder}/{model}` |
| `AEROBIM_LLM_MODEL_REVISION` | *(required if enabled)* | Exact catalog version (not `latest`/`rc`); composed into URI |
| `AEROBIM_LLM_FOLDER_ID` | *(unset)* | Yandex folder → `x-folder-id` + URI composition |
| `AEROBIM_LLM_AUTH_SCHEME` | `Bearer` | `Bearer` or `Api-Key`, depending on the provider |
| `AEROBIM_LLM_SEND_SEED` | `true` (`false` for Studio) | Omit `seed` when false (Yandex may 400) |
| `AEROBIM_LLM_RESPONSE_FORMAT_MODE` | `json_object` (`json_schema` for Studio) | Yandex prefers `json_schema` + `REMARK_JSON_SCHEMA` |
| `AEROBIM_LLM_DATA_LOGGING_ENABLED` | `false` | When false, send `x-data-logging-enabled: false` (audit-recorded) |
| `AEROBIM_LLM_MODEL_SHA256` | *(unset)* | Optional checkpoint hash in usage/audit |
| `AEROBIM_LLM_MAX_TOKENS_PER_CALL` | `4096` | Fail-closed token cap per call |
| `AEROBIM_LLM_MAX_TOKENS_PER_RUN` | `100000` | Fail-closed per-run cap |
| `AEROBIM_LLM_MAX_TOKENS_PER_DAY` | `300000` | Fail-closed daily cap |
| `AEROBIM_LLM_BUDGET_TZ` | `Europe/Moscow` | IANA timezone for day-roll of the daily cap |
| `AEROBIM_LLM_BUDGET_LEDGER` | *(unset)* | Shared JSON ledger path across workers; **required** for grant ops (without it: process-local ≈ N× day cap) |
| `AEROBIM_LLM_MAX_COMPLETION_TOKENS` | `512` | Completion budget passed to the API |
| `AEROBIM_LLM_MAX_CONCURRENT` | `4` | Semaphore for parallel advisory calls |
| `AEROBIM_LLM_ADVISORY_MAX_ISSUES` | `32` | Max findings to overlay with AI remark drafts per analyze |
| `AEROBIM_LLM_429_RETRIES` | `3` | Linear backoff retries on HTTP 429 before SKIPPED |
| `AEROBIM_LLM_ALLOWED_HOSTS` | *(built-in)* | Extra allowlisted hostnames (comma-separated); `-`/`none` replaces the set with empty. Alibaba/OpenAI always forbidden |
| `AEROBIM_CUSTOMER_PACK_LLM_EGRESS` | `deny` under pilot/production; `allow` in development | Customer-pack LLM/VLM host preset. `deny` empties the allowlist. `allow` under pilot/production requires written consent ref |
| `AEROBIM_CUSTOMER_PACK_LLM_EGRESS_CONSENT_REF` | *(unset)* | Required when egress=`allow` under `customer_pilot`/`production`. Letter/id of written consent; not a GO claim |
| `AEROBIM_HYBRID_PROVIDER_CONFIG` | *(unset)* | Path to hybrid provider JSON (`schema_version` ≥1.1 requires `model_revision`) |
| `AEROBIM_API_TENANT_ID` | *(unset)* | Optional tenant id for multi-tenant API auth |
| `AEROBIM_APP_NAME` | `aerobim` | Application name for logs / OpenAPI title |
| `AEROBIM_BCF_API_BASE_URL` | *(unset)* | Optional BCF API base URL (enterprise sync) |
| `AEROBIM_BCF_API_PROJECT_ID` | *(unset)* | Optional BCF project id |
| `AEROBIM_BCF_API_TOKEN` | *(unset)* | Optional BCF API bearer token |
| `AEROBIM_BCF_API_VERSION` | `2.1` | BCF API version label |
| `AEROBIM_BSI_API_TOKEN` | *(unset)* | Optional buildingSMART Validation Service token |
| `AEROBIM_BSI_VALIDATION_URL` | *(built-in)* | Optional override for bSI Validation Service URL |
| `AEROBIM_GATES_ATTESTED` | *(CI only)* | Comma-separated CI job names attested into the runtime baseline; ignored locally, and must equal the required gate set under GitHub Actions |
| `AEROBIM_HTTP_RATE_LIMIT_PER_MINUTE` | `120` | Pre-auth **per-IP** bucket for mutating `/v1` POSTs and GET `/v1/auth/login` + `/callback` + `/session`; after successful auth a second **per-principal** (`tenant_id:subject`) bucket applies to those POSTs. `0` disables in development; **must be >0** under pilot/production |
| `AEROBIM_TRUSTED_PROXY_IPS` | *(unset)* | Comma-separated peer IPs allowed to supply `X-Forwarded-For` for rate-limit keys; empty = never trust XFF |
| `AEROBIM_IFC_PARSE_CACHE_DIR` | *(unset)* | Optional on-disk IFC parse cache directory |
| `AEROBIM_KIMI_API_BASE_URL` | *(unset)* | Deprecated alias of the primary VLM base URL (internal name). Default unset. Under `customer_pilot`/`production` VLM is not ready even if set. See [`docs/security/BUILD_WITHOUT_EXTERNAL_MODELS_2026.md`](docs/security/BUILD_WITHOUT_EXTERNAL_MODELS_2026.md) |
| `AEROBIM_KIMI_API_KEY` | *(unset)* | Optional Kimi API key (never logged) |
| `AEROBIM_KIMI_CACHE_DIR` | *(unset)* | Optional Kimi response cache directory |
| `AEROBIM_KIMI_CACHE_NAMESPACE` | *(unset)* | Optional Kimi cache namespace |
| `AEROBIM_KIMI_CACHE_PROJECT` | *(unset)* | Optional Kimi cache project key |
| `AEROBIM_KIMI_MODEL` | *(unset)* | Optional Kimi model id |
| `AEROBIM_KIMI_REASONING_EFFORT` | *(unset)* | Optional Kimi reasoning effort knob |
| `AEROBIM_LLM_TIMEOUT_SECONDS` | `120` | Advisory LLM HTTP timeout seconds |
| `AEROBIM_MEP_SCOPE_MEMO_REF` | *(unset)* | Optional memo ref for federated MEP scope provenance |
| `AEROBIM_NORM_RULE_PACK` | *(unset)* | Optional norm rule-pack id/path |
| `AEROBIM_OIDC_AUDIENCE` | *(unset)* | OIDC audience claim required under pilot/production |
| `AEROBIM_OIDC_ISSUER` | *(unset)* | OIDC issuer URL |
| `AEROBIM_OIDC_JWKS_EXTRA_HOSTS` | *(unset)* | Extra allowlisted JWKS hostnames |
| `AEROBIM_OIDC_JWKS_URL` | *(unset)* | OIDC JWKS URL |
| `AEROBIM_OIDC_ROLES_CLAIM` | `roles` | OIDC claim name for roles |
| `AEROBIM_OIDC_TENANT_CLAIM` | `tenant_id` | OIDC claim name for tenant (no `tid`/`org_id` fallback) |
| `AEROBIM_OIDC_BFF_CLIENT_ID` | *(unset)* | Lab-only OIDC BFF public client id; `auth_bff` stays **NOT_IMPLEMENTED** unless lab Phase 3 is fully configured |
| `AEROBIM_OIDC_BFF_AUTHORIZE_URL` | *(unset)* | Lab-only IdP authorize URL draft; not a production login |
| `AEROBIM_OIDC_BFF_REDIRECT_URI_ALLOWLIST` | *(unset)* | Comma-separated exact `redirect_uri` allowlist for lab BFF redirects |
| `AEROBIM_OIDC_BFF_TOKEN_URL` | *(unset)* | Lab-only token endpoint; required for Phase 3; SSRF-gated at boot |
| `AEROBIM_OIDC_BFF_CLIENT_SECRET` | *(unset)* | Confidential BFF client secret (lab); never a production SSO claim |
| `AEROBIM_OIDC_BFF_COOKIE_SECRET` | *(unset)* | HMAC secret for the lab session cookie; unset keeps Phase 3 off |
| `AEROBIM_REDIS_URL` | *(unset in dev)* | Required outside development/test for job records, the reliable ready/processing queue, and shared rate limits. `submit` publishes to Redis; the dedicated `aerobim.worker` executes with at-least-once delivery. Unset on a local launch: packages run in the API process, one at a time, and a restart stops the active check |
| `AEROBIM_VLM_ENABLED` | `false` | Opt-in advisory VLM drawing read; never sets `summary.passed` |

</details>

<!-- AEROBIM_DOCUMENTED_ENV:BEGIN -->
<!-- machine-checked parity list (export_runtime_baseline --check-readme)
AEROBIM_ALLOW_ANONYMOUS_DEV
AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK
AEROBIM_API_BEARER_TOKEN
AEROBIM_API_TENANT_ID
AEROBIM_APP_NAME
AEROBIM_APPLY_PILOT_UPLOAD_CAPS
AEROBIM_BCF_API_BASE_URL
AEROBIM_BCF_API_PROJECT_ID
AEROBIM_BCF_API_TOKEN
AEROBIM_BCF_API_VERSION
AEROBIM_BSI_API_TOKEN
AEROBIM_BSI_VALIDATION_URL
AEROBIM_CLASH_AFFECTS_PASS
AEROBIM_CLASH_MIN_AABB_VOLUME_M3
AEROBIM_CLASH_SKIP_TINY
AEROBIM_CORS_ALLOW_CREDENTIALS
AEROBIM_CORS_ORIGINS
AEROBIM_CROSS_DOC_SEVERITY
AEROBIM_CUSTOMER_PACK_LLM_EGRESS
AEROBIM_CUSTOMER_PACK_LLM_EGRESS_CONSENT_REF
AEROBIM_DB_URL
AEROBIM_DEBUG
AEROBIM_ENV
AEROBIM_GATES_ATTESTED
AEROBIM_HOST
AEROBIM_HTTP_RATE_LIMIT_PER_MINUTE
AEROBIM_HYBRID_PROVIDER_CONFIG
AEROBIM_IFC_PARSE_CACHE_DIR
AEROBIM_KIMI_API_BASE_URL
AEROBIM_KIMI_API_KEY
AEROBIM_KIMI_CACHE_DIR
AEROBIM_KIMI_CACHE_NAMESPACE
AEROBIM_KIMI_CACHE_PROJECT
AEROBIM_KIMI_MODEL
AEROBIM_KIMI_REASONING_EFFORT
AEROBIM_LLM_429_RETRIES
AEROBIM_LLM_ADVISORY_ENABLED
AEROBIM_LLM_ADVISORY_MAX_ISSUES
AEROBIM_LLM_ALLOWED_HOSTS
AEROBIM_LLM_API_KEY
AEROBIM_LLM_AUTH_SCHEME
AEROBIM_LLM_BASE_URL
AEROBIM_LLM_BUDGET_LEDGER
AEROBIM_LLM_BUDGET_TZ
AEROBIM_LLM_DATA_LOGGING_ENABLED
AEROBIM_LLM_FOLDER_ID
AEROBIM_LLM_LOCAL_ENABLED
AEROBIM_LLM_MAX_COMPLETION_TOKENS
AEROBIM_LLM_MAX_CONCURRENT
AEROBIM_LLM_MAX_TOKENS_PER_CALL
AEROBIM_LLM_MAX_TOKENS_PER_DAY
AEROBIM_LLM_MAX_TOKENS_PER_RUN
AEROBIM_LLM_MODEL
AEROBIM_LLM_MODEL_REVISION
AEROBIM_LLM_MODEL_SHA256
AEROBIM_LLM_PROVIDER
AEROBIM_LLM_RESPONSE_FORMAT_MODE
AEROBIM_LLM_SEND_SEED
AEROBIM_LLM_TIMEOUT_SECONDS
AEROBIM_MAX_IFC_BYTES
AEROBIM_MAX_MODEL_BYTES
AEROBIM_MAX_OFFICE_BYTES
AEROBIM_MEP_AABB_FILTER
AEROBIM_MEP_FEDERATED_SCOPE_PATH
AEROBIM_MEP_SCOPE_MEMO_REF
AEROBIM_NORM_RULE_PACK
AEROBIM_OIDC_AUDIENCE
AEROBIM_OIDC_BFF_AUTHORIZE_URL
AEROBIM_OIDC_BFF_CLIENT_ID
AEROBIM_OIDC_BFF_CLIENT_SECRET
AEROBIM_OIDC_BFF_COOKIE_SECRET
AEROBIM_OIDC_BFF_REDIRECT_URI_ALLOWLIST
AEROBIM_OIDC_BFF_TOKEN_URL
AEROBIM_OIDC_ISSUER
AEROBIM_OIDC_JWKS_EXTRA_HOSTS
AEROBIM_OIDC_JWKS_URL
AEROBIM_OIDC_ROLES_CLAIM
AEROBIM_OIDC_TENANT_CLAIM
AEROBIM_PDF_BACKEND
AEROBIM_PORT
AEROBIM_PRIORITY_PROFILE
AEROBIM_REDIS_URL
AEROBIM_REMARK_LOCALE
AEROBIM_REPORT_TTL_DAYS
AEROBIM_REQUIRE_CLASH
AEROBIM_REQUIRE_MEP_SYSTEM_CLASH
AEROBIM_S3_ACCESS_KEY_ID
AEROBIM_S3_BUCKET
AEROBIM_S3_ENDPOINT_URL
AEROBIM_S3_PREFIX
AEROBIM_S3_REGION
AEROBIM_S3_SECRET_ACCESS_KEY
AEROBIM_SIGNOFF_PROFILE
AEROBIM_STORAGE_DIR
AEROBIM_TRUSTED_PROXY_IPS
AEROBIM_VLM_ENABLED
-->
<!-- AEROBIM_DOCUMENTED_ENV:END -->

## Repository

```text
backend/      FastAPI service, deterministic engine, CLI tools, pytest suite
frontend/     Browser review shell (React 19, Vite 8, Three.js, web-ifc, Vitest 5)
site/         Bilingual RU/EN GitHub Pages site (zero external CDN)
samples/      Synthetic IFC, IDS, drawing, rule-pack, and benchmark fixtures
docs/         Architecture ADRs, claim boundaries, reproducibility, standards notes
audit/        RTA Dec 2026 audit report, license manifests, structural evidence JSON
scripts/      Repo hygiene, Node version check, pre-push gate, smoke helpers
```

CI pass counts:

<!-- AEROBIM_RUNTIME_BASELINE:BEGIN -->
<!-- regenerated by: python -m aerobim.tools.export_runtime_baseline -->
tests_passed: backend=4169, frontend=444; commit 3a49d08fb22b; see docs/evidence/runtime-baseline-latest.json · src ~112660 LOC; tests ~74637 LOC; extraction macro_f1=0.8600000000000001 (fixture corpus; not product accuracy)
<!-- AEROBIM_RUNTIME_BASELINE:END -->

## Documentation

| Topic | Link |
|---|---|
| Full doc index | [`docs/README.md`](docs/README.md) |
| Technical overview | [`docs/docs.md`](docs/docs.md) |
| Verdict ownership | [`docs/architecture/ADR-001-verdict-ownership-2026.md`](docs/architecture/ADR-001-verdict-ownership-2026.md) |
| Claim boundary | [`docs/pilot-claim-boundary-2026.md`](docs/pilot-claim-boundary-2026.md) |
| Capability matrix | [`docs/capability-claim-matrix-2026.md`](docs/capability-claim-matrix-2026.md) |
| IFC compatibility | [`docs/ifc-compatibility-matrix.md`](docs/ifc-compatibility-matrix.md) |
| PDF text layer | [`docs/extraction-integrity-2026.md`](docs/extraction-integrity-2026.md) |
| Calculation compare | [`docs/calculation-evidence-boundary-2026.md`](docs/calculation-evidence-boundary-2026.md) |
| Security & RTA audit | [`audit/reports/RTA_AUDIT_2026_12.md`](audit/reports/RTA_AUDIT_2026_12.md) |
| Offline deployment | [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md) |
| Reproducibility | [`docs/REPRODUCIBILITY-2026.md`](docs/REPRODUCIBILITY-2026.md) |
| Frontend shell | [`frontend/README.md`](frontend/README.md) |
| License policy | [`docs/license-policy-2026.md`](docs/license-policy-2026.md) |

## Contributing and security

Read [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md) before opening a pull request. Security reports go through private vulnerability reporting documented in [`.github/SECURITY.md`](.github/SECURITY.md). Questions: [`.github/SUPPORT.md`](.github/SUPPORT.md). Code of conduct: [`.github/CODE_OF_CONDUCT.md`](.github/CODE_OF_CONDUCT.md). Citations: [`CITATION.cff`](CITATION.cff) / [`docs/CITATION.bib`](docs/CITATION.bib).

## License

MIT for code authored in this repository ([`LICENSE`](LICENSE)). Third-party dependencies keep their own licenses: `pypdfium2`, `pdfminer.six`, Pillow, and reportlab are permissive; `IfcOpenShell` and `IfcTester` are `LGPL-3.0-or-later`; `web-ifc` is `MPL-2.0`; optional `PyMuPDF` (`pdf-agpl`) is dual `AGPL-3.0` / commercial and stays outside the runtime lockfile and Docker image. See [`audit/dependency_license_inventory.json`](audit/dependency_license_inventory.json) and [`docs/license-policy-2026.md`](docs/license-policy-2026.md).
