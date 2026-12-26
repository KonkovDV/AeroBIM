"""Export RELEASE_ATTESTATION.json: one machine-readable binding of commit, tree,
locks, Claims Lock, SBOM and baseline (external red-team P0: several competing
SSOTs make 'updated on date X' unprovable as a release fact).

Stdlib + git only. The attestation is generated per release/CI run and is NOT
committed (a committed one goes stale on the next commit by construction).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from aerobim.domain.release_agreement_gate import (
    evaluate_release_agreement_gate,
)

_REPO_ROOT = Path(__file__).resolve().parents[3].parent

_TRACKED = {
    "claim_boundary_sha256": "docs/pilot-claim-boundary-2026.md",
    "dependency_lock_sha256": "backend/requirements-lock.txt",
    "dev_lock_sha256": "backend/requirements-dev-lock.txt",
    "sbom_sha256": "docs/evidence/sbom-backend-latest.json",
    "runtime_baseline_sha256": "docs/evidence/runtime-baseline-latest.json",
    "license_inventory_sha256": "audit/dependency_license_inventory.json",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=_REPO_ROOT, capture_output=True, text=True, timeout=10, check=False
    )
    return completed.stdout.strip() if completed.returncode == 0 else ""


def build_attestation(
    *,
    docker_digest: str | None = None,
    test_run_id: str | None = None,
    agreement_report_path: Path | None = None,
) -> dict[str, object]:
    """Bind the evidence set to one commit. Pipeline fields (docker_digest,
    test_run_id) are pure inputs -- the library never reads the environment, so
    a bare call is deterministic and CI-independent; the CLI does env plumbing.

    RTV-02: null is disambiguated by ``field_semantics`` -- for evidence hashes
    null means the tracked file is MISSING; for pipeline fields null means
    NOT_RUN in this attestation context (never 'verified and absent')."""

    agreement_gate: dict[str, object]
    agreement_report_sha256: str | None = None
    if agreement_report_path is None:
        agreement_gate = {"status": "NOT_RUN", "allowed": None, "reasons": []}
    elif not agreement_report_path.is_file():
        agreement_gate = {
            "status": "BLOCKED",
            "allowed": False,
            "reasons": [f"agreement report missing: {agreement_report_path.name}"],
        }
    else:
        agreement_report_sha256 = _sha256(agreement_report_path)
        try:
            raw_agreement = json.loads(agreement_report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            agreement_gate = {
                "status": "BLOCKED",
                "allowed": False,
                "reasons": [f"agreement report unreadable: {exc}"],
            }
        else:
            artifact = raw_agreement if isinstance(raw_agreement, dict) else None
            gate_result = evaluate_release_agreement_gate(artifact)
            agreement_gate = gate_result.to_dict()

    payload: dict[str, object] = {
        "artifact_type": "aerobim_release_attestation",
        "schema_version": "1.1.0",
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "commit": _git("rev-parse", "HEAD"),
        "tree_sha": _git("rev-parse", "HEAD^{tree}"),
        "working_tree_clean": _git("status", "--porcelain") == "",
        "field_semantics": {
            "evidence_sha256": "sha256 of the tracked file, or null == file MISSING",
            "docker_digest": "built image digest, or null == NOT_RUN in this context",
            "test_run_id": "CI run id, or null == NOT_RUN in this context",
            "commit_tree": "empty string == git unavailable (non-repo checkout)",
            "agreement_gate": "NOT_RUN in this context; never implies agreement verified",
        },
        "note": (
            "binds the evidence set to one commit; regenerate per release/CI run. "
            "docker_digest/test_run_id come from the release pipeline via "
            "--docker-digest/--test-run-id or GITHUB_RUN_ID; null == NOT_RUN in "
            "this context, never 'verified'. See field_semantics."
        ),
        "docker_digest": docker_digest,
        "test_run_id": test_run_id,
        "agreement_report_sha256": agreement_report_sha256,
        "agreement_gate": agreement_gate,
    }
    for key, rel in _TRACKED.items():
        path = _REPO_ROOT / rel
        payload[key] = _sha256(path) if path.is_file() else None
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Export release attestation JSON")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--docker-digest",
        default=os.environ.get("AEROBIM_RELEASE_DOCKER_DIGEST"),
        help="built image digest to bind (release pipeline)",
    )
    parser.add_argument(
        "--test-run-id",
        default=os.environ.get("GITHUB_RUN_ID"),
        help="CI test run id to bind (defaults to env GITHUB_RUN_ID)",
    )
    parser.add_argument(
        "--agreement-report",
        type=Path,
        default=None,
        help="Optional adjudicator_agreement JSON to evaluate via RTA 1.3 release gate",
    )
    args = parser.parse_args()
    payload = build_attestation(
        docker_digest=args.docker_digest or None,
        test_run_id=args.test_run_id or None,
        agreement_report_path=args.agreement_report,
    )
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(serialized, encoding="utf-8")
        print(f"attestation written: {args.out}")
    else:
        print(serialized)


if __name__ == "__main__":
    main()
