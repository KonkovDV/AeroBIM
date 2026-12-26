"""Verify an exported AeroBIM evidence bundle (tamper-evident, fail-closed).

SLSA-style separation of duties: the exporter writes ``output_file_sha256``;
this independent verifier **recomputes** every digest and cross-checks the
manifest against the hashed artifacts so a bundle cannot silently drift into
dual truth (edited findings.json, flipped PASS in report.html — RTATOM-G04
class). Claim boundary: tamper-evidence within the bundle, not cryptographic
authenticity — there is no signature; fixture packs still prove Shared-gate
honesty only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from aerobim.domain.in_toto_attestation import verify_in_toto_evidence_statement


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path.name}: unreadable JSON: {exc}")
        return None
    if not isinstance(payload, dict):
        errors.append(f"{path.name}: expected JSON object")
        return None
    return payload


def _safe_bundle_child(bundle_dir: Path, name: str) -> Path | None:
    from aerobim.core.security.path_jail import PathJailError, reject_symlinks

    cleaned = str(name)
    if not cleaned or "\x00" in cleaned or "\\" in cleaned or cleaned.startswith("/"):
        return None
    base = bundle_dir.resolve()
    try:
        candidate = (base / cleaned).resolve()
        candidate.relative_to(base)
        reject_symlinks(base / cleaned, base=base)
    except (PathJailError, ValueError, OSError):
        return None
    return candidate


def verify_evidence_bundle(bundle_dir: Path) -> dict[str, Any]:
    """Verify bundle integrity + manifest/artifact consistency.

    ``ok`` only when every declared artifact exists, every declared digest
    recomputes, no unlisted files are present, and cross-checks hold.
    """

    errors: list[str] = []
    bundle_root = bundle_dir.resolve()
    manifest_path = bundle_root / "manifest.json"
    if not manifest_path.is_file():
        return {
            "artifact_type": "aerobim_evidence_bundle_verification",
            "schema_version": "1.0.0",
            "ok": False,
            "verification": "failed",
            "errors": ["manifest.json missing"],
            "bundle_dir": str(bundle_dir),
        }

    manifest = _load_json(manifest_path, errors)
    hashes_checked = 0
    if manifest is not None:
        if manifest.get("artifact_type") != "aerobim_evidence_bundle":
            errors.append(f"unexpected artifact_type: {manifest.get('artifact_type')!r}")

        artifacts = manifest.get("artifacts")
        declared_names = [str(name) for name in artifacts] if isinstance(artifacts, dict) else []
        if not declared_names:
            errors.append("manifest.artifacts missing or empty")
        for name in declared_names:
            target = _safe_bundle_child(bundle_root, name)
            if target is None:
                errors.append(f"unsafe declared artifact path: {name!r}")
                continue
            if not target.is_file():
                errors.append(f"declared artifact missing: {name}")

        output_hashes = manifest.get("output_file_sha256")
        if not isinstance(output_hashes, dict) or not output_hashes:
            errors.append("manifest.output_file_sha256 missing or empty")
            output_hashes = {}
        # Every declared artifact except the manifest itself must be hashed.
        for name in declared_names:
            if name != "manifest.json" and name not in output_hashes:
                errors.append(f"artifact has no digest entry: {name}")
        for name, declared in output_hashes.items():
            target = _safe_bundle_child(bundle_root, str(name))
            if target is None:
                errors.append(f"unsafe digest path: {name!r}")
                continue
            if not target.is_file():
                errors.append(f"digest entry for absent file: {name}")
                continue
            recomputed = _sha256_file(target)
            hashes_checked += 1
            if recomputed != str(declared).strip().lower():
                errors.append(f"digest mismatch: {name}")

        allowed_files = {"manifest.json", *declared_names, *(str(k) for k in output_hashes)}
        for child in sorted(bundle_root.iterdir()):
            if child.name not in allowed_files:
                errors.append(f"unlisted file in bundle directory: {child.name}")

        # Dual-truth cross-checks against the hashed artifacts (RTATOM-G04 class).
        report = None
        report_path = bundle_root / "report.json"
        if report_path.is_file():
            report = _load_json(report_path, errors)
        if report is not None:
            summary = report.get("summary") or {}
            if bool(summary.get("passed")) != bool(manifest.get("summary_passed_ambient")):
                errors.append("report.json summary.passed != manifest.summary_passed_ambient")
            if int(summary.get("issue_count") or 0) != int(manifest.get("issue_count") or 0):
                errors.append("report.json issue_count != manifest.issue_count")

        findings_path = bundle_root / "findings.json"
        if findings_path.is_file():
            try:
                findings = json.loads(findings_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                findings = None
                errors.append(f"findings.json: unreadable JSON: {exc}")
            if isinstance(findings, list) and len(findings) != int(
                manifest.get("issue_count") or 0
            ):
                errors.append("findings.json length != manifest.issue_count")

        html_path = bundle_root / "report.html"
        if html_path.is_file():
            html_text = html_path.read_text(encoding="utf-8")
            expected = (
                "summary.passed=PASSED"
                if manifest.get("summary_passed")
                else ("summary.passed=FAILED")
            )
            if expected not in html_text:
                errors.append(
                    "report.html Shared-gate status does not match manifest.summary_passed"
                )

        run_manifest_path = bundle_root / "run_manifest.json"
        if run_manifest_path.is_file():
            run_manifest = _load_json(run_manifest_path, errors)
            if run_manifest is not None:
                declared_hash = str(manifest.get("reproducibility_hash") or "")
                actual_hash = str(run_manifest.get("reproducibility_hash") or "")
                if declared_hash != actual_hash:
                    errors.append("reproducibility_hash differs between manifest and run_manifest")

        chain_path = bundle_root / "package_source_hash_chain.json"
        if chain_path.is_file():
            chain_doc = _load_json(chain_path, errors)
            if chain_doc is not None:
                declared_chain = (manifest.get("package_source_hash_chain") or {}).get(
                    "chain_sha256"
                )
                if declared_chain and str(chain_doc.get("chain_sha256") or "") != str(
                    declared_chain
                ):
                    errors.append(
                        "package_source_hash_chain.json chain_sha256 differs from manifest"
                    )

        sarif_path = bundle_root / "findings.sarif.json"
        if sarif_path.is_file():
            sarif_doc = _load_json(sarif_path, errors)
            if sarif_doc is not None:
                if sarif_doc.get("version") != "2.1.0":
                    errors.append(
                        f"findings.sarif.json unexpected version: {sarif_doc.get('version')!r}"
                    )
                runs = sarif_doc.get("runs")
                run_props: dict[str, Any] = {}
                if isinstance(runs, list) and runs and isinstance(runs[0], dict):
                    invocations = runs[0].get("invocations")
                    if (
                        isinstance(invocations, list)
                        and invocations
                        and isinstance(invocations[0], dict)
                    ):
                        props = invocations[0].get("properties")
                        if isinstance(props, dict):
                            run_props = props
                if str(run_props.get("reproducibility_hash") or "") != str(
                    manifest.get("reproducibility_hash") or ""
                ):
                    errors.append("findings.sarif.json reproducibility_hash differs from manifest")
                report_outcome = (
                    (report.get("summary") or {}).get("outcome")
                    if isinstance(report, dict)
                    else None
                )
                if (
                    "summary_outcome" in run_props
                    and report_outcome
                    and str(run_props.get("summary_outcome") or "") != str(report_outcome)
                ):
                    errors.append("findings.sarif.json summary_outcome differs from report.json")

    in_toto_verified = False
    intoto_path = bundle_root / "attestation.intoto.json"
    declared_intoto = (
        isinstance(manifest, dict)
        and isinstance(manifest.get("artifacts"), dict)
        and "attestation.intoto.json" in manifest["artifacts"]
    )
    if intoto_path.is_file() or declared_intoto:
        intoto_doc = _load_json(intoto_path, errors)
        if intoto_doc is not None and manifest is not None:
            ok_intoto, intoto_errors = verify_in_toto_evidence_statement(
                intoto_doc,
                bundle_dir=bundle_root,
                expected_reproducibility_hash=str(manifest.get("reproducibility_hash") or ""),
                expected_derived_outcome=str(manifest.get("derived_outcome") or ""),
            )
            in_toto_verified = ok_intoto
            errors.extend(intoto_errors)
            subjects = intoto_doc.get("subject")
            subject_names = {
                str(item.get("name") or "")
                for item in (subjects if isinstance(subjects, list) else [])
                if isinstance(item, dict)
            }
            expected_subjects = {
                str(name)
                for name in (manifest.get("output_file_sha256") or {})
                if str(name) != "attestation.intoto.json"
            }
            missing_subjects = sorted(expected_subjects - subject_names)
            if missing_subjects:
                in_toto_verified = False
                errors.append(f"in-toto attestation omits hashed bundle files: {missing_subjects}")

    return {
        "artifact_type": "aerobim_evidence_bundle_verification",
        "schema_version": "1.0.0",
        "ok": not errors,
        "verification": "passed" if not errors else "failed",
        "hashes_checked": hashes_checked,
        "in_toto_verified": in_toto_verified,
        "errors": errors,
        "bundle_dir": str(bundle_dir),
        "claim_boundary": (
            "tamper-evidence within the bundle only; no signature — "
            "fixture packs prove Shared-gate honesty, not customer claims"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="Bundle directory")
    args = parser.parse_args(argv)
    result = verify_evidence_bundle(args.bundle.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        print("\nEvidence bundle verification FAILED.", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
