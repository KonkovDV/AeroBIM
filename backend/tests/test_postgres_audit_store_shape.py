"""PostgresAuditStore against a stand-in SQLAlchemy, so CI covers it without a server.

SQLAlchemy is an optional extra and CI runs no Postgres. Two faults kept the
store from working on a real server and are pinned here: a pooled connection
reused across the event loops that ``_run_coro`` opens per call, and list
parameters that only appear in ``IS NULL`` and so have no type for asyncpg.

The index also carries the package outcome (audit 1.2), with the same deploy
rule as ``tenant_id``: added at boot, or required from a DML-only role.
"""

from __future__ import annotations

import re
import sys
import tempfile
import types
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aerobim.domain.models import ValidationReport, ValidationSummary
from aerobim.domain.package_outcome import PackageOutcome, summary_passed_from_outcome
from aerobim.infrastructure.adapters.filesystem_audit_store import FilesystemAuditStore

_TABLE_COLUMNS = (
    "report_id",
    "request_id",
    "created_at",
    "passed",
    "issue_count",
    "project_name",
    "discipline",
    "tenant_id",
)


class _NullPool:
    """Stand-in for ``sqlalchemy.pool.NullPool``."""


class _Sql:
    def __init__(self, text: str) -> None:
        self.text = text

    def __str__(self) -> str:
        return self.text


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def mappings(self) -> _Result:
        return self

    def __iter__(self) -> Iterator[Any]:
        return iter(self._rows)


class _Server:
    """Answers the statements the store sends; filters are not evaluated."""

    def __init__(self, columns: tuple[str, ...]) -> None:
        self.columns = set(columns)
        self.rows: dict[str, dict[str, Any]] = {}
        self.statements: list[tuple[str, dict[str, Any] | None]] = []

    async def run_sync(self, _create_all: object) -> None:
        self.columns |= set(_TABLE_COLUMNS)

    async def execute(self, statement: _Sql, params: dict[str, Any] | None = None) -> _Result:
        sql = str(statement)
        self.statements.append((sql, params))
        if "information_schema.columns" in sql:
            assert params is not None
            return _Result([(1,)] if params["column"] in self.columns else [])
        if sql.lstrip().startswith("ALTER TABLE"):
            match = re.search(r"IF NOT EXISTS (\w+)", sql)
            assert match is not None
            self.columns.add(match.group(1))
            return _Result([])
        if "INSERT INTO reports" in sql:
            assert params is not None
            self.rows[params["report_id"]] = dict(params)
            return _Result([])
        if sql.startswith("SELECT tenant_id FROM reports"):
            assert params is not None
            row = self.rows.get(params["report_id"])
            return _Result([{"tenant_id": row["tenant_id"]}] if row else [])
        if "FROM reports" in sql:
            return _Result([dict(row) for row in self.rows.values()])
        raise AssertionError(f"unexpected statement: {sql}")


class _Engine:
    def __init__(self, server: _Server, url: str, kwargs: dict[str, Any]) -> None:
        self.server = server
        self.url = url
        self.kwargs = kwargs

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[_Server]:
        yield self.server

    def begin(self) -> AbstractAsyncContextManager[_Server]:
        return self._session()

    def connect(self) -> AbstractAsyncContextManager[_Server]:
        return self._session()


def _install_fake_sqlalchemy(
    monkeypatch: pytest.MonkeyPatch, server: _Server, engines: list[_Engine]
) -> None:
    def create_async_engine(url: str, **kwargs: Any) -> _Engine:
        engine = _Engine(server, url, kwargs)
        engines.append(engine)
        return engine

    def _anything(*_args: object, **_kwargs: object) -> object:
        return object()

    class _MetaData:
        def create_all(self, *_args: object) -> None:
            return None

    modules: dict[str, dict[str, object]] = {
        "sqlalchemy": {
            "Boolean": _anything,
            "Column": _anything,
            "Integer": _anything,
            "String": _anything,
            "Table": _anything,
            "MetaData": _MetaData,
            "text": _Sql,
        },
        "sqlalchemy.ext": {},
        "sqlalchemy.ext.asyncio": {"create_async_engine": create_async_engine},
        "sqlalchemy.pool": {"NullPool": _NullPool},
    }
    for name, attributes in modules.items():
        module = types.ModuleType(name)
        for attribute, value in attributes.items():
            setattr(module, attribute, value)
        monkeypatch.setitem(sys.modules, name, module)


def _report(index: int, outcome: PackageOutcome | None = None) -> ValidationReport:
    return ValidationReport(
        report_id=f"{index:032x}",
        request_id=f"req-{index}",
        ifc_path=None,
        created_at=datetime(2026, 12, 3, 0, index, tzinfo=UTC).isoformat(),
        requirements=(),
        issues=(),
        summary=ValidationSummary(
            requirement_count=0,
            issue_count=0,
            error_count=0,
            warning_count=0,
            passed=outcome is not None and summary_passed_from_outcome(outcome),
            outcome=outcome,
        ),
        tenant_id="acme",
    )


