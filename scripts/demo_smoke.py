"""Run a self-contained, API-key-free fixture workflow in a temporary directory."""
from __future__ import annotations

import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient


def main() -> None:
    with TemporaryDirectory(prefix="regional-target-demo-") as data_dir:
        os.environ["RTA_DATA_DIR"] = data_dir
        os.environ["RTA_ENABLE_NAVER_SEARCH"] = "0"
        from app.services.credentials import SecretStore

        # No environment, OS keyring or existing credentials may be used by the demo.
        with (
            patch.object(SecretStore, "_lookup_exact", return_value=None),
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                         side_effect=AssertionError("Fixture demo attempted an external HTTP request")) as network,
            patch.object(httpx.HTTPTransport, "handle_request",
                         side_effect=AssertionError("Fixture demo attempted an external HTTP request")) as sync_network,
        ):
            from app.main import app

            with TestClient(app) as client:
                assert client.get("/health").json()["status"] == "ok"
                response = client.post(
                    "/api/analysis",
                    json={
                        "sido": "경상북도",
                        "sigungu": "경산시",
                        "keywords": ["모터스", "전기스쿠터", "농기계"],
                        "mode": "fixture",
                        "include_naver": False,
                        "include_semas": True,
                        "include_kakao": False,
                    },
                )
                response.raise_for_status()
                result = response.json()
                assert result["summary"]["completeness_status"] == "fixture"
                assert result["summary"]["total_population"] > 0
                assert result["summary"]["business_count"] > 0
                run_id = result["run_id"]
                assert client.get(f"/api/analysis/{run_id}").status_code == 200
                for export in ("excel", "csv.zip", "geojson"):
                    exported = client.get(f"/api/analysis/{run_id}/export/{export}")
                    exported.raise_for_status()
                    assert exported.content
                network.assert_not_called()
                sync_network.assert_not_called()
                print(json.dumps({
                    "mode": "synthetic_fixture",
                    "population_rows": len(result["population"]),
                    "business_rows": len(result["businesses"]),
                    "external_api_calls": 0,
                    "exports": ["xlsx", "csv.zip", "geojson"],
                    "result": "PASS",
                }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
