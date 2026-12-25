"""Tests for token expiry, and recovery from rejected tokens and temporary failures"""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import AsyncMock, patch

import aiohttp
from aioresponses import CallbackResult, aioresponses
import pytest

from podpointclient.client import PodPointClient

from podpointclient.endpoints import (
    API_BASE_URL, GOOGLE_BASE_URL, GOOGLE_TOKEN_BASE_URL, MOBILE_API_BASE_URL, PASSWORD_VERIFY,
    SESSIONS, TOKEN,
)
from podpointclient.errors import (
    APIError, ApiConnectionError, ApiServerError, ApiTimeoutError, AuthError, SessionError, SignInError
)
from podpointclient.helpers.api_wrapper import APIWrapper
from podpointclient.helpers.auth import Auth
from podpointclient.pod import Pod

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


PPID = "PSL-1"
CONTROLS = f"{MOBILE_API_BASE_URL}/smart-charging/delegated-controls/{PPID}"
LEGACY = f"{API_BASE_URL}/units/1/charge-override"
UNAUTHORIZED = {"status": 401, "payload": {"message": "Unauthorized"}}


def pod():
    return Pod(data={"unit_id": 1, "ppid": PPID})


def sent_tokens(mock, method, url):
    return [
        call.kwargs["headers"]["Authorization"]
        for key, calls in mock.requests.items()
        if key[0] == method and str(key[1]).startswith(url)
        for call in calls
    ]


def posts(mock, url):
    return sum(len(calls) for key, calls in mock.requests.items() if str(key[1]) == url)


@pytest.fixture(name="mock")
def mock_fixture():
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload())
        m.post(SESSION, payload=SESSION_OK, repeat=True)
        yield m


@pytest.fixture(name="client")
async def client_fixture():
    async with aiohttp.ClientSession() as session:
        yield PodPointClient(EMAIL, PASSWORD, session=session)


async def test_rejected_token_is_refreshed_and_the_read_retried(mock, client):
    mock.post(REFRESH, payload=refresh_payload())
    mock.get(CONTROLS, **UNAUTHORIZED)
    mock.get(CONTROLS, payload={"status": "ACTIVE"})

    assert await client.async_get_smart_charging_status(pod()) == "ACTIVE"
    assert sent_tokens(mock, "GET", CONTROLS) == ["Bearer first", "Bearer second"]


async def test_rejected_token_is_refreshed_and_the_write_retried(mock, client):
    mock.post(REFRESH, payload=refresh_payload())
    mock.patch(CONTROLS, **UNAUTHORIZED)
    mock.patch(CONTROLS, status=204)

    assert await client.async_set_smart_charging(pod(), enabled=True) is True
    assert sent_tokens(mock, "PATCH", CONTROLS) == ["Bearer first", "Bearer second"]


async def test_a_second_rejection_is_raised(mock, client):
    mock.post(REFRESH, payload=refresh_payload())
    mock.get(CONTROLS, repeat=True, **UNAUTHORIZED)

    with pytest.raises(APIError) as exc_info:
        await client.async_get_smart_charging_status(pod())

    assert type(exc_info.value) is APIError
    assert exc_info.value.status == 401
    assert len(sent_tokens(mock, "GET", CONTROLS)) == 2
    assert posts(mock, REFRESH) == 1


@pytest.mark.parametrize("failure", [
    {"status": 503, "body": "busy"},
    {"exception": aiohttp.ClientConnectionError()},
])
async def test_temporary_errors_do_not_refresh_the_token(mock, client, failure):
    mock.get(CONTROLS, **failure)

    with pytest.raises(ApiConnectionError):
        await client.async_get_smart_charging_status(pod())

    assert len(sent_tokens(mock, "GET", CONTROLS)) == 1
    assert posts(mock, REFRESH) == 0


async def test_concurrent_rejections_refresh_once(mock, client):
    mock.post(REFRESH, payload=refresh_payload(), repeat=True)

    def reject_old_token(_, **kwargs):
        rejected = kwargs["headers"]["Authorization"] == "Bearer first"
        return CallbackResult(status=401 if rejected else 204, payload={})

    mock.patch(CONTROLS, callback=reject_old_token, repeat=True)

    assert await asyncio.gather(*[
        client.async_set_smart_charging(pod(), enabled=True) for _ in range(3)
    ]) == [True, True, True]
    assert posts(mock, REFRESH) == 1


