from podpointclient.helpers.session import Session
from unittest.mock import patch
from podpointclient.errors import APIError, ApiConnectionError
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from podpointclient.errors import ApiConnectionError, ApiServerError, ApiTimeoutError, AuthError, MfaError, MfaInvalidCode, MfaRequired, SessionError
from podpointclient.helpers.auth import Auth
import aiohttp
import asyncio
from aioresponses import aioresponses
import logging

from podpointclient.endpoints import GOOGLE_BASE_URL, PASSWORD_VERIFY, API_BASE_URL, SESSIONS, GOOGLE_TOKEN_BASE_URL, TOKEN, MFA_FINALIZE, MFA_START

import pytest

EMAIL: str = 'test@example.com'
PASSWORD: str = 'passw0rd!'

def subject(session) -> Auth:
    return Auth(email=EMAIL, password=PASSWORD, session=session)

def complete_subject(session) -> Auth:
    auth = subject(session)
    auth.access_token = "1234"
    auth.access_token_expiry = datetime.now() + timedelta(minutes=10)

    return auth

def expired_subject(session) -> Auth:
    auth = complete_subject(session)
    auth.refresh_token = "1234"
    auth.access_token_expiry = datetime.now() - timedelta(minutes=10)

    return auth

async def test_access_token_valid():
    async with aiohttp.ClientSession() as session:
        auth = complete_subject(session)
    
        assert auth.check_access_token() is True

async def test_access_token_expired():
    async with aiohttp.ClientSession() as session:
        auth = expired_subject(session)
    
        assert auth.check_access_token() is False

async def test_access_token_not_set():
    async with aiohttp.ClientSession() as session:
        # No values set
        auth = subject(session)
        assert auth.check_access_token() is False

        # Not expired, but not set
        auth = subject(session)
        auth._access_token_expiry = datetime.now() + timedelta(minutes=10)
        assert auth.check_access_token() is False

        # Set but no exiry
        auth = subject(session)
        auth._access_token = "1234"
        assert auth.check_access_token() is False

@pytest.mark.asyncio
async def test_update_access_token_when_not_set(aiohttp_client):
    auth_response = {
        "expiresIn": "1234",
        "idToken": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            result = await auth.async_update_access_token()
            print(result)
            print(auth)

            assert result is True
            assert auth.access_token == "1234"
            assert auth.access_token_expiry > datetime.now(timezone.utc)

@pytest.mark.asyncio
async def test_auth_with_session_error(aiohttp_client):
    auth_response = {
        "expiresIn": "1234",
        "idToken": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "foo": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with pytest.raises(APIError) as exc_info:
                await auth.async_update_access_token()

            assert not isinstance(exc_info.value, (AuthError, SessionError))
            assert exc_info.value.status == 200
            assert auth.check_access_token() is False
            assert auth.user_id is None

@pytest.mark.asyncio
async def test_auth_with_auth_error(aiohttp_client):
    auth_response = {
        "expiresIn": "1234",
        "idToken": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "session": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', status=201, payload=auth_response)

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with pytest.raises(APIError) as e_info:
                await auth.async_update_access_token()

            assert not isinstance(e_info.value, AuthError)

@pytest.mark.asyncio
async def test_update_access_token_when_expired(aiohttp_client):
    auth_response = {
        "expiresIn": "1234",
        "idToken": "1234",
        "refreshToken": "1234"
    }
    refresh_response = {
        "access_token": "1234",
        "id_token": "1234",
        "refresh_token": "1234",
        "expires_in": "1234",
        "token_type": "Bearer",
        "user_id": "11111111-1111-1111-1111-11111111111"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload=refresh_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)
            assert auth.access_token_expiry < datetime.now()  # naive, set by the test

            m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
            m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

            result2 = await auth.async_update_access_token()
            assert result2 is True
            assert auth.access_token == "1234"
            assert auth.access_token_expiry > datetime.now(timezone.utc)

async def test_update_access_token_when_token_valid():
    async with aiohttp.ClientSession() as session:
        auth = complete_subject(session)
        assert await auth.async_update_access_token() is True

async def test_auth_401_error():
    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', status=401 , body="foo error")

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)

            with pytest.raises(AuthError) as exc_info:   
                await auth.async_update_access_token()

            assert "Auth Error (401) - <non-JSON body omitted, 9 characters>" in str(exc_info.value)

async def test_auth_json_error():
    # MISSING id_token ELEMENT
    refresh_response = {
        "access_token": "1234",
        "refresh_token": "1234",
        "expires_in": "1234",
        "token_type": "Bearer",
        "user_id": "11111111-1111-1111-1111-11111111111"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload=refresh_response)

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)

            with pytest.raises(APIError) as exc_info:   
                await auth.async_update_access_token()

            assert "Error processing access token response (200). (KeyError)" in str(exc_info.value)
            assert "id_token" not in str(exc_info.value)
            assert exc_info.value.__cause__ is None
            assert not isinstance(exc_info.value, AuthError)
            assert exc_info.value.status == 200

    # INVALID EXPIRES_IN
    refresh_response = {
        "access_token": "1234",
        "refresh_token": "1234",
        "id_token": "1234",
        "expires_in": "F14A3",
        "token_type": "Bearer",
        "user_id": "11111111-1111-1111-1111-11111111111"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload=refresh_response)

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)

            with pytest.raises(APIError) as exc_info:   
                await auth.async_update_access_token()

            assert "Error processing access token response (200). (ValueError)" in str(exc_info.value)
            assert "F14A3" not in str(exc_info.value)
            assert exc_info.value.__cause__ is None
            assert not isinstance(exc_info.value, AuthError)
            assert exc_info.value.status == 200


