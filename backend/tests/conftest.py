"""Unit tests may use TestClient and mocks, never the developer's configured services."""
import httpx
import pytest


@pytest.fixture(autouse=True)
def offline_http(monkeypatch):
    async def unexpected_call(self, request):
        pytest.fail("Unexpected outbound HTTP request. Mock the provider in this test.")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unexpected_call)
