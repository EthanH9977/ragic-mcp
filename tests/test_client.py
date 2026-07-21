"""Offline unit tests — verify URL & param assembly without hitting Ragic."""

from __future__ import annotations

import httpx
import pytest

from ragic_mcp.client import RagicClient

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _client_with(transport: httpx.MockTransport) -> RagicClient:
    c = RagicClient("www.ragic.com", "demo", "TESTKEY")
    c._transport = transport  # type: ignore[attr-defined]
    return c


@pytest.mark.asyncio
async def test_list_records_builds_where_params(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"1": {"_ragicId": 1}})

    transport = httpx.MockTransport(handler)

    # Save original before patching to avoid infinite recursion
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: _REAL_ASYNC_CLIENT(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}),
    )

    c = RagicClient("www.ragic.com", "demo", "TESTKEY")
    out = await c.list_records(
        "sales",
        "1",
        where=[
            {"field_id": "1000001", "op": "eq", "value": "Acme"},
            {"field_id": "105", "op": "gte", "value": "2026/01/01"},
        ],
        limit=5,
        naming="EID",
    )

    assert "https://www.ragic.com/demo/sales/1" in captured["url"]
    assert "where=1000001%2Ceq%2CAcme" in captured["url"]
    assert "where=105%2Cgte%2C2026%2F01%2F01" in captured["url"]
    assert "naming=EID" in captured["url"]
    assert captured["auth"] == "Basic TESTKEY"
    assert out == {"1": {"_ragicId": 1}}


@pytest.mark.asyncio
async def test_create_record_posts_json(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"_ragicId": 999})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: _REAL_ASYNC_CLIENT(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}),
    )

    c = RagicClient("www.ragic.com", "demo", "TESTKEY")
    out = await c.create_record("sales", "1", {"2000123": "Acme"})

    assert captured["method"] == "POST"
    assert "doFormula=true" in captured["url"]
    assert "doDefaultValue=true" in captured["url"]
    assert "2000123" in captured["body"] and "Acme" in captured["body"]
    assert out["_ragicId"] == 999


@pytest.mark.asyncio
async def test_delete_record(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        return httpx.Response(200, text="")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: _REAL_ASYNC_CLIENT(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}),
    )

    c = RagicClient("www.ragic.com", "demo", "TESTKEY")
    out = await c.delete_record("sales", "1", 7)

    assert captured["method"] == "DELETE"
    assert "/sales/1/7" in captured["url"]
    assert out == {"status": "ok"}
