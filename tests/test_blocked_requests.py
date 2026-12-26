import aiohttp
import pytest
from aioresponses import aioresponses

from podpointclient.errors import ApiServerError, AuthError, SessionError
from podpointclient.helpers.api_wrapper import APIWrapper
from podpointclient.helpers.functions import is_temporary_error


@pytest.mark.parametrize("status, body, temporary", [
    (403, "<html>Request blocked</html>", True),
    (403, "", True),
    (403, '"Forbidden"', True),
    (403, "null", True),
    (403, "[]", True),
    (403, '{"error": {"message": "PERMISSION_DENIED"}}', False),
    (403, '{"message": "Forbidden"}', False),
    (401, "<html>Unauthorized</html>", False),
    (400, "Bad request", False),
])
def test_is_temporary_error(status, body, temporary):
    assert is_temporary_error(status, body) is temporary


@pytest.mark.asyncio
@pytest.mark.parametrize("body", ['"Forbidden"', "null", "[]"])
async def test_blocked_non_object_json_403_is_server_error(body):
    with aioresponses() as m:
        m.post("https://example.com/auth", status=403, body=body, content_type="application/json")
        async with aiohttp.ClientSession() as session:
            with pytest.raises(ApiServerError) as error:
                await APIWrapper(session).post(
                    "https://example.com/auth", body={}, headers={},
                    exception_class=AuthError,
                )

    assert error.value.status == 403
    assert not isinstance(error.value, AuthError)


@pytest.mark.asyncio
async def test_blocked_request_is_not_a_session_error():
    with aioresponses() as m:
        m.post("https://example.com/sessions", status=403, body="<html></html>")
        async with aiohttp.ClientSession() as session:
            with pytest.raises(ApiServerError) as error:
                await APIWrapper(session).post(
                    "https://example.com/sessions", body={}, headers={},
                    exception_class=SessionError,
                )

    assert error.value.status == 403
