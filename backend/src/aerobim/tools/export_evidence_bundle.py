"""Export a reproducible evidence bundle for a project-package benchmark pack.

Claim boundary: fixture packs prove Shared-gate honesty and provenance, not
customer accuracy, CDE import, or ≤30 min customer SLA.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import subprocess
from dataclasses import asdict, is_dataclass, replace
from datetime import UTC, datetime
from enum import Enum
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter
from typing import Any

from aerobim.application.services.capability_policy import (
    build_signoff_policy,
    normalize_signoff_profile,
)
from aerobim.application.services.package_outcome import compute_package_outcome
from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.check_coverage import (
    COVERAGE_ALGORITHM_VERSION,
    coverage_from_report,
    derive_report_scope,
)
from aerobim.domain.in_toto_attestation import build_in_toto_evidence_statement
from aerobim.domain.package_outcome import (
    PackageOutcome,
    strictest_outcome,
    summary_passed_from_outcome,
)
from aerobim.domain.package_source_integrity import build_package_source_hash_chain
from aerobim.domain.run_manifest import build_run_manifest
from aerobim.domain.sarif_export import render_sarif_json
from aerobim.presentation.http.verdict_headline import summary_headline
from aerobim.tools._cli_base import bootstrap_container
from aerobim.tools.benchmark_project_package import load_benchmark_pack, repo_root

_SCHEMA_VERSION = "1.1.0"
_FORBIDDEN = (
    "customer accuracy >90%",
    "customer SLA <=30 min",
    "CDE BCF import proven",
    "MEP system clash delivered",
    "native DWG ready",
    "independent calculation correctness",
)


def _write_utf8_lf(path: Path, text: str) -> None:
    """Write UTF-8 with LF so bundle digests match Linux CI (eol=lf)."""
    path.write_text(text, encoding="utf-8", newline="\n")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return _json_safe(asdict(value))
    return str(value)


def _collect_source_paths(pack_path: Path, repo: Path) -> list[Path]:
    payload = json.loads(pack_path.read_text(encoding="utf-8"))
    request = payload.get("request") or {}
    paths: list[Path] = [pack_path]
    for key in (
        "ifc_path",
        "requirement_path",
        "ids_path",
        "technical_spec_path",
        "calculation_path",
        "pd_section_path",
        "rd_section_path",
        "reinforcement_report_path",
        "signature_envelope_path",
        "package_inventory_path",
    ):
        raw = request.get(key)
        if raw:
            paths.append((repo / str(raw)).resolve())
    for list_key in ("document_paths", "norm_rule_pack_paths"):
        raw_list = request.get(list_key) or []
        if isinstance(raw_list, list):
            for entry in raw_list:
                if entry:
                    paths.append((repo / str(entry)).resolve())
    drawings = request.get("drawings") or []
    if isinstance(drawings, list):
        for item in drawings:
            if isinstance(item, dict) and item.get("path"):
                paths.append((repo / str(item["path"])).resolve())
    return paths


def _capability_coverage(report: Any) -> dict[str, Any]:
    caps = getattr(report, "capabilities", None)
    if caps is None:
        return {"present": False, "fields": {}}
    data = _json_safe(asdict(caps))
    fields: dict[str, Any] = {}
    if isinstance(data, dict):
        for name, status in data.items():
            if isinstance(status, dict) and "status" in status:
                fields[name] = status
            elif status is not None:
                fields[name] = status
    return {"present": True, "fields": fields}


def _derived_outcome(
    report: Any,
    coverage: dict[str, Any],
    *,
    passed: bool | None = None,
) -> str:
    summary_outcome = getattr(getattr(report, "summary", None), "outcome", None)
    if summary_outcome is not None:
        raw = getattr(summary_outcome, "value", summary_outcome)
        try:
            return PackageOutcome(str(raw).strip().lower()).name
        except ValueError:
            pass

    effective_passed = (
        bool(passed) if passed is not None else bool(getattr(report.summary, "passed", False))
    )
    if effective_passed:
        return "PASS"
    fields = coverage.get("fields") or {}
    blocking_non_ok = False
    for status in fields.values():
        if not isinstance(status, dict):
            continue
        state = str(status.get("status") or "").lower()
        if state in {"failed", "skipped", "missing", "not_verified", "not_implemented"}:
            blocking_non_ok = True
            break
    if blocking_non_ok and int(getattr(report.summary, "error_count", 0) or 0) == 0:
        return "BLOCKED"
    return "FAILED"


def _resolve_code_version(repo: Path) -> dict[str, str]:
    package_version = "unknown"
    try:
        package_version = version("aerobim-backend")
    except PackageNotFoundError:
        package_version = "0.1.0-dev"
    git_sha = ""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if completed.returncode == 0:
            git_sha = completed.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        git_sha = ""
    label = f"aerobim-backend@{package_version}"
    if git_sha:
        label = f"{label}+{git_sha}"
    return {"label": label, "package_version": package_version, "git_sha": git_sha}


def _render_bundle_html(
    *,
    report: Any,
    pack_id: str,
    derived: str,
    coverage: dict[str, Any],
    code_version: str,
    enforced_passed: bool,
) -> str:
    esc = html.escape
    status = "PASSED" if enforced_passed else "FAILED"
    # The colour follows the outcome, as in the report headline: a package that
    # waits for a person is not painted as a failure.
    _label, headline_class = summary_headline({"outcome": derived, "passed": enforced_passed})
    rows: list[str] = []
    for issue in list(report.issues)[:200]:
        rows.append(
            "<tr>"
            f"<td>{esc(str(getattr(issue, 'severity', '')))}</td>"
            f"<td>{esc(str(getattr(issue, 'rule_id', '')))}</td>"
            f"<td>{esc(str(getattr(issue, 'category', '')))}</td>"
            f"<td>{esc(str(getattr(issue, 'message', '')))}</td>"
            "</tr>"
        )
    if not rows:
        rows.append("<tr><td colspan='4'>No findings</td></tr>")
    cap_rows: list[str] = []
    fields = coverage.get("fields") or {}
    if isinstance(fields, dict):
        for name, status_obj in sorted(fields.items()):
            if isinstance(status_obj, dict):
                state = str(status_obj.get("status") or "")
                reason = str(status_obj.get("reason") or "")
            else:
                state = str(status_obj)
                reason = ""
            cap_rows.append(
                f"<tr><td>{esc(name)}</td><td>{esc(state)}</td><td>{esc(reason)}</td></tr>"
            )
    if not cap_rows:
        cap_rows.append("<tr><td colspan='3'>No capability fields</td></tr>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>AeroBIM evidence — {esc(pack_id)}</title>
<style>
body {{ font-family: Segoe UI, sans-serif; margin: 1.5rem; color: #1a1a1a; }}
.pass {{ color: #0a7a32; }} .fail {{ color: #b00020; }} .review-required {{ color: #664d03; }}
table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
th, td {{ border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; vertical-align: top; }}
th {{ background: #f4f4f4; }}
small {{ color: #555; }}
</style></head><body>
<h1>AeroBIM evidence bundle</h1>
<p><small>code: {esc(code_version)} · Shared-gate only (ADR-001)</small></p>
<p>Pack: <code>{esc(pack_id)}</code> · Report: <code>{esc(report.report_id)}</code></p>
<p class="{headline_class}">
  summary.passed={status} · derived_outcome={esc(derived)} ·
  errors={report.summary.error_count} warnings={report.summary.warning_count}
  issues={report.summary.issue_count}
</p>
<h2>Capability coverage</h2>
<table><thead><tr><th>Capability</th><th>Status</th><th>Reason</th></tr></thead>
<tbody>{"".join(cap_rows)}</tbody></table>
<h2>Findings (first 200)</h2>
<table><thead><tr><th>Severity</th><th>Rule</th><th>Category</th><th>Message</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
</body></html>
"""


