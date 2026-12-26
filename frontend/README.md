# Frontend review shell

[Project README (EN)](../README.md) · [Документация (RU)](../README.ru.md)

This browser shell is the reviewer's desk: the IFC model, the PDF sheet, the finding card, and the HITL decision log ([ADR-001](../docs/architecture/ADR-001-verdict-ownership-2026.md)). The UI never writes `summary.passed` or `summary.outcome`.

If you want the headless check without a browser, run `python -m aerobim.tools.run_demo_ifc_acceptance_gate` (or `aerobim-demo`) from `backend/`.

## Eight screens

The information architecture lives in `src/lib/workplace-screens.ts`.

| Screen | Purpose |
|---|---|
| Projects | List of saved reports; selecting one opens the three-pane workspace |
| Upload | Dropzone with progress and cancellation; RVT, NWD, DWG, and LIRA files are rejected before upload |
| Run | Job status polled from `jobs/{job_id}` |
| Expert | Findings list, IFC/drawing/clash evidence deck, and remark card on one screen |
| Remark | Editable wording, norm clause, storey/axis, saved into `review-events` |
| Export | HTML, JSON, BCF 2.1/3.0, and a PDF coverage draft |
| Diff | Delta of findings between two saved reports |
| User | Capability map, open acceptance conditions, and review metrics |

In a Vite dev build, **«Загрузить демонстрационный комплект»** triggers `POST /v1/demo/seed-fixture` and opens the workspace directly with BCF export available on the same strip. Filter presets persist in `localStorage` or travel as JSON files.

## Stack

React 19, TypeScript, Vite 8, Three.js, web-ifc, Vitest 5, and Playwright for the optional browser smoke scripts. Visible Russian copy lives under `src/lib/i18n/` and is checked by `scripts/lint-ui-strings.mjs`.

Current CI-attested test counts live in [`docs/evidence/runtime-baseline-latest.json`](../docs/evidence/runtime-baseline-latest.json).

## Run locally

Node 22.22.2+ is required (`engines` in `package.json`, `engine-strict=true` in `.npmrc`, pinned in `../.nvmrc`).

One command starts both API (`http://127.0.0.1:8080`) and Vite (`http://127.0.0.1:5173`):

```bash
python scripts/run_review_shell.py
```

Shortcuts from the repository root:

- Linux / macOS: `./start.sh`
- Windows PowerShell: `.\start.bat` (keep the `.\` prefix; bare `start` invokes `Start-Process`)
- Windows CMD / Explorer: `start.bat`
- Backend venv active: `python -m aerobim.tools.run_review_stand`
- This directory: `npm start`

`Ctrl+C` stops both processes. Storage stays isolated under `.local/review-stand/`. If you moved this directory outside the repository clone, set `AEROBIM_BACKEND_DIR` and `AEROBIM_FRONTEND_DIR`.

Vite-only workflow (with the API already running):

```bash
npm ci
npm run lint
npm test
npm run dev
```

Override the API URL via `VITE_AEROBIM_API_BASE_URL=http://127.0.0.1:8080`.

## Browser smoke checks

With the backend running and a smoke report seeded:

```bash
python -m aerobim.tools.run_live_review_smoke
```

Or run the Playwright scripts directly against a live Vite dev server (after `npx playwright install chromium`):

- `npm run smoke:browser` — export links, overlay presence, preset JSON exchange, clash focus
- `npm run smoke:decision` — remark edit to `accepted`, draft-vs-confirmed exports, loopback-only traffic, 1366×768 and 1280×800 viewports, print stylesheet
- `npm run smoke:demo` — clicks «Загрузить демонстрационный комплект» and follows `POST /v1/demo/seed-fixture`

Artifacts are written under gitignored `frontend/artifacts/`. Do not pin `PLAYWRIGHT_BROWSERS_PATH` to a temporary directory.

## Scale limits

The browser IFC viewer accepts models up to **256 MiB** (`web-ifc` WASM cap). The disk-backed worker profile supports larger models up to **1.5 GB** through RocksDB. Viewing limits never alter the server verdict.

Scope boundaries and non-claims are documented in [`docs/pilot-claim-boundary-2026.md`](../docs/pilot-claim-boundary-2026.md).
