"""Кнопка показа: учебный дом на странице есть только в режиме разработки."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app
from aerobim.presentation.http.rate_limit import _RATE_LIMITED_POST_PREFIXES
from aerobim.presentation.http.routes.demo import demo_request

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "samples" / "packages"
HOUSE = PACKAGES / "house-with-errors"


def _route_paths(app: object) -> set[str]:
    paths: set[str] = set()

    def walk(routes: object) -> None:
        for route in routes:  # type: ignore[union-attr]
            inner = getattr(route, "original_router", None)
            if inner is not None:
                walk(inner.routes)
                continue
            nested = getattr(route, "routes", None)
            if nested is not None and not hasattr(route, "dependant"):
                walk(nested)
                continue
            path = getattr(route, "path", "")
            if path:
                paths.add(path)

    walk(app.routes)  # type: ignore[attr-defined]
    return paths


class DemoSeedFixtureTests(unittest.TestCase):
    def test_demo_posts_are_rate_limited_like_other_mutators(self) -> None:
        self.assertIn("/v1/demo/", _RATE_LIMITED_POST_PREFIXES)

    def test_the_button_checks_the_house_with_planted_errors(self) -> None:
        from fastapi.testclient import TestClient

        planted = json.loads((PACKAGES / "house-with-errors.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                application_name="aerobim-test",
                environment="test",
                host="127.0.0.1",
                port=8080,
                storage_dir=Path(tmp),
                debug=True,
                allow_anonymous_dev=True,
            )
            client = TestClient(create_http_app(bootstrap_container(settings)))
            response = client.post("/v1/demo/seed-fixture")
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            self.assertTrue(payload["fixture"])
            self.assertNotIn("passed", payload)
            self.assertRegex(str(payload["report_id"]), r"^[a-f0-9]{32}$")
            listed = client.get("/v1/reports").json()["reports"]
            self.assertIn(payload["report_id"], [row["report_id"] for row in listed])

            body = client.get(f"/v1/reports/{payload['report_id']}").json()
            self.assertFalse(body["summary"]["passed"])
            self.assertEqual(body["summary"]["outcome"], "failed")
            named = {(issue.get("remark") or {}).get("essence") for issue in body["issues"]}
            self.assertLessEqual({row["answer"] for row in planted["planted"]}, named)
            assets = [asset["asset_id"] for asset in body["drawing_assets"]]
            self.assertIn(payload["drawing_asset_id"], assets)

            model = client.get(f"/v1/reports/{payload['report_id']}/source/ifc")
            self.assertEqual(model.status_code, 200)
            self.assertIn(b"IFCEXTRUDEDAREASOLID", model.content)
            bcf = client.get(f"/v1/reports/{payload['report_id']}/export/bcf")
            self.assertEqual(bcf.status_code, 200)
            self.assertIn("/v1/demo/seed-fixture", _route_paths(client.app))
            self.assertNotIn("/v1/demo/seed-fixture", client.app.openapi().get("paths", {}))

    def test_seed_fixture_hidden_outside_dev(self) -> None:
        try:
            from fastapi.testclient import TestClient

        except ModuleNotFoundError as exc:
            raise unittest.SkipTest("FastAPI/httpx not installed") from exc

        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                application_name="aerobim-test",
                environment="production",
                host="127.0.0.1",
                port=8080,
                storage_dir=Path(tmp),
                debug=False,
                allow_anonymous_dev=False,
                api_bearer_token="unit-test-demo-seed-token-32chars",
            )
            client = TestClient(create_http_app(bootstrap_container(settings)))
            response = client.post(
                "/v1/demo/seed-fixture",
                headers={"Authorization": "Bearer unit-test-demo-seed-token-32chars"},
            )
            self.assertEqual(response.status_code, 404)
            self.assertNotIn("/v1/demo/seed-fixture", _route_paths(client.app))
            anonymous = client.post("/v1/demo/seed-fixture")
            self.assertEqual(anonymous.status_code, 404)


class DemoFilesTests(unittest.TestCase):
    def test_files_are_copied_and_the_samples_stay_untouched(self) -> None:
        before = {path.name: path.read_bytes() for path in HOUSE.iterdir()}
        with tempfile.TemporaryDirectory() as tmp:
            request = demo_request(Path(tmp), ROOT)
            assert request.ifc_path is not None
            self.assertTrue(request.ifc_path.is_relative_to(tmp))
            self.assertEqual(len(request.other_documents), 4)
            self.assertEqual(request.drawing_sources[0].sheet_id, "Лист АР-5")
        self.assertEqual(before, {path.name: path.read_bytes() for path in HOUSE.iterdir()})

    def test_a_copy_without_samples_answers_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(FileNotFoundError):
            demo_request(Path(tmp), Path(tmp))


if __name__ == "__main__":
    unittest.main()
