import copy
import json
import logging
import time
import traceback

import aiohttp
import pytest
from aioresponses import aioresponses

from podpointclient.client import PodPointClient
from podpointclient.endpoints import API_BASE_URL, SESSIONS
from podpointclient.errors import APIError, ApiServerError, SessionError
from podpointclient.helpers.api_wrapper import APIWrapper
from podpointclient.helpers.functions import async_read_json
from podpointclient.helpers.redact import (
    REDACTED, debug_error_body, redact, redact_body, redact_text,
)
from podpointclient.helpers.session import Session

SENSITIVE_KEYS = [
    "email", "first_name", "last_name", "name", "phone", "mobile", "billing_address",
    "postcode", "business_name", "lat", "lng", "location", "idToken", "id_token",
    "access_token", "refreshToken", "password", "session_id", "user_id", "uid",
    "ppid", "serial_number", "emailAddress", "surname", "address_line_1", "city", "county",
    "dob", "client_secret", "secret", "apiKey", "Set-Cookie", "registration", "vin",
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

        async def text(self, errors="strict"):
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


@pytest.mark.parametrize("text", [
    "a" * 200_000,
    "a." * 100_000,
    "eyJ" * 70_000,
    "a%40" * 50_000,
    "a@" + "b." * 100_000,
    "http://" * 30_000,
    "Bearer+" * 30_000,
    "key=" * 50_000,
    "_eyJ" * 50_000,
    "eyJ." * 50_000,
])
def test_redaction_of_large_text_is_quick(text):
    start = time.perf_counter()
    redact_text(text)

    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("text", [
    f"refresh_token={SECRET}&a=1",
    f"access_token={SECRET}",
    f"id_token={SECRET}",
    f"key={SECRET}",
    f"Bearer%20{SECRET}",
    f"to={SECRET}%40example.com",
])
def test_redact_encoded_text(text):
    assert SECRET not in redact_text(text)


def test_dict_keys_are_redacted():
    assert redact({"a@example.com": 1}) == {REDACTED: 1}


def test_public_names_are_kept():
    data = {
        "pods": [{
            "name": SECRET,
            "model": {"name": "model-name"},
            "statuses": [{"name": "status-name"}],
            "unit_connectors": [{"connector": {"socket": {"description": "socket-text"}}}],
        }],
        "vehicle": {"make": {"name": "make-name"}},
        "users": {"name": SECRET},
        "account": {"description": SECRET},
    }
    result = json.dumps(redact(data))

    for kept in ["model-name", "status-name", "socket-text", "make-name"]:
        assert kept in result
    assert SECRET not in result

    error = redact_body(json.dumps({"error": {"name": "n", "description": "d", "reason": "r"}}))
    assert json.loads(error) == {"error": {"name": "n", "description": "d", "reason": "r"}}


def test_redaction_never_raises():
    class Unprintable:
        def __str__(self):
            raise RuntimeError(SECRET)

    deep = []
    for _ in range(100_000):
        deep = [deep]

    assert redact(deep) == REDACTED
    assert redact_text(Unprintable()) == REDACTED
    assert redact({Unprintable(): 1}) == REDACTED
    assert redact_body("[" * 100_000).startswith("<non-JSON")


def test_debug_error_body():
    result = debug_error_body("Oops a@example.com " + "x" * 500, "text/html")

    assert result == "Non-JSON error body (text/html): <non-JSON body omitted, 519 characters>"
    assert "Oops" not in result
    assert "a@example.com" not in result
    assert SECRET not in debug_error_body('{"email": "' + SECRET, "application/json")
    assert SECRET not in debug_error_body(f'while(1);{{"email": "{SECRET}"}}', "application/json")
    assert "\r" not in debug_error_body("oops", "text/html\r\nFake: header")
    assert "\n" not in debug_error_body("oops", "text/html\r\nFake: header")


@pytest.mark.parametrize("http_debug", [True, False])
async def test_non_json_error_body_only_logged_with_http_debug(caplog, http_debug):
    url = "https://example.com/test"
    with aioresponses() as m, caplog.at_level(logging.DEBUG):
        m.get(url, status=500, body="Gateway broke", content_type="text/html")
        async with aiohttp.ClientSession() as http:
            with pytest.raises(APIError) as exc_info:
                await APIWrapper(http, http_debug=http_debug).get(url, headers={})

    assert "Gateway broke" not in str(exc_info.value)
    assert "Gateway broke" not in caplog.text
    assert (
        "Non-JSON error body (text/html): <non-JSON body omitted, 13 characters>" in caplog.text
    ) is http_debug


@pytest.mark.parametrize("error", [
    aiohttp.ClientConnectionError("https://example.com/users/987654"),
    aiohttp.ServerTimeoutError("https://example.com/users/987654"),
])
async def test_connection_errors_do_not_chain_urls(error):
    url = "https://example.com/users/987654"
    with aioresponses() as m:
        m.get(url, exception=error)
        async with aiohttp.ClientSession() as http:
            with pytest.raises(APIError) as exc_info:
                await APIWrapper(http).get(url, headers={})

    assert "987654" not in "".join(traceback.format_exception(
        type(exc_info.value), exc_info.value, exc_info.value.__traceback__
    ))


async def test_non_json_response_does_not_chain_url():
    url = "https://example.com/users/987654"
    with aioresponses() as m:
        m.get(url, body="<html>", content_type="text/html")
        async with aiohttp.ClientSession() as http:
            response = await http.get(url)
            with pytest.raises(APIError) as exc_info:
                await async_read_json(response)

    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__


async def test_invalid_json_response_does_not_chain_body():
    url = "https://example.com/users/987654"
    with aioresponses() as m:
        m.get(url, body=f'{{"token": "{SECRET}"', content_type="application/json")
        async with aiohttp.ClientSession() as http:
            response = await http.get(url)
            with pytest.raises(APIError) as exc_info:
                await async_read_json(response)

    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__
    assert SECRET not in "".join(traceback.format_exception(
        type(exc_info.value), exc_info.value, exc_info.value.__traceback__
    ))


def test_top_level_names_in_error_body_are_redacted():
    body = json.dumps({"name": SECRET, "description": SECRET})

    assert SECRET not in redact_body(body)


@pytest.mark.parametrize("prefix", ["", "id_", "token%3D", "a.b.", "."])
def test_redact_prefixed_jwt(prefix):
    result = redact_text(f"{prefix}eyJhbGci.eyJzdWIi.c2lnbmF0dXJl end")

    assert result == f"{prefix}{REDACTED} end"


@pytest.mark.parametrize("status", [400, 503])
async def test_error_status_and_classification_survive_redaction(status):
    url = "https://example.com/test"
    payload = {"error": {"message": "QUOTA_EXCEEDED"}, "email": SECRET}
    with aioresponses() as m:
        m.get(url, status=status, payload=payload)
        async with aiohttp.ClientSession() as http:
            with pytest.raises(ApiServerError) as exc_info:
                await APIWrapper(http).get(url, headers={})

    assert exc_info.value.status == status
    assert SECRET not in str(exc_info.value)


def test_redact_paths_with_units_and_encoded_slashes():
    assert redact_text("https://example.com/units/198765/firmware") == (
        f"https://example.com/units/{REDACTED}/firmware"
    )
    assert redact_text("https://example.com/users%2F98765%2Fpods") == (
        f"https://example.com/users%2F{REDACTED}%2Fpods"
    )
    assert redact_text("https://example.com/units%2f198765/charge-schedules") == (
        f"https://example.com/units%2f{REDACTED}/charge-schedules"
    )


def test_redact_unit_id_and_wrapper_data_ids():
    data = {
        "unitId": 123,
        "users": {"data": {"id": 123}},
        "sessions": {"data": {"id": "S"}},
        "pods": {"data": [{"id": 2}]},
    }
    assert redact(data) == {
        "unitId": REDACTED,
        "users": {"data": {"id": REDACTED}},
        "sessions": {"data": {"id": REDACTED}},
        "pods": {"data": [{"id": 2}]},
    }


@pytest.mark.parametrize("text", [
    f"idToken={SECRET}",
    f"refreshToken={SECRET}&a=1",
    f"accessToken={SECRET}",
    f"mfaPendingCredential={SECRET}",
    f"mfaEnrollmentId={SECRET}",
    f"sessionInfo={SECRET}",
    f"sessionId={SECRET}",
    f"session_id={SECRET}",
    f"code={SECRET}&foo=bar",
    f"Cookie: session={SECRET}; theme=dark",
    f"Set-Cookie: session={SECRET}; HttpOnly",
])
def test_redact_additional_form_and_cookie_headers(text):
    assert SECRET not in redact_text(text)
    assert REDACTED in redact_text(text)


def test_redact_code_does_not_mangle_status_code():
    assert redact_text("status_code=200") == "status_code=200"


def test_redact_encoded_jwt_and_url_userinfo_and_encoded_query():
    assert redact_text("eyJhbGci%2EeyJzdWIi%2Ec2lnbmF0dXJl") == REDACTED
    assert redact_text("https://user:pass@squid:3128/users/99") == (
        f"https://{REDACTED}@squid:3128/users/{REDACTED}"
    )
    assert redact_text("HTTPS://user:p@ss@squid:3128/users/99") == (
        f"HTTPS://{REDACTED}@squid:3128/users/{REDACTED}"
    )
    assert redact_text("https://alice:secret%3F123@squid:3128/users/99") == (
        f"https://{REDACTED}@squid:3128/users/{REDACTED}"
    )
    assert redact_text("https://example.com/users/99%3Ftoken=abc") == (
        f"https://example.com/users/{REDACTED}"
    )


def test_error_data_wrapper_still_redacts_name():
    assert redact({"error": {"data": {"name": "Alice Smith"}}}) == {
        "error": {"data": {"name": REDACTED}}
    }


def test_unit_ids_of_a_user_and_a_charge():
    data = {"users": {"unit": {"id": 1, "pod": {"id": 1}}}, "charges": [{"id": 5, "pod": {"id": 1}}]}
    assert redact(data) == {
        "users": {"unit": {"id": REDACTED, "pod": {"id": REDACTED}}},
        "charges": [{"id": 5, "pod": {"id": REDACTED}}],
    }


@pytest.mark.parametrize("name", ["key", "code", "token", "access_token", "refreshToken", "sessionId"])
def test_encoded_query_of_an_encoded_url(name):
    text = f"to=https%3A%2F%2Fa.com%2Funits%2F99%3Fa%3D1%26{name}%3Dabc%2Fdef%26b%3D2"
    assert redact_text(text) == (
        f"to=https%3A%2F%2Fa.com%2Funits%2F{REDACTED}%3Fa%3D1%26{name}%3D{REDACTED}%26b%3D2"
    )
    assert redact_text(f"{name}=abc%26def") == f"{name}={REDACTED}"


def test_partly_encoded_url_and_encoded_userinfo():
    assert redact_text("to=https%3A%2F%2Fa.com%3Fcode=abc%26b=2") == (
        f"to=https%3A%2F%2Fa.com%3Fcode={REDACTED}"
    )
    assert redact_text("to=https%3A%2F%2Falice%3Aabc%40squid%3A3128%2Fx") == (
        f"to=https%3A%2F%2F{REDACTED}%40squid%3A3128%2Fx"
    )
    assert redact_text("(key%3Dabc) next") == f"(key%3D{REDACTED}) next"


@pytest.mark.parametrize("text,forbidden", [
    ("a@example%2Ecom", "a@example"),
    ("a%40example%2Ecom", "example"),
    ("to=a%2540example%2Ecom", "example"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ("x-api-key: secret-key-1", "secret-key-1"),
    ("x-goog-api-key: AIzaSecretKey", "AIzaSecretKey"),
    ("https%3A%2F%2Fa.com%3FoobCode%3Dsecret-oob%26b%3D2", "secret-oob"),
    ("password=ab)cd-rest&x=1", "cd-rest"),
    ("phone%3D07700900123%26vrm%3DAB12CDE%26my_secret%3Ds3cr3t", "07700900123"),
    ("https://example.com/charges/99/sessions/88/pods/77", "/99/"),
    ("https://example.com/addresses/12/accounts/34", "/12/"),
    ("https://example.com/charge-overrides/55/manual-schedules/66/vehicle-links/77", "/55/"),
    ("PSL-123456 PSA-987-AB12", "PSA-987"),
    ("eyJhbGci%2D1.eyJzdWIi%5F2.c2lnbmF0dXJl%3D", "c2lnbmF0dXJl"),
    ("eyJhbGci-1.eyJzdWIi_2.c2lnbmF0dXJl=", "c2lnbmF0dXJl"),
])
def test_redact_text_bypasses(text, forbidden):
    result = redact_text(text)
    assert forbidden not in result
    assert REDACTED in result


def test_redact_new_sensitive_id_parents():
    data = {
        "overrides": {"id": 1},
        "chargeOverrides": {"id": 2},
        "billingEvent": {"id": 3},
        "organisation": {"id": 4},
        "delegatedControls": {"id": 5},
    }
    assert redact(data) == {
        "overrides": {"id": REDACTED},
        "chargeOverrides": {"id": REDACTED},
        "billingEvent": {"id": REDACTED},
        "organisation": {"id": REDACTED},
        "delegatedControls": {"id": REDACTED},
    }
