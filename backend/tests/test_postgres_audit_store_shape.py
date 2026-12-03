"""PostgresAuditStore against a stand-in SQLAlchemy, so CI covers it without a server.

SQLAlchemy is an optional extra and CI runs no Postgres. Two faults kept the
store from working on a real server and are pinned here: a pooled connection
reused across the event loops that ``_run_coro`` opens per call, and list
parameters that only appear in ``IS NULL`` and so have no type for asyncpg.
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
            match = re.search(r"column_name = '(\w+)'", sql)
            assert match is not None
            return _Result([(1,)] if match.group(1) in self.columns else [])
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


def _report(index: int) -> ValidationReport:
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
            passed=False,
        ),
        tenant_id="acme",
    )


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Any, _Server, list[_Engine]]]:
    from aerobim.infrastructure.adapters.postgres_audit_store import PostgresAuditStore

    server = _Server(())
    engines: list[_Engine] = []
    _install_fake_sqlalchemy(monkeypatch, server, engines)
    with tempfile.TemporaryDirectory() as tmp:
        payload = FilesystemAuditStore(Path(tmp))
        pg_store = PostgresAuditStore(db_url="postgresql+asyncpg://x/y", payload_store=payload)
        yield pg_store, server, engines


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