async def test_session_401_error():
    refresh_response = {
        "access_token": "1234",
        "id_token": "1234",
        "refresh_token": "1234",
        "expires_in": "1234",
        "token_type": "Bearer",
        "user_id": "11111111-1111-1111-1111-11111111111"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload=refresh_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', status=401, body="bar error")

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)

            with pytest.raises(SessionError) as exc_info:   
                await auth.async_update_access_token()

            assert "Session Error (401) - <non-JSON body omitted, 9 characters>" in str(exc_info.value)

async def test_session_json_error():
    refresh_response = {
        "access_token": "1234",
        "id_token": "1234",
        "refresh_token": "1234",
        "expires_in": "1234",
        "token_type": "Bearer",
        "user_id": "11111111-1111-1111-1111-11111111111"
    }
    session_response = {
        "sessions": {
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload=refresh_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)

            with pytest.raises(APIError) as exc_info:   
                await auth.async_update_access_token()

            assert "Error processing session response (200). (KeyError)" in str(exc_info.value)
            assert "'id'" not in str(exc_info.value)
            assert exc_info.value.__cause__ is None
            assert not isinstance(exc_info.value, SessionError)
            assert exc_info.value.status == 200

def test_auth_no_session():
    auth = Auth(email=EMAIL, password=PASSWORD, session=False)
    assert auth.user_id == None


async def test_sms_sign_in_and_restart(caplog):
    password_response = {
        "mfaPendingCredential": "pending-secret",
        "mfaInfo": [{"mfaEnrollmentId": "sms-factor", "phoneInfo": "+44******123"}],
    }
    token_response = {
        "id_token": "access-token-secret",
        "refresh_token": "rotated-token-secret",
        "expires_in": "3600",
    }
    session_response = {"sessions": {"id": "session", "user_id": "user"}}
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload=password_response)
        mock.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms-session-secret"}})
        mock.post(MFA_FINALIZE, status=400, payload={"error": {"message": "INVALID_CODE"}})
        mock.post(MFA_FINALIZE, payload={"refreshToken": "mfa-token-secret"})
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", payload=token_response, repeat=True)
        mock.post(f"{API_BASE_URL}{SESSIONS}", payload=session_response, repeat=True)

        with caplog.at_level(logging.DEBUG):
            async with aiohttp.ClientSession() as session:
                auth = Auth(EMAIL, PASSWORD, session, http_debug=True)
                with pytest.raises(MfaRequired):
                    await auth.async_update_access_token()
                assert auth.access_token is None
                await auth.async_start_mfa()

                with pytest.raises(MfaInvalidCode):
                    await auth.async_complete_mfa("000000")
                assert await auth.async_complete_mfa("012345") is True
                assert auth.user_id == "user"
                assert auth.refresh_token == "rotated-token-secret"

                on_refresh_token = MagicMock()
                restarted = Auth(
                    EMAIL, PASSWORD, session, refresh_token="previous-token",
                    on_refresh_token=on_refresh_token,
                )
                assert await asyncio.gather(
                    restarted.async_update_access_token(),
                    restarted.async_update_access_token(),
                ) == [True, True]
                on_refresh_token.assert_called_once_with("rotated-token-secret")
                assert restarted.user_id == "user"

        mock.assert_any_call(MFA_START, method="POST", json={
            "mfaPendingCredential": "pending-secret",
            "mfaEnrollmentId": "sms-factor",
            "phoneSignInInfo": {},
        }, timeout=aiohttp.ClientTimeout(total=10))
        mock.assert_any_call(MFA_FINALIZE, method="POST", json={
            "mfaPendingCredential": "pending-secret",
            "mfaEnrollmentId": "sms-factor",
            "phoneVerificationInfo": {"sessionInfo": "sms-session-secret", "code": "012345"},
        }, timeout=aiohttp.ClientTimeout(total=10))

    for secret in (PASSWORD, "pending-secret", "sms-session-secret", "012345",
                   "mfa-token-secret", "rotated-token-secret", "access-token-secret"):
        assert secret not in caplog.text


