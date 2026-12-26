## Summary

Briefly describe what changed and why.

## Verification

Check the boxes you actually ran locally (leave unchecked if not applicable):

- [ ] Backend: `ruff format --check src tests scripts`, `ruff check src tests scripts`, `mypy src/aerobim --strict --ignore-missing-imports`, `pytest tests -q`
- [ ] Repo checks: `scripts/check_node_versions.py`, `scripts/check_repo_hygiene.py`, `check_markdown_links --root ..`, `export_runtime_baseline --check-readme --skip-artifact-drift`, `scripts/verify_ruff_s_band_inventory.py`, `scripts/verify_no_private_tracked_paths.py`
- [ ] Frontend (if touched): `npm run lint`, `npm test -- --run`, `npm run build`

## Invariants

- [ ] No LLM/VLM/OCR output writes `summary.passed` or weakens fail-closed behavior (`OFF == ON`).
- [ ] Missing evidence, skipped engines, or unverified checks never turn into `PASS`.
- [ ] No proprietary CAD/BIM binaries, private data, secrets, or bot `Co-authored-by` trailers were added.
- [ ] Documentation does not claim fixture numbers as real-world accuracy.
