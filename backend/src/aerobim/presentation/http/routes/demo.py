"""Кнопка показа: проверить учебный дом с подброшенными ошибками прямо на странице.

Работает только в режиме разработки, в остальных отвечает 404. Файлы берутся из
``samples/packages/house-with-errors``, данных заказчика здесь нет.
"""

import shutil
from dataclasses import replace
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from aerobim.domain.ifc_size_policy import IfcAnalyzeCapError, IfcDiskBackendError
from aerobim.domain.models import ValidationRequest
from aerobim.domain.object_acl import AuthPrincipal
from aerobim.domain.stage_timeout import StageTimeoutExceeded
from aerobim.presentation.http.context import ApiContext
from aerobim.presentation.http.errors import (
    public_bad_request_detail,
    public_ifc_analyze_cap_body,
    public_ifc_disk_backend_detail,
    public_not_found_detail,
    public_service_unavailable_detail,
)
from aerobim.tools.check_folder import package_request, read_folder
from aerobim.tools.demo_package import PACKAGES, WITH_ERRORS
from aerobim.tools.seed_smoke_report import repo_root


def demo_request(storage: Path, root: Path) -> ValidationRequest:
    """Скопировать учебный дом в хранилище отчётов и составить запрос на проверку."""

    source = root / PACKAGES / WITH_ERRORS.folder
    if not source.is_dir():
        raise FileNotFoundError(str(source))
    target = storage / "demo" / WITH_ERRORS.folder
    shutil.copytree(source, target, dirs_exist_ok=True)
    request = package_request(read_folder(target))
    return replace(
        request, project_name=WITH_ERRORS.title, discipline="architecture", origin="demo_fixture"
    )


def build_demo_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter(include_in_schema=False)
    logger = ctx.logger

    def _require_dev() -> None:
        if not ctx.settings.is_dev_environment:
            raise HTTPException(status_code=404, detail=public_not_found_detail())

    @router.post("/v1/demo/seed-fixture")
    def seed_demo_fixture(
        principal: Annotated[AuthPrincipal, Depends(ctx.require_bearer_auth)],
    ) -> dict[str, object]:
        """Проверить учебный дом. Итог «не пройдено» здесь правильный."""

        _require_dev()
        try:
            request = demo_request(ctx.settings.storage_dir.resolve(), repo_root())
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=public_not_found_detail()) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=public_bad_request_detail()) from exc

        if request.ifc_path is not None:
            ctx.enforce_ifc_size(request.ifc_path)
        request = replace(request, tenant_id=ctx.resolve_bound_tenant(principal))
        request_id = request.request_id
        try:
            report = ctx.analyze_use_case.execute(request)
        except FileNotFoundError as exc:
            logger.warning("demo seed file not found", request_id=request_id)
            raise HTTPException(status_code=404, detail="file not found") from exc
        except IfcAnalyzeCapError as exc:
            raise HTTPException(status_code=413, detail=public_ifc_analyze_cap_body()) from exc
        except IfcDiskBackendError as exc:
            raise HTTPException(status_code=503, detail=public_ifc_disk_backend_detail()) from exc
        except ValueError as exc:
            logger.warning("demo seed bad request", request_id=request_id, detail=str(exc))
            raise HTTPException(status_code=400, detail=public_bad_request_detail()) from exc
        except StageTimeoutExceeded as exc:
            logger.error("demo seed stage timeout", request_id=request_id)
            raise HTTPException(
                status_code=504, detail=public_service_unavailable_detail()
            ) from exc
        except RuntimeError as exc:
            logger.error("demo seed runtime", request_id=request_id, detail=str(exc))
            raise HTTPException(
                status_code=503, detail=public_service_unavailable_detail()
            ) from exc

        assets = report.drawing_assets
        return {
            "fixture": True,
            "note": "Учебный дом с подброшенными ошибками, не проект заказчика.",
            "report_id": report.report_id,
            "issue_count": report.summary.issue_count,
            "drawing_asset_id": assets[0].asset_id if assets else None,
        }

    return router
