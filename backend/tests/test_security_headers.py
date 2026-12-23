from __future__ import annotations

from app.security_headers import (
    CONTENT_SECURITY_POLICY,
    KAKAO_CDN_SOURCES,
    SecurityHeadersMiddleware,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _directive(name: str) -> str:
    return next(part.strip() for part in CONTENT_SECURITY_POLICY.split(";") if part.strip().startswith(f"{name} "))


def test_kakao_cdn_wildcards_are_allowed_for_every_sdk_resource_type() -> None:
    for directive_name in ("script-src", "style-src", "img-src", "font-src", "connect-src"):
        directive = _directive(directive_name)
        for source in KAKAO_CDN_SOURCES:
            assert source in directive

    assert "https://dapi.kakao.com" in _directive("script-src")
    assert "https://dapi.kakao.com" in _directive("connect-src")


def test_security_headers_are_added_to_desktop_responses() -> None:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