def _make_store(
    monkeypatch: pytest.MonkeyPatch,
    storage: Path,
    *,
    columns: tuple[str, ...] = (),
    apply_ddl: bool = True,
) -> tuple[Any, _Server, list[_Engine]]:
    from aerobim.infrastructure.adapters.postgres_audit_store import PostgresAuditStore

    server = _Server(columns)
    engines: list[_Engine] = []
    _install_fake_sqlalchemy(monkeypatch, server, engines)
    pg_store = PostgresAuditStore(
        db_url="postgresql+asyncpg://x/y",
        payload_store=FilesystemAuditStore(storage),
        apply_ddl=apply_ddl,
    )
    return pg_store, server, engines


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Any, _Server, list[_Engine]]]:
    with tempfile.TemporaryDirectory() as tmp:
        yield _make_store(monkeypatch, Path(tmp))


def test_the_engine_keeps_no_connection_between_calls(
    store: tuple[Any, _Server, list[_Engine]],
) -> None:
    _store, _server, engines = store
    assert len(engines) == 1
    assert engines[0].kwargs.get("poolclass") is _NullPool


def test_every_parameter_tested_for_null_has_a_type(
    store: tuple[Any, _Server, list[_Engine]],
) -> None:
    pg_store, server, _engines = store
    pg_store.save(_report(1))
    pg_store.list_reports(None)
    list_sql = next(sql for sql, _ in server.statements if "ORDER BY created_at" in sql)
    untyped = re.findall(r"(?<!CAST\()(:\w+) IS NULL", list_sql)
    assert untyped == []
    assert re.findall(r"CAST\((:\w+) AS \w+\) IS NULL", list_sql) == [
        ":project",
        ":discipline",
        ":passed",
        ":tenant_id",
    ]


def test_save_list_and_peek_go_through_the_index(
    store: tuple[Any, _Server, list[_Engine]],
) -> None:
    pg_store, server, _engines = store
    pg_store.save(_report(1))
    pg_store.save(_report(2))
    entries = pg_store.list_reports(None)
    assert sorted(entry.report_id for entry in entries) == [f"{1:032x}", f"{2:032x}"]
    assert pg_store.peek_tenant_id(f"{1:032x}") == "acme"
    assert any("INSERT INTO reports" in sql for sql, _ in server.statements)


def test_the_index_carries_the_outcome_of_every_report(
    store: tuple[Any, _Server, list[_Engine]],
) -> None:
    pg_store, server, _engines = store
    outcomes: list[PackageOutcome | None] = [None, *PackageOutcome]
    for index, outcome in enumerate(outcomes, start=1):
        pg_store.save(_report(index, outcome))
    stored = {row["report_id"]: row["outcome"] for row in server.rows.values()}
    assert stored == {
        f"{index:032x}": (None if outcome is None else outcome.value)
        for index, outcome in enumerate(outcomes, start=1)
    }
    listed = {entry.report_id: entry.outcome for entry in pg_store.list_reports(None)}
    assert listed == {f"{index:032x}": outcome for index, outcome in enumerate(outcomes, start=1)}


def test_an_unknown_stored_outcome_reads_as_unknown(
    store: tuple[Any, _Server, list[_Engine]],
) -> None:
    pg_store, server, _engines = store
    pg_store.save(_report(1, PackageOutcome.FAILED))
    server.rows[f"{1:032x}"]["outcome"] = "maybe"
    assert [entry.outcome for entry in pg_store.list_reports(None)] == [None]


def test_boot_adds_the_outcome_column_and_a_dml_only_role_needs_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aerobim.infrastructure.adapters.postgres_audit_store import (
        MISSING_OUTCOME_MSG,
        REPORTS_OUTCOME_DDL,
    )

    with tempfile.TemporaryDirectory() as tmp:
        _store, server, _engines = _make_store(monkeypatch, Path(tmp))
        assert REPORTS_OUTCOME_DDL in [sql for sql, _ in server.statements]
        with pytest.raises(RuntimeError, match="002_reports_outcome.sql"):
            _make_store(monkeypatch, Path(tmp), columns=_TABLE_COLUMNS, apply_ddl=False)
        _make_store(monkeypatch, Path(tmp), columns=(*_TABLE_COLUMNS, "outcome"), apply_ddl=False)
    assert "AEROBIM_POSTGRES_APPLY_DDL=0" in MISSING_OUTCOME_MSG


def test_the_deploy_sql_matches_the_boot_alter() -> None:
    from aerobim.infrastructure.adapters import postgres_audit_store

    sql_path = (
        Path(postgres_audit_store.__file__).resolve().parent.parent
        / "sql"
        / "002_reports_outcome.sql"
    )
    assert postgres_audit_store.REPORTS_OUTCOME_DDL in sql_path.read_text(encoding="utf-8")