@pytest.mark.parametrize("mfa_info", [
    [],
    [{"mfaEnrollmentId": "totp-factor", "totpInfo": {}}],
    [{"mfaEnrollmentId": "one", "phoneInfo": "1"}, {"mfaEnrollmentId": "two", "phoneInfo": "2"}],
])
async def test_sign_in_requires_exactly_one_sms_factor(mfa_info):
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}',
               payload={"mfaPendingCredential": "pending", "mfaInfo": mfa_info})

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with pytest.raises(MfaError, match="Expected exactly one enrolled SMS factor"):
                await auth.async_update_access_token()

            with pytest.raises(MfaError, match="No pending two-step verification"):
                await auth.async_start_mfa()

async def test_mfa_calls_out_of_order():
    auth = Auth(email=EMAIL, password=PASSWORD, session=None)

    with pytest.raises(MfaError, match=r"\(400\) - No pending two-step verification"):
        await auth.async_start_mfa()

    with pytest.raises(MfaError, match=r"\(400\) - No active SMS challenge"):
        await auth.async_complete_mfa("012345")

def mfa_pending_subject(session) -> Auth:
    auth = subject(session)
    auth._prepare_mfa({
        "mfaPendingCredential": "pending",
        "mfaInfo": [{"mfaEnrollmentId": "sms-factor", "phoneInfo": "+44******123"}],
    })

    return auth

async def test_start_mfa_without_sms_session():
    with aioresponses() as m:
        m.post(MFA_START, payload={"phoneResponseInfo": {}})

        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)

            with pytest.raises(MfaError, match="Missing SMS session"):
                await auth.async_start_mfa()

            with pytest.raises(MfaError, match="No active SMS challenge"):
                await auth.async_complete_mfa("012345")

async def test_complete_mfa_without_refresh_token():
    with aioresponses() as m:
        m.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms-session"}})
        m.post(MFA_FINALIZE, payload={})

        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)
            await auth.async_start_mfa()

            with pytest.raises(MfaError, match="Missing refresh token after verification"):
                await auth.async_complete_mfa("012345")

            assert auth.refresh_token is None
            # The challenge is spent, so it cannot be retried
            with pytest.raises(MfaError, match="No active SMS challenge"):
                await auth.async_complete_mfa("012345")