@pytest.mark.parametrize("method,http_method,url", [
    ("async_delete_charge_override", "delete", LEGACY),
    ("async_get_charger_charge_overrides", "get",
     f"{MOBILE_API_BASE_URL}/chargers/{PPID}/charge-overrides"),
    ("async_get_smart_charging_status", "get", CONTROLS),
])
async def test_a_failed_sign_in_is_not_the_endpoints_rejection(method, http_method, url):
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload())
        m.post(SESSION, payload=SESSION_OK)
        m.post(REFRESH, payload=refresh_payload())
        # There is no session to be found for the new token
        m.post(SESSION, status=404, payload={})
        getattr(m, http_method)(url, **UNAUTHORIZED)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(EMAIL, PASSWORD, session=session)
            with pytest.raises(SignInError, match=r"Unable to sign in \(status 404\)") as exc_info:
                await getattr(client, method)(pod())

    assert exc_info.value.status == 404


@pytest.mark.parametrize("url", [SIGN_IN, CONTROLS])
async def test_a_blocked_page_which_is_not_utf_8(mock, client, url):
    page = {"status": 403, "body": b"<html>Acc\xe8s refus\xe9</html>", "content_type": "text/html"}
    if url == SIGN_IN:
        mock._matches.clear()
        mock.post(url, **page)
    else:
        mock.get(url, **page)

    with pytest.raises(ApiServerError) as exc_info:
        await client.async_get_smart_charging_status(pod())

    assert exc_info.value.status == 403


async def test_an_endpoint_which_always_rejects_only_refreshes_once_in_a_while(mock, client):
    mock.post(REFRESH, payload=refresh_payload("second"))
    mock.post(REFRESH, payload=refresh_payload("third"))
    mock.get(CONTROLS, repeat=True, **UNAUTHORIZED)

    async def poll():
        with pytest.raises(APIError) as exc_info:
            await client.async_get_smart_charging_status(pod())
        assert exc_info.value.status == 401

    with patch("podpointclient.helpers.auth.time") as clock:
        clock.monotonic.return_value = 1000.0
        await poll()
        clock.monotonic.return_value = 1299.0
        await poll()
        await poll()
        assert posts(mock, REFRESH) == 1
        assert posts(mock, SESSION) == 2

        clock.monotonic.return_value = 1300.0
        await poll()

    assert posts(mock, REFRESH) == 2
    assert sent_tokens(mock, "GET", CONTROLS) == [
        f"Bearer {token}"
        for token in ("first", "second", "second", "second", "second", "third")
    ]


async def test_rejected_credentials_after_a_401_do_not_trigger_a_403_fallback(mock, client):
    mock.put(LEGACY, **UNAUTHORIZED)
    mock.post(REFRESH, status=403, payload={"error": {"message": "USER_DISABLED"}})
    mock.post(SIGN_IN, status=403, payload={"error": {"message": "USER_DISABLED"}})

    with pytest.raises(AuthError):
        await client.async_set_charge_override(pod(), hours=1)

    assert not any("charge-overrides" in str(key[1]) for key in mock.requests)


@pytest.mark.parametrize("failure", [
    {"status": 503, "body": "busy"},
    {"status": 403, "body": "<html>Blocked</html>", "content_type": "text/html"},
    {"exception": aiohttp.ClientConnectionError()},
    {"exception": asyncio.TimeoutError()},
])
async def test_temporary_session_failure_keeps_the_new_token_and_old_session(failure):
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload())
        m.post(SESSION, payload=SESSION_OK)
        m.post(REFRESH, payload=refresh_payload())
        m.post(SESSION, **failure)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            await auth.async_update_access_token()
            first_session = auth.session
            auth.access_token_expiry = datetime.now(timezone.utc) - timedelta(minutes=1)

            assert await auth.async_update_access_token() is True

    assert auth.session is first_session
    assert auth.access_token == "second"
    assert auth.check_access_token() is True


