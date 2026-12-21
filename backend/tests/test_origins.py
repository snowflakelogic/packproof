import httpx
import pytest
from pydantic import ValidationError

from app.main import create_app
from app.settings import WebSettings

ORIGIN = "https://review.example.org"


def test_invalid_origins_fail_closed():
    for origin in (
        "*",
        "null",
        "http://review.example.org",
        "https://*.example.org",
        ORIGIN + "/path",
        ORIGIN + "/",
        ORIGIN + "?query",
        ORIGIN + "#fragment",
        "https://account@review.example.org",
        ORIGIN + ",https://other.example.org",
    ):
        with pytest.raises(ValidationError):
            WebSettings(_env_file=None, frontend_origin=origin)


@pytest.mark.anyio
async def test_exact_origin_preflight_and_bearer_protection():
    api = create_app(WebSettings(_env_file=None, frontend_origin=ORIGIN))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="https://api.example.org"
    ) as client:
        headers = {
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        }
        allowed = await client.options("/api/v1/artworks", headers=headers)
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == ORIGIN
        assert "access-control-allow-credentials" not in allowed.headers
        for change in (
            {"Origin": ORIGIN + ".invalid"},
            {"Origin": "null"},
            {"Access-Control-Request-Method": "DELETE"},
            {"Access-Control-Request-Headers": "X-Other"},
        ):
            assert (
                await client.options("/api/v1/artworks", headers=headers | change)
            ).status_code == 400
        protected = await client.get("/api/v1/dashboard", headers={"Origin": ORIGIN})
        assert protected.status_code == 401
        assert protected.headers["access-control-allow-origin"] == ORIGIN
        assert (
            "Content-Disposition" in protected.headers["access-control-expose-headers"]
        )
        health = await client.get(
            "/api/health", headers={"Origin": ORIGIN + ".invalid"}
        )
        assert health.json() == {"status": "ok"}
        assert "access-control-allow-origin" not in health.headers


@pytest.mark.anyio
async def test_no_cors_without_an_explicit_origin():
    api = create_app(WebSettings(_env_file=None, frontend_origin=None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="https://api.example.org"
    ) as client:
        response = await client.get("/health", headers={"Origin": ORIGIN})
        assert response.status_code == 200
        assert "access-control-allow-origin" not in response.headers