@pytest.mark.parametrize("mock_kwargs, message", [
    ({"body": "not json"}, r"\(200\) - Invalid verification response"),
    ({"body": "<html>", "content_type": "text/html"}, r"\(200\) - Invalid verification response"),
    ({"status": 400, "body": "<html>", "content_type": "text/html"},
     r"\(400\) - Invalid verification response"),
    ({"status": 400, "payload": {"error": "INVALID_CODE"}},
     r"\(400\) - Verification request failed"),
    ({"payload": ["not", "a", "dict"]}, r"\(200\) - Invalid verification response"),
    ({"status": 400, "payload": {"error": {"message": "OTHER"}}},
     r"\(400\) - Verification request failed"),
    ({"exception": aiohttp.ClientConnectionError()},
     r"\(0\) - Could not contact the verification service"),
    ({"exception": asyncio.TimeoutError()},
     r"\(0\) - Could not contact the verification service"),
])
async def test_mfa_request_errors(mock_kwargs, message):
    with aioresponses() as m:
        m.post(MFA_START, **mock_kwargs)

        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)

            with pytest.raises(MfaError, match=message) as exc_info:
                await auth.async_start_mfa()

            assert not isinstance(exc_info.value, MfaInvalidCode)

async def test_auth_connection_error():
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', exception=aiohttp.ClientConnectionError())

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with pytest.raises(ApiConnectionError):
                await auth.async_update_access_token()

            assert auth.access_token is None

async def test_error_response_body_logged_with_http_debug(caplog):
    # The API wrapper raises on error statuses first, so a 201 reaches Auth's own handler
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', status=201, body="debug body")

        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, http_debug=True)

            with caplog.at_level(logging.DEBUG):
                with pytest.raises(APIError, match=r"\(201\) - <non-JSON body omitted"):
                    await auth.async_update_access_token()

            assert "Non-JSON error body (application/json): <non-JSON body omitted, 10 characters>" in caplog.messages
            assert "debug body" not in caplog.text


def _token(refresh_token):
    return {"id_token": "access", "refresh_token": refresh_token, "expires_in": "3600"}


SESSION_OK = {"sessions": {"id": "session", "user_id": "user"}}


async def test_unrotated_token_is_reported_after_sms_sign_in():
    callback = MagicMock()
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload={
            "mfaPendingCredential": "pending",
            "mfaInfo": [{"mfaEnrollmentId": "factor", "phoneInfo": "+44"}],
        })
        mock.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms"}})
        mock.post(MFA_FINALIZE, payload={"refreshToken": "same"})
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", payload=_token("same"))
        mock.post(f"{API_BASE_URL}{SESSIONS}", payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, on_refresh_token=callback)
            with pytest.raises(MfaRequired):
                await auth.async_update_access_token()
            await auth.async_start_mfa()
            await auth.async_complete_mfa("1")

    callback.assert_called_once_with("same")


async def test_rejected_refresh_token_falls_back_to_password():
    callback = MagicMock(side_effect=RuntimeError("storage failed"))
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", status=400, body="INVALID_REFRESH_TOKEN")
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload={
            "idToken": "access", "refreshToken": "new", "expiresIn": "3600",
        })
        mock.post(f"{API_BASE_URL}{SESSIONS}", payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, refresh_token="revoked",
                        on_refresh_token=callback)
            assert await auth.async_update_access_token() is True

    callback.assert_called_once_with("new")


async def test_missing_refresh_token_is_not_reported():
    callback = MagicMock()
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", payload=_token(None))
        mock.post(f"{API_BASE_URL}{SESSIONS}", payload=SESSION_OK)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, refresh_token="saved",
                        on_refresh_token=callback)
            assert await auth.async_update_access_token() is True

    callback.assert_not_called()


async def test_server_error_keeps_the_refresh_token():
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", status=503, body="unavailable")
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, refresh_token="good")
            with pytest.raises(ApiServerError) as exc_info:
                await auth.async_update_access_token()

    assert exc_info.value.status == 503
    assert auth.refresh_token == "good"


THROTTLED = {"error": {"code": 400, "message": "TOO_MANY_ATTEMPTS_TRY_LATER : Access to this account has been temporarily disabled.", "status": "INVALID_ARGUMENT"}}


