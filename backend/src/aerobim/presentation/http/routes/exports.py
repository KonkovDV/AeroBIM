"""Report export routes: JSON, HTML, PDF, BCF ZIP, the bundle of all four and BCF API push."""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response

from aerobim.core.di.tokens import Tokens
from aerobim.domain.check_coverage import coverage_from_report, derive_report_scope
from aerobim.domain.models import ReviewEvent, ValidationIssue, ValidationReport
from aerobim.domain.object_acl import AuthPrincipal
from aerobim.domain.run_manifest import build_run_manifest
from aerobim.domain.sarif_export import render_sarif_json
from aerobim.presentation.http.context import (
    BCF_PROJECT_ID_RE,
    ApiContext,
    attachment_content_disposition,
)
from aerobim.presentation.http.errors import (
    public_export_unavailable_detail,
    public_not_found_detail,
)
from aerobim.presentation.http.export_bundle import (
    BundleFile,
    build_export_bundle,
    bundle_manifest,
)
from aerobim.presentation.http.report_html import render_report_html
from aerobim.presentation.http.report_pdf import render_report_pdf_bytes
from aerobim.presentation.http.schemas import PushBcfApiRequest

_EXPORT_LOCALES = frozenset({"ru", "en"})


def _parse_export_locale(locale: str | None) -> str:
    value = (locale or "ru").strip().lower()
    if value not in _EXPORT_LOCALES:
        raise HTTPException(status_code=400, detail="locale must be ru or en")
    return value


def _overlay_export_locale(
    report: ValidationReport, data: dict[str, Any], locale: str
) -> dict[str, Any]:
    data["export_locale"] = locale
    if locale != "en":
        return data
    from aerobim.infrastructure.adapters.template_remark_generator import TemplateRemarkGenerator

    generator = TemplateRemarkGenerator(locale="en")
    by_id = {issue.finding_id: issue for issue in report.issues if issue.finding_id}
    for item in data.get("issues") or []:
        if not isinstance(item, dict):
            continue
        finding_id = item.get("finding_id")
        if not isinstance(finding_id, str) or not finding_id:
            continue
        source = by_id.get(finding_id)
        if source is None:
            item["remark_locale"] = "machine_fallback"
            continue
        raw_review = item.get("review")
        review: dict[str, object] = raw_review if isinstance(raw_review, dict) else {}
        state = str(review.get("state") or "").strip().lower()
        if state in {"accepted", "rejected", "edited", "waived"}:
            item["remark_locale"] = "expert"
            continue
        try:
            english = generator.generate(source)
        except ValueError:
            item["remark_locale"] = "machine_fallback"
            continue
        remark = dict(item.get("remark") or {})
        remark["essence"] = english.essence
        remark["title"] = english.title
        remark["clause_cite"] = english.clause_cite
        remark["location_line"] = english.location_line
        remark["detail"] = english.detail
        remark["body"] = english.body
        item["remark"] = remark
        item["remark_locale"] = "en_template"
    return data


def _bcf_version(version: str | None) -> str:
    normalized = (version or "").strip()
    if normalized in {"3", "3.0"}:
        return "3.0"
    if normalized in {"2.1", "2"}:
        return "2.1"
    raise HTTPException(status_code=400, detail="Unsupported BCF version (use 2.1 or 3.0)")


def _bcf_bytes(
    report: ValidationReport,
    review_events: Sequence[ReviewEvent] | None,
    version: str,
) -> bytes:
    events = tuple(review_events or ())
    if version == "3.0":
        from aerobim.infrastructure.adapters.bcf3_exporter import export_bcf3

        return export_bcf3(report, review_events=events)
    from aerobim.infrastructure.adapters.bcf_report_exporter import export_bcf

    return export_bcf(report, review_events=events)


