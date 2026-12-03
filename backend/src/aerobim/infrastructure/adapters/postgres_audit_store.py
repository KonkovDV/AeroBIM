from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from aerobim.core.security.tenant_id import normalize_tenant_id
from aerobim.domain.models import ReportListFilters, ReportSummaryEntry, ValidationReport
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.infrastructure.adapters.filesystem_audit_store import FilesystemAuditStore

REPORTS_TENANT_ID_DDL = "ALTER TABLE reports ADD COLUMN IF NOT EXISTS tenant_id VARCHAR(128)"
MISSING_TENANT_ID_MSG = (
    "reports.tenant_id missing; apply infrastructure/sql/001_reports_tenant_id.sql "
    "as a deploy step, then start with AEROBIM_POSTGRES_APPLY_DDL=0 (RT16-DDL-01)"
)
REPORTS_OUTCOME_DDL = "ALTER TABLE reports ADD COLUMN IF NOT EXISTS outcome VARCHAR(32)"
MISSING_OUTCOME_MSG = (
    "reports.outcome missing; apply infrastructure/sql/002_reports_outcome.sql "
    "as a deploy step, then start with AEROBIM_POSTGRES_APPLY_DDL=0 (audit 1.2)"
)


def _stored_outcome(raw: object) -> PackageOutcome | None:
    """An index row written before the column existed, or by a newer build, is unknown."""
    if raw is None:
        return None
    try:
        return PackageOutcome(str(raw))
    except ValueError:
        return None