@pytest.mark.parametrize("mock_kwargs, status", [
    ({"status": 429, "body": "slow down"}, 429),
    ({"status": 500, "body": "<html>"}, 500),
    ({"status": 503, "payload": {"error": {"message": "UNAVAILABLE"}}}, 503),
    ({"status": 400, "payload": THROTTLED}, 400),
    ({"status": 400, "payload": {"error": {"message": "QUOTA_EXCEEDED"}}}, 400),
    ({"status": 429, "payload": {"error": {"status": "RESOURCE_EXHAUSTED"}}}, 429),
])
@pytest.mark.parametrize("refresh_token, url", [
    (None, f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}"),
    ("good", f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}"),
])
async def test_temporary_sign_in_errors_are_not_auth_errors(mock_kwargs, status, refresh_token, url):
    with aioresponses() as mock:
        mock.post(url, **mock_kwargs)
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session, refresh_token=refresh_token)
            with pytest.raises(ApiServerError) as exc_info:
                await auth.async_update_access_token()

    assert isinstance(exc_info.value, ApiConnectionError)
    assert not isinstance(exc_info.value, (AuthError, SessionError))
    assert exc_info.value.status == status
    # A throttled refresh does not fall back to password sign-in or drop the token
    assert auth.refresh_token == refresh_token


@pytest.mark.parametrize("message", ["INVALID_PASSWORD", "EMAIL_NOT_FOUND", "INVALID_LOGIN_CREDENTIALS", "USER_DISABLED"])
async def test_rejected_password_is_an_auth_error(message):
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", status=400, payload={"error": {"code": 400, "message": message}})
        async with aiohttp.ClientSession() as session:
            auth = subject(session)
            with pytest.raises(AuthError, match=message) as exc_info:
                await auth.async_update_access_token()

    assert exc_info.value.status == 400


async def test_rejected_refresh_token_without_password_is_an_auth_error():
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}", status=400, payload={"error": {"code": 400, "message": "TOKEN_EXPIRED"}})
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, None, session, refresh_token="revoked")
            with pytest.raises(AuthError) as exc_info:
                await auth.async_update_access_token()

    assert exc_info.value.status == 400


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_temporary_session_errors_are_not_session_errors(status):
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload={"idToken": "a", "refreshToken": "r", "expiresIn": "3600"})
        mock.post(f"{API_BASE_URL}{SESSIONS}", status=status, body="busy")
        async with aiohttp.ClientSession() as session:
            auth = subject(session)
            with pytest.raises(ApiServerError, match=rf"Server Error \({status}\) - <non-JSON body omitted") as exc_info:
                await auth.async_update_access_token()
            assert auth.check_access_token() is False

    assert not isinstance(exc_info.value, SessionError)
    assert exc_info.value.status == status


async def test_session_rejection_is_a_session_error_with_status():
    with aioresponses() as mock:
        mock.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload={"idToken": "a", "refreshToken": "r", "expiresIn": "3600"})
        mock.post(f"{API_BASE_URL}{SESSIONS}", status=401, body="nope")
        async with aiohttp.ClientSession() as session:
            with pytest.raises(SessionError) as exc_info:
                await subject(session).async_update_access_token()

    assert exc_info.value.status == 401


@pytest.mark.parametrize("mock_kwargs, status", [
    ({"status": 429, "payload": {"error": {"message": "TOO_MANY_ATTEMPTS_TRY_LATER"}}}, 429),
    ({"status": 503, "body": "<html>", "content_type": "text/html"}, 503),
    ({"status": 500, "payload": {"error": {"message": "OTHER"}}}, 500),
    ({"status": 400, "payload": THROTTLED}, 400),
])
async def test_temporary_mfa_errors(mock_kwargs, status):
    with aioresponses() as mock:
        mock.post(MFA_START, **mock_kwargs)
        mock.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms"}})
        mock.post(MFA_FINALIZE, **mock_kwargs)
        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)
            # Starting the challenge only raises MfaError, as callers expect
            with pytest.raises(MfaError) as start_info:
                await auth.async_start_mfa()
            # The challenge can still be retried
            await auth.async_start_mfa()
            with pytest.raises(ApiServerError) as complete_info:
                await auth.async_complete_mfa("123456")

    assert isinstance(start_info.value.__cause__, ApiServerError)
    assert not isinstance(complete_info.value, AuthError)
    for exc_info in (start_info, complete_info):
        assert exc_info.value.status == status
        assert "Verification request failed" in str(exc_info.value)
    # The code can be retried once the service recovers
    assert auth._mfa_session_info == "sms"