def build_exports_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    # Every export renders from a review snapshot read once by its caller, so
    # the bundle can hand one snapshot to all four formats.
    def json_payload(
        report: ValidationReport,
        review_events: Sequence[ReviewEvent] | None,
        locale: str,
    ) -> dict[str, Any]:
        data = ctx.serialize_public_report(report, include_review=True, review_events=review_events)
        return _overlay_export_locale(report, data, locale)

    def document_payload(
        report: ValidationReport,
        review_events: Sequence[ReviewEvent] | None,
        locale: str,
    ) -> dict[str, Any]:
        data = ctx.serialize_public_report(report, include_review=True, review_events=review_events)
        scope = derive_report_scope(report)
        data["coverage"] = coverage_from_report(report, scope=scope).to_dict(report=report)
        return _overlay_export_locale(report, data, locale)

    @router.get("/v1/reports/{report_id}/export/json")
    def export_report_json(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        locale: str = Query("ru"),
    ) -> JSONResponse:
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen = _parse_export_locale(locale)
        payload = json_payload(report, ctx.review_events_snapshot(report_id), chosen)
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": attachment_content_disposition(f"{report_id}.json")},
        )

    @router.get("/v1/reports/{report_id}/export/html")
    def export_report_html(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        locale: str = Query("ru"),
        against: str | None = Query(None),
    ) -> HTMLResponse:
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen = _parse_export_locale(locale)
        data = document_payload(report, ctx.review_events_snapshot(report_id), chosen)
        if against:
            ctx.validate_report_id(against)
            if against == report_id:
                raise HTTPException(status_code=400, detail="against must be a different report_id")
            other = ctx.load_authorized_report(against, principal)
            from aerobim.domain.revision_diff import compare_report_revisions

            data["revision_diff"] = compare_report_revisions(report, other).to_dict()
        html = render_report_html(report_id, data, locale=chosen)
        return HTMLResponse(
            content=html,
            headers={"Content-Disposition": attachment_content_disposition(f"{report_id}.html")},
        )

    @router.get("/v1/reports/{report_id}/export/pdf")
    def export_report_pdf(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        locale: str = Query("ru"),
    ) -> Response:
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen = _parse_export_locale(locale)
        data = document_payload(report, ctx.review_events_snapshot(report_id), chosen)
        pdf_bytes = render_report_pdf_bytes(report_id, data, locale=chosen)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": attachment_content_disposition(f"{report_id}.pdf")},
        )

    @router.get("/v1/reports/{report_id}/export/bcf", response_model=None)
    def export_report_bcf(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        version: str = "2.1",
    ) -> Response:
        """Export report as BCF ZIP.

        Query parameter ``version`` selects the BCF schema version:
        - ``2.1`` (default) — stable BCF 2.1 export.
        - ``3`` or ``3.0`` — experimental BCF 3.0 export (buildingSMART BCF 3.0).
        """
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen_version = _bcf_version(version)
        bcf_bytes = _bcf_bytes(report, ctx.review_events_snapshot(report_id), chosen_version)
        return Response(
            content=bcf_bytes,
            media_type="application/x-bcfzip",
            headers={"Content-Disposition": attachment_content_disposition(f"{report_id}.bcf")},
        )

    @router.get("/v1/reports/{report_id}/export/sarif")
    def export_report_sarif(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        locale: str = Query("ru"),
        include_advisory: bool = Query(True),
    ) -> Response:
        """Export report findings and triaged clashes as OASIS SARIF 2.1.0 JSON."""
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen = _parse_export_locale(locale)
        events = ctx.review_events_snapshot(report_id)
        manifest = build_run_manifest(report, request_id=report.request_id)
        text_translator = None
        if chosen == "en":
            from aerobim.infrastructure.adapters.template_remark_generator import (
                TemplateRemarkGenerator,
            )

            en_gen = TemplateRemarkGenerator(locale="en")

            def _translate_en(issue: ValidationIssue) -> str | None:
                try:
                    generated = en_gen.generate(issue)
                    return generated.essence or generated.body
                except ValueError:
                    return None

            text_translator = _translate_en
        sarif_text = render_sarif_json(
            report,
            review_events=events,
            locale=chosen,
            include_advisory=include_advisory,
            reproducibility_hash=manifest.reproducibility_hash,
            text_translator=text_translator,
        )
        return Response(
            content=sarif_text.encode("utf-8"),
            media_type="application/sarif+json",
            headers={
                "Content-Disposition": attachment_content_disposition(f"{report_id}.sarif.json")
            },
        )

    @router.get("/v1/reports/{report_id}/export/ito")
    def export_report_ito(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        export_format: str = Query("csv", alias="format"),
        group_by: str | None = Query(None),
        bom: bool = Query(True),
    ) -> Response:
        """Export deterministic Decimal Information Takeoff (ITO) from the report's IFC model."""
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from aerobim.domain.information_takeoff import render_ito_csv
        from aerobim.tools.export_information_takeoff import run_ifc_information_takeoff

        chosen_format = export_format.strip().lower()
        if chosen_format not in {"csv", "json"}:
            raise HTTPException(status_code=400, detail="format must be csv or json")
        ctx.validate_report_id(report_id)
        ctx.load_authorized_report(report_id, principal)
        filename, source_payload = ctx.resolve_report_ifc_source(report_id, principal=principal)
        safe_model_name = (filename or f"{report_id}.ifc").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        dimensions = (
            tuple(part.strip() for part in group_by.split(",") if part.strip())
            if group_by
            else None
        )
        if isinstance(source_payload, bytes):
            with TemporaryDirectory(prefix="aerobim-ito-") as tmpdir:
                tmp_ifc = Path(tmpdir) / "model.ifc"
                tmp_ifc.write_bytes(source_payload)
                result = run_ifc_information_takeoff(
                    tmp_ifc, group_by=dimensions, model_name=safe_model_name
                )
        else:
            result = run_ifc_information_takeoff(
                source_payload, group_by=dimensions, model_name=safe_model_name
            )
        if chosen_format == "csv":
            csv_text = render_ito_csv(result, utf8_bom=bom)
            return Response(
                content=csv_text.encode("utf-8"),
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": attachment_content_disposition(f"{report_id}-ito.csv")
                },
            )
        return JSONResponse(content=result.to_dict())

    @router.get("/v1/reports/{report_id}/export/bundle", response_model=None)
    def export_report_bundle(
        report_id: str,
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
        locale: str = Query("ru"),
        bcf_version: str = Query("2.1"),
        include_sarif: bool = Query(False),
    ) -> Response:
        """JSON, HTML, PDF and BCF (plus optional SARIF) from one review snapshot.

        Each file is rendered by the same code as its own export route, from
        one read of the review history; separate requests can each see a
        different history. ``manifest.json`` holds the SHA-256 of every file.
        """
        ctx.validate_report_id(report_id)
        report = ctx.load_authorized_report(report_id, principal)
        chosen = _parse_export_locale(locale)
        chosen_version = _bcf_version(bcf_version)
        events = ctx.review_events_snapshot(report_id)
        json_body = JSONResponse(content=json_payload(report, events, chosen)).body
        doc_data = document_payload(report, events, chosen)
        html = render_report_html(report_id, doc_data, locale=chosen)
        pdf = render_report_pdf_bytes(report_id, doc_data, locale=chosen)
        bundle_files: list[BundleFile] = [
            BundleFile(f"{report_id}.json", "application/json", bytes(json_body)),
            BundleFile(f"{report_id}.html", "text/html; charset=utf-8", html.encode("utf-8")),
            BundleFile(f"{report_id}.pdf", "application/pdf", pdf),
            BundleFile(
                f"{report_id}.bcf",
                "application/x-bcfzip",
                _bcf_bytes(report, events, chosen_version),
            ),
        ]
        if include_sarif:
            manifest_info = build_run_manifest(report, request_id=report.request_id)
            sarif_bytes = render_sarif_json(
                report,
                review_events=events,
                locale=chosen,
                reproducibility_hash=manifest_info.reproducibility_hash,
            ).encode("utf-8")
            bundle_files.append(
                BundleFile(f"{report_id}.sarif.json", "application/sarif+json", sarif_bytes)
            )
        files = tuple(bundle_files)
        manifest = bundle_manifest(
            report,
            files,
            review_events=events or (),
            locale=chosen,
            bcf_version=chosen_version,
        )
        return Response(
            content=build_export_bundle(files, manifest),
            media_type="application/zip",
            headers={
                "Content-Disposition": attachment_content_disposition(f"{report_id}-bundle.zip")
            },
        )

    @router.post("/v1/reports/{report_id}/export/bcf-api/push")
    def push_report_bcf_api(
        report_id: str,
        payload: Annotated[PushBcfApiRequest, Body()],
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
    ) -> dict[str, object]:
        """Push report topics to a remote OpenCDE BCF API 3.0 hub."""
        ctx.validate_report_id(report_id)
        ctx.load_authorized_report(report_id, principal)
        project_id = (payload.project_id or ctx.settings.bcf_api_project_id or "").strip()
        if not project_id:
            raise HTTPException(
                status_code=400,
                detail="project_id is required (body or AEROBIM_BCF_API_PROJECT_ID)",
            )
        if not BCF_PROJECT_ID_RE.match(project_id):
            raise HTTPException(
                status_code=400,
                detail="project_id must be a UUID (xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)",
            )
        configured_project = (ctx.settings.bcf_api_project_id or "").strip()
        if configured_project and project_id.lower() != configured_project.lower():
            raise HTTPException(status_code=404, detail=public_not_found_detail())
        if not ctx.container.is_registered(Tokens.PUSH_REPORT_TO_BCF_API_USE_CASE):
            raise HTTPException(status_code=503, detail="BCF API push use case is not registered")

        push_use_case = ctx.container.resolve(Tokens.PUSH_REPORT_TO_BCF_API_USE_CASE)
        try:
            result = push_use_case.execute(report_id, project_id=project_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=public_not_found_detail()) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=public_export_unavailable_detail()) from exc

        return {
            "project_id": result.project_id,
            "attempted": result.attempted,
            "succeeded": result.succeeded,
            "failed": result.failed,
            "topics": [asdict(topic) for topic in result.topics],
        }

    return router
