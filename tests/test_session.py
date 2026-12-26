from datetime import datetime, timedelta
from timeit import repeat
from podpointclient.errors import APIError, SessionError
from podpointclient.helpers.session import Session
import aiohttp
import asyncio
from aioresponses import aioresponses

from podpointclient.endpoints import API_BASE, API_BASE_URL, API_VERSION, AUTH, SESSIONS

import pytest

EMAIL: str = 'test@example.com'
PASSWORD: str = 'passw0rd!'

@pytest.mark.asyncio
async def test_create_happy_path(aiohttp_client):
    session_response = {
        "sessions": {
            "id": "5678",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            session = Session(email='test@example.com', password='foo',access_token='1234', session=session)
            assert session.user_id is None
            assert session.session_id is None
           
            assert await session.create() is True
            assert session.user_id == '1234'
            assert session.session_id == '5678'

@pytest.mark.asyncio
async def test_create_stores_an_int_user_id_as_a_string():
    session_response = {"sessions": {"id": "5678", "user_id": 1234}}

    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            session = Session(email='test@example.com', password='foo',access_token='1234', session=session)
            assert await session.create() is True
            assert session.user_id == '1234'

async def test_session_401_error():
    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', status=401, body="bar error")

        async with aiohttp.ClientSession() as session:
            session = Session(email='test@example.com', password='foo',access_token='1234', session=session)

            with pytest.raises(SessionError) as exc_info:   
                await session.create()

            assert "Session Error (401) - <non-JSON body omitted, 9 characters>" in str(exc_info.value)

async def test_session_json_error():
    session_response = {
        "sessions": {
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            session = Session(email='test@example.com', password='foo',access_token='1234', session=session)

            with pytest.raises(APIError) as exc_info:   
                await session.create()

            assert "Error processing session response (200). (KeyError)" in str(exc_info.value)
            assert "'id'" not in str(exc_info.value)
            assert exc_info.value.__cause__ is None
            assert not isinstance(exc_info.value, SessionError)
            assert exc_info.value.status == 200
            assert session.user_id is None
            assert session.session_id is None


async def test_session_null_user_id():
    session_response = {
        "sessions": {
            "id": "5678",
            "user_id": None,
        }
    }

    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as http_session:
            session = Session(email='test@example.com', password='foo', access_token='1234', session=http_session)

            with pytest.raises(APIError) as exc_info:
                await session.create()

            assert not isinstance(exc_info.value, SessionError)
            assert exc_info.value.status == 200
            assert session.user_id is None
            assert session.session_id is None
            assert session.user_id is None


def test_session_error_keeps_the_status():
    assert SessionError(503, "unavailable").status == 503


@pytest.mark.parametrize("bad_user_id", [None, True, False, "", ".", "..", "   ", " . ", [], {}])
async def test_session_rejects_invalid_user_id(bad_user_id):
    session_response = {
        "sessions": {
            "id": "5678",
            "user_id": bad_user_id,
        }
    }

    with aioresponses() as m:
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as http_session:
            session = Session(email='test@example.com', password='foo', access_token='1234', session=http_session)

            with pytest.raises(APIError) as exc_info:
                await session.create()

            assert not isinstance(exc_info.value, SessionError)
            assert exc_info.value.status == 200
            assert session.user_id is None
            assert session.session_id is None