async def test_session_connection_error_is_retried_on_the_next_call():
    auth_response = {"expiresIn": "1234", "idToken": "1234", "refreshToken": "1234"}

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', exception=aiohttp.ClientConnectionError())
        m.post(f'{GOOGLE_TOKEN_BASE_URL}{TOKEN}', payload={
            "expires_in": "1234", "id_token": "1234", "refresh_token": "1234"})
        m.post(f'{API_BASE_URL}{SESSIONS}', payload={"sessions": {"id": "1", "user_id": "2"}})

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with pytest.raises(ApiConnectionError):
                await auth.async_update_access_token()
            assert auth.check_access_token() is False

            assert await auth.async_update_access_token() is True
            assert auth.user_id == "2"


@pytest.mark.parametrize("url", [f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', f'{API_BASE_URL}{SESSIONS}'])
async def test_non_json_responses_raise_library_errors(url):
    with aioresponses() as m:
        m.post(url, body="<html>", content_type="text/html")
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload={
            "expiresIn": "1234", "idToken": "1234", "refreshToken": "1234"})

        async with aiohttp.ClientSession() as session:
            with pytest.raises(APIError) as exc_info:
                await subject(session).async_update_access_token()

            assert not isinstance(exc_info.value, (AuthError, SessionError))
            assert exc_info.value.status == 200

async def test_expired_token_without_a_refresh_token_uses_the_password():
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload={
            "expiresIn": "1234", "idToken": "5678", "refreshToken": "1234"})
        m.post(f'{API_BASE_URL}{SESSIONS}', payload={"sessions": {"id": "1", "user_id": "2"}})

        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)
            auth.refresh_token = None

            assert await auth.async_update_access_token() is True
            assert auth.access_token == "5678"

AUTH_PAYLOAD = {"expiresIn": "1234", "idToken": "1234", "refreshToken": "1234"}


@pytest.mark.parametrize("url", [f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', f'{API_BASE_URL}{SESSIONS}'])
@pytest.mark.parametrize("body", ["{", "[1]", '"x"'])
async def test_malformed_json_does_not_look_like_bad_credentials(url, body):
    with aioresponses() as m:
        m.post(url, body=body, content_type="application/json")
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=AUTH_PAYLOAD)

        async with aiohttp.ClientSession() as session:
            with pytest.raises(APIError) as exc_info:
                await subject(session).async_update_access_token()

            assert not isinstance(exc_info.value, (AuthError, SessionError))
            assert exc_info.value.status == 200


@pytest.mark.parametrize("failure", [aiohttp.ClientPayloadError(), asyncio.TimeoutError()])
async def test_failure_reading_the_session_body_is_a_connection_error(failure):
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=AUTH_PAYLOAD)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload={})

        async with aiohttp.ClientSession() as session:
            real = aiohttp.ClientResponse.json
            calls = []

            async def flaky(response, *args, **kwargs):
                calls.append(1)
                if len(calls) == 2:
                    raise failure
                return await real(response, *args, **kwargs)

            with patch.object(aiohttp.ClientResponse, "json", flaky):
                with pytest.raises(ApiConnectionError):
                    await subject(session).async_update_access_token()


async def test_cancelled_session_creation_is_retried():
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=AUTH_PAYLOAD)

        async with aiohttp.ClientSession() as session:
            auth = subject(session)

            with patch.object(Session, "create", side_effect=asyncio.CancelledError):
                with pytest.raises(asyncio.CancelledError):
                    await auth.async_update_access_token()

            assert auth.check_access_token() is False


@pytest.mark.parametrize("url, body", [
    (f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', "null"),
    (f'{API_BASE_URL}{SESSIONS}', '{"sessions": "x"}'),
])
async def test_unexpected_json_shapes_raise_api_error(url, body):
    with aioresponses() as m:
        m.post(url, body=body, content_type="application/json")
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=AUTH_PAYLOAD)

        async with aiohttp.ClientSession() as session:
            with pytest.raises(APIError) as exc_info:
                await subject(session).async_update_access_token()

            assert not isinstance(exc_info.value, (AuthError, SessionError))
            assert exc_info.value.status == 200


