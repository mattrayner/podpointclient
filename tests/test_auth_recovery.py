"""Tests for token expiry, and recovery from rejected tokens and temporary failures"""
import asyncio
from datetime import datetime, timedelta, timezone

import aiohttp
from aioresponses import aioresponses
import pytest

from podpointclient.endpoints import (
    API_BASE_URL, GOOGLE_BASE_URL, GOOGLE_TOKEN_BASE_URL, PASSWORD_VERIFY, SESSIONS, TOKEN,
)
from podpointclient.helpers.auth import Auth

EMAIL = "test@example.com"
PASSWORD = "passw0rd!"
SIGN_IN = f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}"
REFRESH = f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}"
SESSION = f"{API_BASE_URL}{SESSIONS}"
SESSION_OK = {"sessions": {"id": "session", "user_id": "1234"}}


def sign_in_payload(token="first", expires_in="3600"):
    return {"idToken": token, "refreshToken": "refresh", "expiresIn": expires_in}


def refresh_payload(token="second"):
    return {"id_token": token, "refresh_token": "refresh", "expires_in": "3600"}


@pytest.mark.parametrize("expires_in,usable", [
    ("3600", 3540), ("120", 60), ("60", 30), ("10", 5), ("2", 1),
])
async def test_expiry_is_aware_with_a_margin(expires_in, usable):
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload(expires_in=expires_in))
        m.post(SESSION, payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            before = datetime.now(timezone.utc)
            await auth.async_update_access_token()

    assert auth.access_token_expiry.utcoffset() == timedelta(0)
    lasts = (auth.access_token_expiry - before).total_seconds()
    assert usable <= lasts < usable + 5
    assert auth.check_access_token() is True


@pytest.mark.parametrize("offset,valid", [(10, True), (-10, False)])
@pytest.mark.parametrize("now", [datetime.now, lambda: datetime.now(timezone.utc)])
async def test_naive_and_aware_expiry_values_are_accepted(offset, valid, now):
    auth = Auth(EMAIL, PASSWORD, session=None)
    auth.access_token = "token"
    auth.access_token_expiry = now() + timedelta(minutes=offset)

    assert auth.check_access_token() is valid
