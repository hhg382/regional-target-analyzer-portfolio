from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

KAKAO_SDK_SOURCE = "https://dapi.kakao.com"
KAKAO_CDN_SOURCES = (
    "http://*.daumcdn.net",
    "https://*.daumcdn.net",
    "http://*.kakaocdn.net",
    "https://*.kakaocdn.net",
)

_KAKAO_EXTERNAL_SOURCES = " ".join((KAKAO_SDK_SOURCE, *KAKAO_CDN_SOURCES))
_KAKAO_CDN_SOURCES = " ".join(KAKAO_CDN_SOURCES)

# Kakao Maps loads its bootstrap from dapi.kakao.com and then loads scripts,
# styles, tiles, images, and fonts from provider-controlled CDN subdomains.
# Keep the wildcard hosts so a CDN host migration does not break the desktop map.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        f"script-src 'self' 'unsafe-inline' 'unsafe-eval' {_KAKAO_EXTERNAL_SOURCES}",
        f"style-src 'self' 'unsafe-inline' {_KAKAO_CDN_SOURCES}",
        f"img-src 'self' data: blob: {_KAKAO_CDN_SOURCES}",
        f"font-src 'self' data: {_KAKAO_CDN_SOURCES}",
        f"connect-src 'self' {_KAKAO_EXTERNAL_SOURCES}",
        "worker-src 'self' blob:",
    )
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