@pytest.mark.parametrize("body", ["null", "{}"])
async def test_missing_session_carries_the_status(body):
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=AUTH_PAYLOAD)
        m.post(f'{API_BASE_URL}{SESSIONS}', status=201, body=body, content_type="application/json")

        async with aiohttp.ClientSession() as session:
            with pytest.raises(APIError, match="No session data") as exc_info:
                await subject(session).async_update_access_token()

    assert type(exc_info.value) is APIError
    assert exc_info.value.status == 201


async def test_refresh_token_is_url_encoded():
    with aioresponses() as mock:
        url = f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}"
        mock.post(url, status=400, body="INVALID_REFRESH_TOKEN")
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, None, session, refresh_token="a+b/c=&d")
            with pytest.raises(AuthError):
                await auth.async_update_access_token()
        request = next(iter(mock.requests.values()))[0]

    assert request.kwargs["data"] == (
        "grant_type=refresh_token&refresh_token=a%2Bb%2Fc%3D%26d"
    )


@pytest.mark.parametrize("mock_kwargs, status, expected_retry_after", [
    ({"status": 403, "body": "<html>Blocked</html>", "content_type": "text/html", "headers": {"Retry-After": "45"}}, 403, 45.0),
    ({"status": 403, "payload": "Forbidden", "headers": {"Retry-After": "30"}}, 403, 30.0),
    ({"status": 403, "payload": None}, 403, None),
    ({"status": 403, "payload": ["blocked"]}, 403, None),
    ({"status": 408, "body": "timeout", "headers": {"Retry-After": "10"}}, 408, 10.0),
    ({"status": 429, "payload": {"error": {"message": "TOO_MANY_ATTEMPTS_TRY_LATER"}}, "headers": {"Retry-After": "120"}}, 429, 120.0),
    ({"status": 503, "body": "unavailable", "headers": {"Retry-After": "60"}}, 503, 60.0),
])
async def test_mfa_temporary_and_non_json_403_errors(mock_kwargs, status, expected_retry_after):
    with aioresponses() as mock:
        mock.post(MFA_START, **mock_kwargs)
        mock.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms"}})
        mock.post(MFA_FINALIZE, **mock_kwargs)
        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)
            with pytest.raises(MfaError) as start_info:
                await auth.async_start_mfa()
            assert isinstance(start_info.value.__cause__, ApiServerError)
            assert start_info.value.status == status

            await auth.async_start_mfa()
            with pytest.raises(ApiServerError) as complete_info:
                await auth.async_complete_mfa("123456")

    assert not isinstance(complete_info.value, AuthError)
    assert complete_info.value.status == status
    assert complete_info.value.retry_after == expected_retry_after
    assert auth._mfa_session_info == "sms"


async def test_mfa_json_403_object_raises_mfa_error():
    with aioresponses() as mock:
        mock.post(MFA_START, payload={"phoneResponseInfo": {"sessionInfo": "sms"}})
        mock.post(MFA_FINALIZE, status=403, payload={"error": {"message": "PERMISSION_DENIED"}})
        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)
            await auth.async_start_mfa()
            with pytest.raises(MfaError) as exc_info:
                await auth.async_complete_mfa("123456")

    assert type(exc_info.value) is MfaError
    assert exc_info.value.status == 403


@pytest.mark.parametrize("mfa_info", [None, "bad", {}, ["not-a-dict"], [None]])
async def test_malformed_mfa_info_raises_mfa_error(mfa_info):
    with aioresponses() as m:
        m.post(
            f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}",
            payload={"mfaPendingCredential": "pending", "mfaInfo": mfa_info},
        )
        async with aiohttp.ClientSession() as session:
            auth = subject(session)
            with pytest.raises(MfaError) as exc_info:
                await auth.async_update_access_token()

    assert exc_info.value.status == 200


