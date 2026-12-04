import copy
import json
import logging

import aiohttp
import pytest
from aioresponses import aioresponses

from podpointclient.client import PodPointClient
from podpointclient.endpoints import API_BASE_URL, SESSIONS
from podpointclient.errors import APIError, SessionError
from podpointclient.helpers.redact import REDACTED, redact, redact_body, redact_text
from podpointclient.helpers.session import Session

SENSITIVE_KEYS = [
    "email", "first_name", "last_name", "name", "phone", "mobile", "billing_address",
    "postcode", "business_name", "lat", "lng", "location", "idToken", "id_token",
    "access_token", "refreshToken", "password", "session_id", "user_id", "uid",
    "ppid", "serial_number",
]
SECRET = "s3cret-value"


@pytest.mark.parametrize("key", SENSITIVE_KEYS)
def test_redact_nested_key_without_mutating(key):
    data = {"outer": [{"inner": {key: SECRET, "kept": 1}}]}
    original = copy.deepcopy(data)

    assert redact(data) == {"outer": [{"inner": {key: REDACTED, "kept": 1}}]}
    assert data == original


def test_redact_user_and_session_ids_only():
    data = {"users": {"id": 1}, "sessions": {"id": "a"}, "pods": [{"id": 2}]}

    assert redact(data) == {
        "users": {"id": REDACTED}, "sessions": {"id": REDACTED}, "pods": [{"id": 2}]
    }


def test_redact_body():
    body = json.dumps({"message": "No user a@example.com", "email": SECRET})

    assert "a@example.com" not in redact_body(body)
    assert SECRET not in redact_body(body)
    assert redact_body(f"<html>{SECRET}</html>") == "<non-JSON body omitted, 25 characters>"
    assert SECRET not in redact_body(json.dumps(SECRET))


def test_redact_text():
    url = "https://example.com/users/98765/pods?key=abc"

    assert redact_text(url) == f"https://example.com/users/{REDACTED}/pods"
    assert redact_text("Bearer abc.def PSL-123456") == f"Bearer {REDACTED} {REDACTED}"


async def test_debug_logging_is_redacted_and_data_is_not(caplog):
    user = {"users": {"id": 987654, "email": "private@example.com", "first_name": "Zebedee"}}

    with aioresponses() as m, caplog.at_level(logging.DEBUG):
        m.post(f"{API_BASE_URL}{SESSIONS}", payload={
            "sessions": {"id": "session-secret", "user_id": "user-secret"}
        })
        async with aiohttp.ClientSession() as http:
            session = Session("a@b.com", "pw", "token", http, http_debug=True)
            await session.create()

            client = PodPointClient("a@b.com", "pw", session=http, http_debug=True)
            m.get("https://example.com/users", payload=user)
            result = await client._handle_json_response(
                await http.get("https://example.com/users")
            )

    assert result == user
    assert session.session_id == "session-secret"
    assert REDACTED in caplog.text
    for secret in ["session-secret", "user-secret", "987654", "private@example.com", "Zebedee"]:
        assert secret not in caplog.text


@pytest.mark.parametrize("body", [
    json.dumps({"email": "private@example.com"}),
    "Unknown user private@example.com",
])
async def test_error_body_is_redacted(caplog, body):
    with aioresponses() as m, caplog.at_level(logging.DEBUG):
        m.post(f"{API_BASE_URL}{SESSIONS}", status=401, body=body)
        async with aiohttp.ClientSession() as http:
            with pytest.raises(SessionError) as exc_info:
                await Session("a@b.com", "pw", "token", http).create()

    assert "private@example.com" not in str(exc_info.value)
    assert "private@example.com" not in caplog.text


async def test_schedule_warning_is_redacted(caplog):
    class Response:
        status = 200

        async def text(self):
            return json.dumps({"ppid": SECRET})

    async def done(*args, **kwargs):
        return Response()

    async with aiohttp.ClientSession() as http:
        client = PodPointClient("a@b.com", "pw", session=http)
        client.auth.async_update_access_token = done
        client.api_wrapper.put = done
        pod = type("FakePod", (), {"unit_id": 1, "charge_schedules": []})()

        assert await client.async_set_schedule(True, pod) is False

    assert REDACTED in caplog.text
    assert SECRET not in caplog.text