def _run_coro[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run an async coroutine from sync code without nesting ``asyncio.run`` unsafely."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


class PostgresAuditStore:
    """Postgres-backed report summary index with filesystem/object payload fallback.

    HD5-PGSQL-02 / RT16-DDL-01: default construction runs ``create_all`` plus
    ``ALTER TABLE … ADD COLUMN IF NOT EXISTS tenant_id`` (pilot bootstrap).
    Set ``apply_ddl=False`` (``AEROBIM_POSTGRES_APPLY_DDL=0``) for a DML-only
    role after applying ``infrastructure/sql/001_reports_tenant_id.sql`` and
    ``002_reports_outcome.sql``. A missing ``tenant_id`` or ``outcome`` column
    then raises — never skip a column.
    """

    def __init__(
        self,
        *,
        db_url: str,
        payload_store: FilesystemAuditStore,
        apply_ddl: bool = True,
    ) -> None:
        self._payload_store = payload_store
        self._db_url = db_url
        self._apply_ddl = apply_ddl
        try:
            from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, text
            from sqlalchemy.ext.asyncio import create_async_engine
            from sqlalchemy.pool import NullPool
        except ModuleNotFoundError as exc:
            raise RuntimeError("PostgresAuditStore requires SQLAlchemy enterprise extras.") from exc

        self._metadata = MetaData()
        self._reports = Table(
            "reports",
            self._metadata,
            Column("report_id", String(32), primary_key=True),
            Column("request_id", String(128), nullable=False),
            Column("created_at", String(64), nullable=False),
            Column("passed", Boolean, nullable=False),
            Column("issue_count", Integer, nullable=False),
            Column("project_name", String(256), nullable=True),
            Column("discipline", String(128), nullable=True),
            Column("tenant_id", String(128), nullable=True),
            Column("outcome", String(32), nullable=True),
        )
        # Every call runs in its own event loop (_run_coro). A pooled asyncpg
        # connection stays bound to the loop that opened it, so the second call
        # failed with "attached to a different loop". Without a pool each call
        # opens and closes its own connection.
        self._engine = create_async_engine(db_url, poolclass=NullPool)
        self._insert_sql = text(
            """
            INSERT INTO reports (
                report_id,
                request_id,
                created_at,
                passed,
                issue_count,
                project_name,
                discipline,
                tenant_id,
                outcome
            ) VALUES (
                :report_id,
                :request_id,
                :created_at,
                :passed,
                :issue_count,
                :project_name,
                :discipline,
                :tenant_id,
                :outcome
            )
            ON CONFLICT (report_id) DO UPDATE SET
                request_id = EXCLUDED.request_id,
                created_at = EXCLUDED.created_at,
                passed = EXCLUDED.passed,
                issue_count = EXCLUDED.issue_count,
                project_name = EXCLUDED.project_name,
                discipline = EXCLUDED.discipline,
                tenant_id = EXCLUDED.tenant_id,
                outcome = EXCLUDED.outcome
            """
        )
        # The casts are not decoration: a parameter seen only in "IS NULL" has no
        # type, and asyncpg prepares the statement on the server, which refuses
        # it ("could not determine data type of parameter").
        self._list_sql = text(
            """
            SELECT
                report_id,
                request_id,
                created_at,
                passed,
                issue_count,
                project_name,
                discipline,
                tenant_id,
                outcome
            FROM reports
            WHERE
                (CAST(:project AS TEXT) IS NULL
                    OR lower(coalesce(project_name, '')) LIKE :project_like)
                AND (CAST(:discipline AS TEXT) IS NULL
                    OR lower(coalesce(discipline, '')) LIKE :discipline_like)
                AND (CAST(:passed AS BOOLEAN) IS NULL OR passed = CAST(:passed AS BOOLEAN))
                AND (CAST(:tenant_id AS TEXT) IS NULL OR tenant_id = CAST(:tenant_id AS TEXT))
            ORDER BY created_at DESC
            """
        )
        self._peek_tenant_sql = text("SELECT tenant_id FROM reports WHERE report_id = :report_id")
        self._alter_tenant_sql = text(REPORTS_TENANT_ID_DDL)
        self._alter_outcome_sql = text(REPORTS_OUTCOME_DDL)
        self._column_probe_sql = text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = current_schema() "
            "AND table_name = 'reports' AND column_name = :column"
        )
        _run_coro(self._init_schema())

    def save(self, report: ValidationReport) -> str:
        report_id = self._payload_store.save(report)
        _run_coro(self._index_report(report))
        return report_id

    def get(self, report_id: str) -> ValidationReport | None:
        return self._payload_store.get(report_id)

    def peek_tenant_id(self, report_id: str) -> str | None:
        try:
            peeked = _run_coro(self._peek_tenant_id_async(report_id))
        except Exception:
            peeked = None
        if peeked:
            return peeked
        return self._payload_store.peek_tenant_id(report_id)

    def list_reports(
        self,
        filters: ReportListFilters | None = None,
    ) -> list[ReportSummaryEntry]:
        try:
            return _run_coro(self._list_reports_async(filters))
        except Exception:
            if getattr(self._payload_store, "_fail_closed", False):
                raise
            return self._payload_store.list_reports(filters)

    async def _init_schema(self) -> None:
        async with self._engine.begin() as conn:
            if self._apply_ddl:
                await conn.run_sync(self._metadata.create_all)
                await conn.execute(self._alter_tenant_sql)
                await conn.execute(self._alter_outcome_sql)
                return
            for column, missing in (
                ("tenant_id", MISSING_TENANT_ID_MSG),
                ("outcome", MISSING_OUTCOME_MSG),
            ):
                row = await conn.execute(self._column_probe_sql, {"column": column})
                if row.first() is None:
                    raise RuntimeError(missing)

    async def _index_report(self, report: ValidationReport) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                self._insert_sql,
                {
                    "report_id": report.report_id,
                    "request_id": report.request_id,
                    "created_at": report.created_at,
                    "passed": report.summary.passed,
                    "issue_count": report.summary.issue_count,
                    "project_name": report.project_name,
                    "discipline": report.discipline,
                    "tenant_id": normalize_tenant_id(report.tenant_id),
                    "outcome": (
                        report.summary.outcome.value if report.summary.outcome is not None else None
                    ),
                },
            )

    async def _list_reports_async(
        self,
        filters: ReportListFilters | None,
    ) -> list[ReportSummaryEntry]:
        project = filters.project.strip() if filters and filters.project else None
        discipline = filters.discipline.strip() if filters and filters.discipline else None
        passed = filters.passed if filters else None
        tenant_id = normalize_tenant_id(filters.tenant_id) if filters else None
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                self._list_sql,
                {
                    "project": project,
                    "project_like": f"%{project.lower()}%" if project else "%",
                    "discipline": discipline,
                    "discipline_like": f"%{discipline.lower()}%" if discipline else "%",
                    "passed": passed,
                    "tenant_id": tenant_id,
                },
            )
            entries: list[ReportSummaryEntry] = []
            for row in rows.mappings():
                tenant_value = row.get("tenant_id")
                entries.append(
                    ReportSummaryEntry(
                        report_id=str(row["report_id"]),
                        request_id=str(row["request_id"]),
                        created_at=str(row["created_at"]),
                        passed=bool(row["passed"]),
                        issue_count=int(row["issue_count"]),
                        project_name=row["project_name"],
                        discipline=row["discipline"],
                        tenant_id=normalize_tenant_id(tenant_value),
                        outcome=_stored_outcome(row.get("outcome")),
                    )
                )
            return entries

    async def _peek_tenant_id_async(self, report_id: str) -> str | None:
        async with self._engine.connect() as conn:
            row = await conn.execute(self._peek_tenant_sql, {"report_id": report_id})
            mapping = row.mappings().first()
            if mapping is None:
                return None
            return normalize_tenant_id(mapping.get("tenant_id"))