def _write_logs_snippet(
    *,
    output_dir: Path,
    pack_id: str,
    report: Any,
    derived: str,
    elapsed_ms: float,
    code_version: str,
    enforced_passed: bool,
) -> None:
    lines = [
        f"generated_at={datetime.now(UTC).isoformat()}",
        f"code_version={code_version}",
        f"pack_id={pack_id}",
        f"report_id={report.report_id}",
        f"summary_passed={bool(enforced_passed)}",
        f"summary_passed_ambient={bool(report.summary.passed)}",
        f"derived_outcome={derived}",
        f"issue_count={report.summary.issue_count}",
        f"error_count={report.summary.error_count}",
        f"warning_count={report.summary.warning_count}",
        f"analyze_elapsed_ms={elapsed_ms}",
        "claim_boundary=summary.passed is Shared-gate (ADR-001), not Shared→Published",
    ]
    caps = getattr(report, "capabilities", None)
    if caps is not None:
        for name in (
            "clash",
            "ids",
            "ifc_validation",
            "raster",
            "dwg_dxf",
            "mep_system_clash",
            "calculation_match",
            "quantity",
        ):
            status = getattr(caps, name, None)
            if status is None:
                continue
            state = getattr(status, "status", status)
            state_value = getattr(state, "value", state)
            reason = getattr(status, "reason", None) or ""
            lines.append(f"capability.{name}={state_value}" + (f" ({reason})" if reason else ""))
    _write_utf8_lf(output_dir / "logs_snippet.txt", "\n".join(lines) + "\n")