@pytest.mark.parametrize("phone_response", [
    None,
    "bad",
    [],
    {"sessionInfo": None},
    {"sessionInfo": 123},
    {"sessionInfo": ""},
])
async def test_malformed_phone_response_info_raises_mfa_error(phone_response):
    with aioresponses() as m:
        m.post(MFA_START, payload={"phoneResponseInfo": phone_response})
        async with aiohttp.ClientSession() as session:
            auth = mfa_pending_subject(session)
            with pytest.raises(MfaError, match="Missing SMS session") as exc_info:
                await auth.async_start_mfa()

    assert exc_info.value.status == 200


async def test_ensure_session_cancellation_clears_access_token_expiry():
    with aioresponses() as m:
        m.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", payload=AUTH_PAYLOAD)

        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session=None)
            with patch.object(
                auth, "_async_ensure_session", side_effect=[session, asyncio.CancelledError()]
            ):
                with pytest.raises(asyncio.CancelledError):
                    await auth.async_update_access_token()

            assert auth.access_token_expiry is None
            assert auth.check_access_token() is False


async def test_expires_in_overflow_raises_api_error():
    with aioresponses() as m:
        m.post(
            f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}",
            payload={"id_token": "access", "refresh_token": "refresh", "expires_in": str(10**20)},
        )
        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)
            with pytest.raises(APIError, match="OverflowError") as exc_info:
                await auth.async_update_access_token()

    assert not isinstance(exc_info.value, AuthError)
    assert exc_info.value.status == 200


@pytest.mark.parametrize("bad_token", [None, "", 123, []])
async def test_invalid_access_token_raises_api_error(bad_token):
    with aioresponses() as m:
        m.post(
            f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}",
            payload={"id_token": bad_token, "refresh_token": "refresh", "expires_in": "3600"},
        )
        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)
            with pytest.raises(APIError) as exc_info:
                await auth.async_update_access_token()

    assert not isinstance(exc_info.value, AuthError)
    assert exc_info.value.status == 200
    assert auth.access_token == "1234"


@pytest.mark.parametrize("bad_refresh", ["", 123, []])
async def test_invalid_refresh_token_raises_api_error(bad_refresh):
    with aioresponses() as m:
        m.post(
            f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}",
            payload={"id_token": "new", "refresh_token": bad_refresh, "expires_in": "3600"},
        )
        async with aiohttp.ClientSession() as session:
            auth = expired_subject(session)
            with pytest.raises(APIError) as exc_info:
                await auth.async_update_access_token()

    assert not isinstance(exc_info.value, AuthError)
    assert exc_info.value.status == 200
    assert auth.refresh_token == "1234"


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), float("-inf")])
async def test_mfa_invalid_timeout_fails_without_a_request(timeout):
    session = AsyncMock()
    auth = Auth(EMAIL, PASSWORD, session=session, timeout=timeout)
    auth._mfa_pending_credential = "pending"
    auth._mfa_enrollment_id = "sms-factor"

    with pytest.raises(ApiTimeoutError, match="Timeout error"):
        await auth.async_start_mfa()

    auth._mfa_session_info = "sms"
    with pytest.raises(ApiTimeoutError, match="Timeout error"):
        await auth.async_complete_mfa("123456")

    session.post.assert_not_called()


@pytest.mark.parametrize("bad_refresh", [None, "", 123, []])
async def test_mfa_complete_rejects_non_string_or_empty_refresh_token(bad_refresh):
    with aioresponses() as mock:
        mock.post(MFA_FINALIZE, payload={"refreshToken": bad_refresh})
        async with aiohttp.ClientSession() as session:
            auth = Auth(EMAIL, PASSWORD, session)
            auth._mfa_pending_credential = "pending"
            auth._mfa_enrollment_id = "sms-factor"
            auth._mfa_session_info = "sms"
            with pytest.raises(MfaError, match="Missing refresh token"):
                await auth.async_complete_mfa("123456")


def test_report_refresh_token_callback_error_does_not_log_secret(caplog):
    def fail(token):
        raise RuntimeError(f"failed saving {token}")

    auth = Auth(EMAIL, PASSWORD, on_refresh_token=fail)
    auth.refresh_token = "super-secret-refresh-token"
    with caplog.at_level(logging.ERROR):
        auth._report_refresh_token()

    assert "on_refresh_token callback failed (RuntimeError)" in caplog.text
    assert "super-secret-refresh-token" not in caplog.text
