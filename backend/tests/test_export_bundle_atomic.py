"""Remediation plan P1.1: one review snapshot behind every export format.

Four export requests read the review history four times; a decision saved in
between left the JSON, the HTML, the PDF and the BCF of one report telling
two histories. The bundle reads it once. The expectations here are written
apart from the code: every file is what its own route returns for the same
snapshot, the manifest hashes match the bytes, and all files carry the same
report id, revision and review history even while the store keeps moving.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_report_pdf_coverage import extract_pdf_text

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.finding_provenance import ensure_finding_provenance
from aerobim.domain.models import (
    FindingCategory,
    GeneratedRemark,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.review_event_append import ReviewEventAppendSpec
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app
from aerobim.presentation.http.export_bundle import (
    BundleFile,
    build_export_bundle,
    review_events_digest,
)

REPORT_ID = "b" * 32
HEADERS = {"Authorization": "Bearer secret-token"}
# The reviewer replaces machine text T0 with T1, then T2: three histories.
NOTES = ("T1", "T2")


class _Env:
    def __init__(self, client: TestClient, review_store: Any) -> None:
        self.client = client
        self.review_store = review_store

    def get(self, path: str, **params: str) -> Any:
        response = self.client.get(path, headers=HEADERS, params=params)
        assert response.status_code == 200, response.text
        return response


def _issue() -> ValidationIssue:
    return ensure_finding_provenance(
        ValidationIssue(
            rule_id="FIRE-1",
            severity=Severity.ERROR,
            message="mismatch",
            category=FindingCategory.IFC_VALIDATION,
            remark=GeneratedRemark(title="Машина", body="T0"),
            origin="deterministic",
        )
    )


@pytest.fixture
def env() -> Iterator[_Env]:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            application_name="export-bundle",
            environment="test",
            host="127.0.0.1",
            port=8080,
            storage_dir=Path(tmp),
            debug=True,
            api_bearer_token="secret-token",
            allow_anonymous_dev=False,
        )
        container = bootstrap_container(settings)
        issue = _issue()
        container.resolve(Tokens.AUDIT_REPORT_STORE).save(
            ValidationReport(
                report_id=REPORT_ID,
                request_id="bundle",
                ifc_path=None,
                created_at=datetime(2026, 12, 3, tzinfo=UTC).isoformat(),
                requirements=(),
                issues=(issue,),
                summary=ValidationSummary(0, 1, 1, 0, False, outcome=PackageOutcome.FAILED),
                revision="P02",
            )
        )
        review_store = container.resolve(Tokens.REVIEW_EVENT_STORE)
        previous = None
        for index, (event_type, note) in enumerate(
            (("opened", None), *(("edited_remark", text) for text in NOTES))
        ):
            review_store.append_api_event(
                ReviewEventAppendSpec(
                    report_id=REPORT_ID,
                    event_type=event_type,
                    created_at=datetime(2026, 12, 3, 0, index + 1, tzinfo=UTC).isoformat(),
                    issue_rule_id=issue.rule_id,
                    finding_id=issue.finding_id,
                    actor="expert-1",
                    note=note,
                    previous_state=previous,
                    idempotency_key=f"bundle-{index}",
                )
            )
            previous = "opened" if event_type == "opened" else "edited"
        yield _Env(TestClient(create_http_app(container)), review_store)


def _members(bundle: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _bcf_text(bcf: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(bcf)) as archive:
        return "\n".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.endswith("markup.bcf")
        )


def _effective_texts(members: dict[str, bytes]) -> dict[str, set[str]]:
    """The reviewer text each format shows: T0, T1 or T2."""

    payload = json.loads(members[f"{REPORT_ID}.json"])
    html = members[f"{REPORT_ID}.html"].decode("utf-8")
    pdf = extract_pdf_text(members[f"{REPORT_ID}.pdf"])
    bcf = _bcf_text(members[f"{REPORT_ID}.bcf"])
    return {
        "json": {issue["review"]["effective_text"] for issue in payload["issues"]},
        "html": set(re.findall(r"effective=(T\d)", html)),
        # The PDF and the BCF always show the machine text T0; look for the edits.
        "pdf": {text for text in NOTES if re.search(rf"\b{text}\b", pdf)},
        "bcf": {text for text in NOTES if re.search(rf"\b{text}\b", bcf)},
    }


def test_the_bundle_holds_every_format_and_a_manifest_that_hashes_them(env: _Env) -> None:
    members = _members(env.get(f"/v1/reports/{REPORT_ID}/export/bundle").content)
    names = {f"{REPORT_ID}.{suffix}" for suffix in ("json", "html", "pdf", "bcf")}
    assert set(members) == names | {"manifest.json"}
    manifest = json.loads(members["manifest.json"])
    assert {entry["name"] for entry in manifest["files"]} == names
    for entry in manifest["files"]:
        content = members[entry["name"]]
        assert entry["sha256"] == hashlib.sha256(content).hexdigest()
        assert entry["bytes"] == len(content)
    events = env.review_store.list_for_report(REPORT_ID)
    assert manifest["review_event_count"] == len(events) == 1 + len(NOTES)
    assert manifest["review_events_sha256"] == review_events_digest(events)
    assert (manifest["report_id"], manifest["revision"], manifest["outcome"]) == (
        REPORT_ID,
        "P02",
        "failed",
    )
    assert (manifest["export_locale"], manifest["bcf_version"]) == ("ru", "2.1")


def test_each_file_is_what_its_own_route_returns(env: _Env) -> None:
    for locale in ("ru", "en"):
        members = _members(env.get(f"/v1/reports/{REPORT_ID}/export/bundle", locale=locale).content)
        single_json = env.get(f"/v1/reports/{REPORT_ID}/export/json", locale=locale).content
        single_html = env.get(f"/v1/reports/{REPORT_ID}/export/html", locale=locale).content
        single_pdf = env.get(f"/v1/reports/{REPORT_ID}/export/pdf", locale=locale).content
        assert members[f"{REPORT_ID}.json"] == single_json
        assert members[f"{REPORT_ID}.html"] == single_html
        # The PDF carries its creation time; compare what a reader sees.
        assert extract_pdf_text(members[f"{REPORT_ID}.pdf"]) == extract_pdf_text(single_pdf)
    for version in ("2.1", "3.0"):
        members = _members(
            env.get(f"/v1/reports/{REPORT_ID}/export/bundle", bcf_version=version).content
        )
        single = env.get(f"/v1/reports/{REPORT_ID}/export/bcf", version=version).content
        assert _bcf_text(members[f"{REPORT_ID}.bcf"]) == _bcf_text(single)
        assert json.loads(members["manifest.json"])["bcf_version"] == version


def test_separate_exports_can_disagree_and_the_bundle_cannot(
    env: _Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = env.review_store.list_for_report(REPORT_ID)
    reads: list[str] = []

    def moving(report_id: str) -> list[Any]:
        # Each read sees one more decision, as if the reviewer kept saving.
        reads.append(report_id)
        return list(stored[: len(reads)])

    monkeypatch.setattr(env.review_store, "list_for_report", moving)
    alone_json = env.get(f"/v1/reports/{REPORT_ID}/export/json").json()
    alone_html = env.get(f"/v1/reports/{REPORT_ID}/export/html").text
    assert {issue["review"]["effective_text"] for issue in alone_json["issues"]} == {"T0"}
    assert set(re.findall(r"effective=(T\d)", alone_html)) == {"T1"}

    reads.clear()
    members = _members(env.get(f"/v1/reports/{REPORT_ID}/export/bundle").content)
    assert len(reads) == 1
    assert _effective_texts(members) == {"json": {"T0"}, "html": {"T0"}, "pdf": set(), "bcf": set()}
    manifest = json.loads(members["manifest.json"])
    assert manifest["review_event_count"] == 1
    assert manifest["review_events_sha256"] == review_events_digest(stored[:1])


def test_the_full_history_reaches_every_format(env: _Env) -> None:
    members = _members(env.get(f"/v1/reports/{REPORT_ID}/export/bundle").content)
    assert _effective_texts(members) == {
        "json": {"T2"},
        "html": {"T2"},
        "pdf": {"T2"},
        "bcf": set(NOTES),
    }
    payload = json.loads(members[f"{REPORT_ID}.json"])
    pdf = extract_pdf_text(members[f"{REPORT_ID}.pdf"])
    html = members[f"{REPORT_ID}.html"].decode("utf-8")
    assert payload["report_id"] == REPORT_ID and payload["revision"] == "P02"
    assert REPORT_ID in pdf and REPORT_ID in html and "P02" in html


@pytest.mark.parametrize(
    ("params", "status"),
    [({"locale": "de"}, 400), ({"bcf_version": "1.0"}, 400)],
)
def test_bad_parameters_are_refused(env: _Env, params: dict[str, str], status: int) -> None:
    response = env.client.get(
        f"/v1/reports/{REPORT_ID}/export/bundle", headers=HEADERS, params=params
    )
    assert response.status_code == status


def test_the_bundle_needs_the_bearer(env: _Env) -> None:
    assert env.client.get(f"/v1/reports/{REPORT_ID}/export/bundle").status_code == 401


def test_the_archive_depends_on_the_files_only() -> None:
    files = (BundleFile("a.json", "application/json", b"{}"),)
    manifest: dict[str, object] = {"files": ["a.json"]}
    assert build_export_bundle(files, manifest) == build_export_bundle(files, manifest)
    with pytest.raises(ValueError):
        build_export_bundle((*files, files[0]), manifest)
    with pytest.raises(ValueError):
        build_export_bundle((BundleFile("manifest.json", "application/json", b"{}"),), manifest)


def test_bundle_includes_sarif_from_same_snapshot_when_requested(env: _Env) -> None:
    members = _members(
        env.get(f"/v1/reports/{REPORT_ID}/export/bundle", include_sarif="true").content
    )
    sarif_name = f"{REPORT_ID}.sarif.json"
    assert sarif_name in members
    sarif = json.loads(members[sarif_name])
    assert sarif["version"] == "2.1.0"
    manifest = json.loads(members["manifest.json"])
    entry = next(item for item in manifest["files"] if item["name"] == sarif_name)
    assert entry["sha256"] == hashlib.sha256(members[sarif_name]).hexdigest()
