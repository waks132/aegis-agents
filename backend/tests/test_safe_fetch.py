from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.services.safe_fetch import SafeFetcher


@pytest.mark.asyncio
async def test_rejects_non_https():
    with pytest.raises(HTTPException) as exc:
        await SafeFetcher().fetch_text("http://example.com")
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_blocks_loopback():
    with pytest.raises(HTTPException) as exc:
        await SafeFetcher().fetch_text("https://localhost/secret")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_blocks_private_ip():
    with pytest.raises(HTTPException) as exc:
        await SafeFetcher().fetch_text("https://127.0.0.1/admin")
    assert exc.value.status_code == 403
