from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_register_login_me_refresh(client):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "Sup3rSecret!", "full_name": "Bob"},
    )
    assert r.status_code == 201, r.text

    r = await client.post(
        "/api/v1/auth/login", json={"email": "bob@example.com", "password": "Sup3rSecret!"}
    )
    assert r.status_code == 200
    tokens = r.json()
    assert tokens["access_token"] and tokens["refresh_token"]

    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200
    assert r.json()["email"] == "bob@example.com"

    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["access_token"]


@pytest.mark.asyncio
async def test_duplicate_registration_is_generic(client):
    payload = {"email": "dup@example.com", "password": "Sup3rSecret!", "full_name": "Dup"}
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    r = await client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 400
    assert "could not be completed" in r.json()["detail"].lower()


@pytest.mark.asyncio
async def test_wrong_password_rejected(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "carol@example.com", "password": "Sup3rSecret!", "full_name": "Carol"},
    )
    r = await client.post("/api/v1/auth/login", json={"email": "carol@example.com", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_unknown_user_login_is_indistinguishable(client):
    r = await client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "whatever"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_account_lockout(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "lock@example.com", "password": "Sup3rSecret!", "full_name": "Lock"},
    )
    for _ in range(5):
        await client.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "bad"})
    # Even the correct password is now rejected while locked.
    r = await client.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "Sup3rSecret!"})
    assert r.status_code == 401
