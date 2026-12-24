"""Upload quota + orphan reconciliation residual tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.core.security.upload_content import UPLOAD_MINIMAL_IFC_HEADER
from aerobim.core.security.upload_quota import (
    FilesystemUploadQuotaStore,
    UploadQuotaExceeded,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app


class UploadQuotaTests(unittest.TestCase):
    def test_count_quota_blocks_second_upload(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = FilesystemUploadQuotaStore(
                Path(temporary_directory),
                max_uploads_per_day=1,
                max_bytes_per_day=10_000,
            )
            store.assert_can_accept("t1", size_bytes=10)
            store.record("t1", size_bytes=10)
            with self.assertRaises(UploadQuotaExceeded):
                store.assert_can_accept("t1", size_bytes=10)

    def test_api_returns_429_when_quota_exceeded(self) -> None:
        try:
            from fastapi.testclient import TestClient
        except ModuleNotFoundError as exc:
            raise unittest.SkipTest("FastAPI/httpx not installed") from exc

        payload = UPLOAD_MINIMAL_IFC_HEADER
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                application_name="aerobim-test",
                environment="test",
                host="127.0.0.1",
                port=8080,
                storage_dir=Path(tmp),
                debug=True,
                max_uploads_per_tenant_day=1,
                allow_anonymous_dev=True,
            )
            container = bootstrap_container(settings)
            client = TestClient(create_http_app(container))
            first = client.post(
                "/v1/uploads",
                files={"file": ("a.ifc", payload, "application/octet-stream")},
            )
            self.assertEqual(first.status_code, 200, first.text)
            second = client.post(
                "/v1/uploads",
                files={"file": ("b.ifc", payload, "application/octet-stream")},
            )
            self.assertEqual(second.status_code, 429, second.text)


if __name__ == "__main__":
    unittest.main()
