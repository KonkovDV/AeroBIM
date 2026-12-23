"""A local launch without Redis checks a package submitted from the page."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from customer_files import Item, model_file, pdf_file
from fastapi.testclient import TestClient

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import RequirementSource, ValidationRequest
from aerobim.infrastructure.adapters.local_analyze_job_queue import LocalAnalyzeJobQueue
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app

_SUBMIT = "/v1/analyze/project-package/submit"
_TOKEN = "local-queue-test-token-0123456789"


def _settings(storage: Path, **changes: object) -> Settings:
    values: dict[str, object] = {
        "application_name": "local-queue-test",
        "environment": "development",
        "host": "127.0.0.1",
        "port": 8080,
        "storage_dir": storage,
        "debug": False,
        "signoff_profile": "development",
        "allow_anonymous_dev": True,
    }
    return Settings(**(values | changes))  # type: ignore[arg-type]


class _Log:
    def __init__(self) -> None:
        self.errors: list[dict[str, object]] = []

    def info(self, message: str, **context: object) -> None: ...

    def warning(self, message: str, **context: object) -> None: ...

    def debug(self, message: str, **context: object) -> None: ...

    def error(self, message: str, **context: object) -> None:
        self.errors.append({"message": message, **context})


def _request(name: str) -> ValidationRequest:
    return ValidationRequest(
        request_id=name, ifc_path=None, requirement_source=RequirementSource(text=name)
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, True),
        ({"signoff_profile": "customer_pilot_demo"}, True),
        ({"redis_url": "redis://127.0.0.1:6379/0"}, False),
        ({"signoff_profile": "customer_pilot"}, False),
        ({"signoff_profile": "production"}, False),
        ({"environment": "production"}, False),
    ],
)
def test_only_a_local_launch_without_redis_analyzes_in_the_api_process(
    tmp_path: Path, changes: dict[str, object], expected: bool
) -> None:
    assert _settings(tmp_path, **changes).runs_analyze_jobs_in_process is expected


def test_package_submitted_from_the_page_is_checked_without_redis(tmp_path: Path) -> None:
    model_file(tmp_path / "дом.ifc", [Item("IfcWall", name="Стена 1", mark="СТ-1", width=200)])
    pdf_file(tmp_path / "план.pdf", ["СТ-1 толщина 250 мм"])

    with TestClient(create_http_app(bootstrap_container(_settings(tmp_path)))) as client:
        accepted = client.post(
            _SUBMIT, json={"ifc_path": "дом.ifc", "drawings": [{"path": "план.pdf"}]}
        )
        assert accepted.status_code == 202, accepted.text
        job = accepted.json()
        assert job["status"] == "queued"

        deadline = time.monotonic() + 40
        while job["status"] in {"queued", "running"} and time.monotonic() < deadline:
            time.sleep(0.05)
            job = client.get(job["status_url"]).json()
        assert job["status"] == "succeeded", job

        report = client.get(job["report_url"]).json()
    found = [issue["message"] for issue in report["issues"] if "СТ-1" in issue["message"]]
    assert any("250" in message and "200" in message for message in found), found


def test_customer_contour_still_refuses_a_job_without_redis(tmp_path: Path) -> None:
    model_file(tmp_path / "дом.ifc", [Item("IfcWall", name="СТ-1", width=200)])
    container = bootstrap_container(
        _settings(
            tmp_path,
            signoff_profile="customer_pilot",
            api_bearer_token=_TOKEN,
            allow_anonymous_dev=False,
            api_tenant_id="pilot-tenant",
        )
    )
    with TestClient(create_http_app(container)) as client:
        refused = client.post(
            _SUBMIT,
            json={"ifc_path": "дом.ifc"},
            headers={"Authorization": f"Bearer {_TOKEN}"},
        )
    assert refused.status_code == 503, refused.text
    jobs = container.resolve(Tokens.ANALYZE_PROJECT_PACKAGE_JOB_STORE)._jobs
    assert [job.error_message for job in jobs.values()] == ["durable_queue_unavailable"]


def test_packages_are_checked_one_at_a_time_and_a_crash_does_not_stop_the_queue() -> None:
    running = 0
    most_at_once = 0
    done: list[str] = []
    guard = threading.Lock()
    finished = threading.Event()

    def run_job(job_id: str, _request: ValidationRequest) -> None:
        nonlocal running, most_at_once
        with guard:
            running += 1
            most_at_once = max(most_at_once, running)
        time.sleep(0.01)
        with guard:
            running -= 1
            done.append(job_id)
        if job_id == "2":
            raise OSError("диск заполнен")
        if job_id == "4":
            finished.set()

    log = _Log()
    queue = LocalAnalyzeJobQueue(run_job, log)
    for name in ("1", "2", "3", "4"):
        queue.enqueue(name, _request(name))

    assert finished.wait(timeout=10)
    assert done == ["1", "2", "3", "4"]
    assert most_at_once == 1
    assert [entry["job_id"] for entry in log.errors] == ["2"]