def export_evidence_bundle(
    *,
    pack_path: Path,
    output_dir: Path,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    repo = repo_root().resolve()
    pack_path = pack_path.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    source_files: list[dict[str, str]] = []
    missing_sources: list[str] = []
    for path in _collect_source_paths(pack_path, repo):
        if not path.is_file():
            rel = str(path.relative_to(repo)) if path.is_relative_to(repo) else str(path)
            source_files.append({"path": rel, "sha256": "", "status": "missing"})
            missing_sources.append(rel)
            continue
        rel = str(path.relative_to(repo)) if path.is_relative_to(repo) else str(path)
        source_files.append({"path": rel, "sha256": _sha256_file(path), "status": "ok"})
    if missing_sources:
        raise FileNotFoundError(
            "Evidence bundle refuses missing pack inputs: " + ", ".join(missing_sources)
        )

    benchmark_pack = load_benchmark_pack(pack_path, repo_root_path=repo)
    present_paths = [path for path in _collect_source_paths(pack_path, repo) if path.is_file()]
    source_hash_chain = build_package_source_hash_chain(
        root=repo,
        paths=present_paths,
        package_id=benchmark_pack.pack_id,
    )

    settings = Settings.from_env()
    if storage_dir is not None:
        settings = replace(settings, storage_dir=storage_dir.resolve())
    container = bootstrap_container(settings)
    analyze = container.resolve(Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE)

    request = replace(
        benchmark_pack.request,
        request_id=f"evidence-bundle-{benchmark_pack.pack_id}",
    )
    started = perf_counter()
    report = analyze.execute(request)
    elapsed_ms = round((perf_counter() - started) * 1000.0, 3)

    coverage = _capability_coverage(report)
    ambient_profile = normalize_signoff_profile(settings.signoff_profile)
    # RT C13: evidence-bundle PASS claims always evaluate under production policy.
    enforced_profile = "production"
    enforced_policy = build_signoff_policy(profile=enforced_profile)
    # RTA-14: the enforced reading goes through the one outcome function and can
    # only tighten the stored one. A capability-only boolean here used to read a
    # REVIEW_REQUIRED or intake-blocked package as passed.
    enforced_outcome = strictest_outcome(
        report.summary.outcome or PackageOutcome.BLOCKED,
        compute_package_outcome(
            error_count=int(report.summary.error_count),
            warning_count=int(report.summary.warning_count),
            capabilities=report.capabilities,
            intake_blocked=False,
            policy=enforced_policy,
        ),
    )
    enforced_passed = summary_passed_from_outcome(enforced_outcome)
    derived = _derived_outcome(
        replace(report, summary=replace(report.summary, outcome=enforced_outcome)),
        coverage,
        passed=enforced_passed,
    )
    code_meta = _resolve_code_version(repo)
    report_payload = _json_safe(asdict(report))
    if isinstance(report_payload, dict):
        report_payload["ifc_path"] = str(report.ifc_path)

    findings = _json_safe(list(report.issues))
    timings = {
        "analyze_elapsed_ms": elapsed_ms,
        # Pilot KPI «время до первого замечания»: the analyze pipeline is
        # batch-synchronous (no streaming), so findings become reviewable at
        # report completion — first-finding time equals full analyze time by
        # construction; null when the run produced no findings at all.
        "time_to_first_finding_ms": (elapsed_ms if report.summary.issue_count > 0 else None),
        "time_to_first_finding_semantics": (
            "batch pipeline: equals analyze_elapsed_ms when issue_count > 0; "
            "null when no findings; not a streaming-latency claim"
        ),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    runtime_settings = {
        "environment": settings.environment,
        "signoff_profile": settings.signoff_profile,
        "signoff_profile_ambient": ambient_profile,
        "signoff_profile_enforced": enforced_profile,
        "require_clash": settings.require_clash,
        "require_bsi_schema": settings.require_bsi_schema,
        "require_mep_system_clash": settings.require_mep_system_clash,
        "allow_anonymous_dev": settings.allow_anonymous_dev,
    }
    artifacts = {
        "manifest.json": True,
        "report.json": True,
        "findings.json": True,
        "findings.sarif.json": True,
        "attestation.intoto.json": True,
        "capability_coverage.json": True,
        "timings.json": True,
        "report.html": True,
        "logs_snippet.txt": True,
        "run_manifest.json": True,
        "check_coverage.json": True,
        "package_source_hash_chain.json": True,
        "README.md": True,
    }
    package_sha = next(
        (item["sha256"] for item in source_files if item.get("path", "").endswith(".ifc")),
        None,
    )
    run_manifest = build_run_manifest(
        report,
        request_id=request.request_id,
        pack_id=benchmark_pack.pack_id,
        package_sha256=package_sha,
        code_version=code_meta["label"],
        # The IFC alone left drawings, IDS and specs out of the hash (RTA-06).
        sources_sha256=source_hash_chain.get("chain_sha256"),
    )
    coverage_map = coverage_from_report(report, scope=derive_report_scope(report))
    report_content_sha256 = hashlib.sha256(
        json.dumps(report_payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    check_coverage_snapshot = {
        "artifact": "check-coverage-snapshot",
        "note": (
            "Frozen per-source check-coverage map at bundle creation. Verdict-neutral "
            "(ADR-001): 'no findings' != 'not checked'. algorithm_version + report "
            "binding keep the snapshot reproducible even if the coverage derivation "
            "later changes."
        ),
        "algorithm_version": COVERAGE_ALGORITHM_VERSION,
        "report_id": report.report_id,
        "reproducibility_hash": run_manifest.reproducibility_hash,
        "report_content_sha256": report_content_sha256,
        "coverage": coverage_map.to_dict(report=report),
    }
    manifest = {
        "artifact_type": "aerobim_evidence_bundle",
        "schema_version": _SCHEMA_VERSION,
        "pack_id": benchmark_pack.pack_id,
        "pack_version": benchmark_pack.pack_version,
        "pack_path": str(pack_path.relative_to(repo))
        if pack_path.is_relative_to(repo)
        else str(pack_path),
        "report_id": report.report_id,
        "summary_passed": bool(enforced_passed),
        "summary_passed_ambient": bool(report.summary.passed),
        "summary_passed_enforced": bool(enforced_passed),
        "signoff_profile_ambient": ambient_profile,
        "signoff_profile_enforced": enforced_profile,
        "derived_outcome": derived,
        "issue_count": report.summary.issue_count,
        "error_count": report.summary.error_count,
        "warning_count": report.summary.warning_count,
        "source_files": source_files,
        "package_source_hash_chain": {
            "chain_sha256": source_hash_chain.get("chain_sha256"),
            "entry_count": source_hash_chain.get("entry_count"),
            "status": source_hash_chain.get("status"),
            "claim_boundary": source_hash_chain.get("claim_boundary"),
        },
        "runtime_settings": runtime_settings,
        "forbidden_claims": list(_FORBIDDEN),
        "claim_boundary": (
            "summary.passed is Shared-gate technical status (ADR-001), "
            "not Shared→Published / contractual fitness. "
            "Bundle PASS claims are evaluated under production sign-off policy."
        ),
        "timings": timings,
        "code_version": code_meta["label"],
        "package_version": code_meta["package_version"],
        "git_sha": code_meta["git_sha"],
        "reproducibility_hash": run_manifest.reproducibility_hash,
        "run_manifest": run_manifest.as_dict(),
        "artifacts": artifacts,
    }

    _write_utf8_lf(
        output_dir / "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "report.json",
        json.dumps(report_payload, indent=2, ensure_ascii=False, default=str) + "\n",
    )
    _write_utf8_lf(
        output_dir / "findings.json",
        json.dumps(findings, indent=2, ensure_ascii=False, default=str) + "\n",
    )
    _write_utf8_lf(
        output_dir / "findings.sarif.json",
        render_sarif_json(
            report,
            tool_version=code_meta["package_version"],
            reproducibility_hash=run_manifest.reproducibility_hash,
        ),
    )
    _write_utf8_lf(
        output_dir / "capability_coverage.json",
        json.dumps(coverage, indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "timings.json",
        json.dumps(timings, indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "run_manifest.json",
        json.dumps(run_manifest.as_dict(), indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "check_coverage.json",
        json.dumps(check_coverage_snapshot, indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "package_source_hash_chain.json",
        json.dumps(source_hash_chain, indent=2, ensure_ascii=False) + "\n",
    )
    _write_utf8_lf(
        output_dir / "report.html",
        _render_bundle_html(
            report=report,
            pack_id=benchmark_pack.pack_id,
            derived=derived,
            coverage=coverage,
            code_version=code_meta["label"],
            enforced_passed=bool(enforced_passed),
        ),
    )
    _write_logs_snippet(
        output_dir=output_dir,
        pack_id=benchmark_pack.pack_id,
        report=report,
        derived=derived,
        elapsed_ms=elapsed_ms,
        code_version=code_meta["label"],
        enforced_passed=bool(enforced_passed),
    )

    readme = f"""# AeroBIM evidence bundle

Pack: `{manifest["pack_path"]}`  
Report: `{report.report_id}`  
`summary.passed` (Shared-gate): `{manifest["summary_passed"]}`  
Derived outcome (docs mapping): `{derived}`  
Code: `{code_meta["label"]}`

## Artifacts

- `manifest.json` — pack identity, hashes, Shared-gate + derived outcome
- `attestation.intoto.json` — unsigned in-toto Statement v1 digest receipt
- `package_source_hash_chain.json` — read-only SHA-256 chain of pack sources (RT-021; not УКЭП)
- `report.json` / `findings.json` / `findings.sarif.json` / `capability_coverage.json`
- `report.html` — offline review surface
- `timings.json` / `logs_snippet.txt`
- `README.md` — this file

## Reproduce

```bash
cd backend
python -m aerobim.tools.export_evidence_bundle \\
  --pack {manifest["pack_path"]} \\
  --output {output_dir}
```

## Claim boundary

- Fixture / synthetic packs ≠ customer accuracy or the appointing party SLA.
- BCF structural export is separate; CDE import is NOT_VERIFIED until Tier-2 evidence.
- Forbidden: {", ".join(_FORBIDDEN)}.
"""
    _write_utf8_lf(output_dir / "README.md", readme)

    subject_pairs = [
        (name, _sha256_file(output_dir / name))
        for name in sorted(artifacts)
        if name not in {"manifest.json", "attestation.intoto.json"}
        and (output_dir / name).is_file()
    ]
    capability_statuses = {
        name: str(val.get("status") or "") if isinstance(val, dict) else str(val)
        for name, val in (coverage.get("fields") or {}).items()
    }
    intoto_statement = build_in_toto_evidence_statement(
        subjects=subject_pairs,
        report_id=report.report_id,
        pack_id=benchmark_pack.pack_id,
        code_version=code_meta["label"],
        reproducibility_hash=run_manifest.reproducibility_hash,
        summary_passed=bool(enforced_passed),
        derived_outcome=derived,
        sources_chain_sha256=source_hash_chain.get("chain_sha256"),
        capability_statuses=capability_statuses,
        claim_boundary=str(manifest["claim_boundary"]),
        generated_at=str(timings["generated_at"]),
    )
    _write_utf8_lf(
        output_dir / "attestation.intoto.json",
        json.dumps(intoto_statement, indent=2, ensure_ascii=False) + "\n",
    )

    output_hashes: dict[str, str] = {}
    for name in artifacts:
        path = output_dir / name
        if path.is_file() and name != "manifest.json":
            output_hashes[name] = _sha256_file(path)
    manifest["output_file_sha256"] = output_hashes
    # Re-write manifest with output hashes (manifest hash intentionally omitted).
    _write_utf8_lf(
        output_dir / "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Export reproducible evidence bundle for a project-package pack "
            "(fixture honesty; not customer claims)."
        )
    )
    parser.add_argument(
        "--pack",
        type=Path,
        default=repo_root() / "samples" / "benchmarks" / "project-package-demo.json",
        help="Benchmark pack JSON (repo-relative paths)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output directory for the evidence bundle",
    )
    parser.add_argument(
        "--storage-dir",
        type=Path,
        default=None,
        help="Optional isolated storage directory",
    )
    args = parser.parse_args()
    manifest = export_evidence_bundle(
        pack_path=args.pack,
        output_dir=args.output,
        storage_dir=args.storage_dir,
    )
    payload = json.dumps({"ok": True, "manifest": manifest}, indent=2, ensure_ascii=False)
    try:
        print(payload)
    except UnicodeEncodeError:
        # Windows consoles often use cp1251/cp866; ASCII-escape keeps the CLI usable.
        print(json.dumps({"ok": True, "manifest": manifest}, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