async def test_first_session_failure_retries_only_the_session():
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload())
        m.post(SESSION, status=503, body="busy")
        m.post(SESSION, status=503, body="busy")
        m.post(SESSION, payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            for _ in range(2):
                with pytest.raises(ApiServerError):
                    await auth.async_update_access_token()
                assert auth.check_access_token() is False
                assert auth.user_id is None

            assert await auth.async_update_access_token() is True

        assert posts(m, SIGN_IN) == 1
        assert posts(m, REFRESH) == 0
    assert auth.user_id == "1234"
    assert auth.access_token == "first"
    assert auth.check_access_token() is True


@pytest.mark.parametrize("change", ["expired", "password"])
async def test_first_session_failure_signs_in_again_if_the_token_is_unusable(change):
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload(expires_in="0" if change == "expired" else "3600"))
        m.post(SESSION, status=503, body="busy")
        m.post(REFRESH, payload=refresh_payload())
        m.post(SESSION, payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            with pytest.raises(ApiServerError):
                await auth.async_update_access_token()
            if change == "password":
                auth.password = "changed"

            await auth.async_update_access_token()

    assert auth.access_token == "second"


async def test_rejected_session_still_raises_with_an_existing_session():
    with aioresponses() as m:
        m.post(SIGN_IN, payload=sign_in_payload())
        m.post(SESSION, payload=SESSION_OK)
        m.post(REFRESH, payload=refresh_payload())
        m.post(SESSION, status=401, body="nope")
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            await auth.async_update_access_token()
            auth.access_token_expiry = datetime.now(timezone.utc) - timedelta(minutes=1)

            with pytest.raises(SessionError):
                await auth.async_update_access_token()

    assert auth.check_access_token() is False


def http_date(**delta):
    return format_datetime(datetime.now(timezone.utc) + timedelta(**delta), usegmt=True)


@pytest.mark.parametrize("header,expected", [
    (None, None), ("0", 0), ("120", 120), (" 30 ", 30), ("86400", 3600), ("9" * 400, 3600),
    ("-5", None), ("1.5", None), ("nan", None), ("soon", None), ("", None),
    (http_date(minutes=-5), None), (http_date(days=2), 3600),
])
async def test_retry_after(header, expected):
    headers = {} if header is None else {"Retry-After": header}
    with aioresponses() as m:
        m.get("https://example.com/", status=429, body="slow down", headers=headers)
        async with aiohttp.ClientSession() as session:
            with pytest.raises(ApiServerError) as exc_info:
                await APIWrapper(session).get("https://example.com/", headers={})

    assert exc_info.value.retry_after == expected


async def test_retry_after_as_a_date():
    headers = {"Retry-After": http_date(seconds=90)}
    with aioresponses() as m:
        m.get("https://example.com/", status=503, body="busy", headers=headers)
        async with aiohttp.ClientSession() as session:
            with pytest.raises(ApiServerError) as exc_info:
                await APIWrapper(session).get("https://example.com/", headers={})

    assert 80 < exc_info.value.retry_after <= 90


@pytest.mark.parametrize("kwargs,expected", [({}, 10), ({"timeout": 25}, 25)])
async def test_timeout_is_used_for_every_request(mock, kwargs, expected):
    mock.get(CONTROLS, payload={"status": "ACTIVE"})
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(EMAIL, PASSWORD, session=session, **kwargs)
        await client.async_get_smart_charging_status(pod())

    totals = [call.kwargs["timeout"].total for calls in mock.requests.values() for call in calls]
    assert totals == [expected] * 3


@pytest.mark.parametrize("status,exception_class", [
    (400, None), (401, None), (403, None), (422, None),
    (302, APIError), (404, APIError), (410, APIError), (408, ApiServerError),
])
@pytest.mark.parametrize("url,rejection", [(SIGN_IN, AuthError), (SESSION, SessionError)])
async def test_only_rejections_blame_the_credentials(url, rejection, status, exception_class):
    with aioresponses() as m:
        m.post(url, status=status, payload={"error": {"message": "NO"}})
        m.post(SIGN_IN, payload=sign_in_payload())
        async with aiohttp.ClientSession() as session:
            with pytest.raises(APIError) as exc_info:
                await Auth(EMAIL, PASSWORD, session).async_update_access_token()

    assert type(exc_info.value) is (exception_class or rejection)
    assert exc_info.value.status == status


@pytest.mark.parametrize("message", [
    "API key not valid. Please pass a valid API key.",
    "API key expired. Please renew the API key.",
])
async def test_bad_api_key_keeps_the_refresh_token(message):
    payload = {"error": {"code": 400, "message": message, "status": "INVALID_ARGUMENT"}}
    with aioresponses() as m:
        m.post(REFRESH, status=400, payload=payload)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, refresh_token="saved")
            with pytest.raises(APIError) as exc_info:
                await auth.async_update_access_token()

        assert posts(m, SIGN_IN) == 0
    assert type(exc_info.value) is APIError
    assert exc_info.value.status == 400
    assert auth.refresh_token == "saved"


@pytest.mark.parametrize("failure", [asyncio.TimeoutError(), aiohttp.ServerTimeoutError()])
async def test_a_timeout_reading_a_writes_reply(mock, client, failure):
    mock.put(LEGACY, payload={})

    with patch.object(aiohttp.ClientResponse, "json", side_effect=failure), \
            patch.object(client.auth, "async_update_access_token", AsyncMock()), \
            patch.object(type(client.auth), "user_id", "1234"):
        with pytest.raises(ApiTimeoutError):
            await client.async_set_charge_override(pod(), hours=1)
