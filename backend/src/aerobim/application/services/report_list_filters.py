"""Shared report-list filtering for filesystem / in-memory stores."""

from __future__ import annotations

from aerobim.core.security.tenant_id import normalize_tenant_id, same_tenant
from aerobim.domain.models import ReportListFilters, ReportSummaryEntry


def apply_report_list_filters(
    entries: list[ReportSummaryEntry],
    filters: ReportListFilters | None,
) -> list[ReportSummaryEntry]:
    if filters is None:
        return entries
    result = entries
    if filters.tenant_id is not None:
        wanted = normalize_tenant_id(filters.tenant_id)
        if wanted is None:
            # Empty principal tenant must not leak any tenant-bound reports.
            result = [e for e in result if normalize_tenant_id(e.tenant_id) is None]
        else:
            # RTA-10: the same rule as the ACL and the stores; case is kept.
            result = [e for e in result if same_tenant(e.tenant_id, wanted)]
    if filters.project:
        needle = filters.project.strip().lower()
        result = [e for e in result if needle in (e.project_name or "").lower()]
    if filters.discipline:
        needle = filters.discipline.strip().lower()
        result = [e for e in result if needle in (e.discipline or "").lower()]
    if filters.passed is not None:
        result = [e for e in result if e.passed is filters.passed]
    return result
