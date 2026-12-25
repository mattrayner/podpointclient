import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from urllib import response
import aiohttp
from podpointclient.errors import APIError, ApiConnectionError, ApiServerError, ApiTimeoutError, AuthError, SessionError
from podpointclient.helpers.api_wrapper import APIWrapper
from podpointclient.helpers.functions import async_read_json
import pytest
from aioresponses import aioresponses

@pytest.mark.asyncio
async def test_get(aiohttp_client):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test', status=200, body="OK")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.get("https://google.com/api/v1/test", headers={}) as result:
        assert 200 == result.status
        assert "OK" == await result.text()

@pytest.mark.asyncio
async def test_post_with_dictionary_data(aiohttp_client):
  with aioresponses() as m:
    m.post('https://google.com/api/v1/test', body="OK")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.post("https://google.com/api/v1/test", body={}, headers={}) as result:
        assert 200 == result.status
        assert "OK" == await result.text()

@pytest.mark.asyncio
async def test_post_with_string_data(aiohttp_client):
  with aioresponses() as m:
    m.post('https://google.com/api/v1/test', body="OK")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.post("https://google.com/api/v1/test", body="foo", headers={}) as result:
        assert 200 == result.status
        assert "OK" == await result.text()

@pytest.mark.asyncio
async def test_put(aiohttp_client):
  with aioresponses() as m:
    m.put('https://google.com/api/v1/test?foo=bar', body="OK")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.put("https://google.com/api/v1/test", body={}, headers={}, params={"foo": "bar"}) as result:
        assert 200 == result.status
        assert "OK" == await result.text()

@pytest.mark.asyncio
async def test_delete(aiohttp_client):
  with aioresponses() as m:
    m.delete('https://google.com/api/v1/test?foo=bar', status=204, body="OK")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.delete("https://google.com/api/v1/test", headers={}, params={"foo": "bar"}) as result:
        assert 204 == result.status
        assert "OK" == await result.text()

@pytest.mark.asyncio
async def test_401(aiohttp_client):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test?foo=bar', status=401, body="AuthError")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)

      with pytest.raises(APIError) as exc_info:   
        await wrapper.get("https://google.com/api/v1/test", headers={}, params={"foo": "bar"})

      assert "(401, '<non-JSON body omitted, 9 characters>')" in str(exc_info.value)
      assert 401 == exc_info.value.status

@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 500, 502, 503])
@pytest.mark.parametrize("exception_class", [APIError, AuthError, SessionError])
async def test_temporary_errors(status, exception_class):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test', status=status, body="busy")

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)

      with pytest.raises(ApiServerError, match=rf"Server Error \({status}\) - <non-JSON body omitted") as exc_info:
        await wrapper.get("https://google.com/api/v1/test", headers={}, exception_class=exception_class)

      assert status == exc_info.value.status
      assert isinstance(exc_info.value, ApiConnectionError)
      assert not isinstance(exc_info.value, (AuthError, SessionError))

def test_connection_error_status():
  assert ApiConnectionError("down").status is None
  assert ApiConnectionError("down", status=502).status == 502
  assert APIError("generic").status is None

@pytest.mark.asyncio     
async def test_connection_errors(aiohttp_client):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test?foo=bar', timeout=True)

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)

      with pytest.raises(ApiConnectionError) as exc_info:   
        await wrapper.get("https://google.com/api/v1/test", headers={}, params={"foo": "bar"})

      assert "Connection Error: Timeout error fetching information from https://google.com/api/v1/test - Connection timeout test" in str(exc_info.value)

async def test_patch():
  with aioresponses() as m:
    m.patch('https://google.com/api/v1/test', status=204)

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)
      async with await wrapper.patch("https://google.com/api/v1/test", body={"status": "INACTIVE"}, headers={}) as result:
        assert 204 == result.status

async def test_unsupported_method(caplog):
  wrapper = APIWrapper(session=None)

  with pytest.raises(ValueError, match="Method 'options' not supported"):
    await wrapper._APIWrapper__wrapper(method="options", url="https://google.com/api/v1/test")

  assert "Something really wrong happened" in caplog.text

async def test_none_response():
  session = AsyncMock()
  session.get.return_value = None

  with pytest.raises(APIError, match="Received a None response"):
    await APIWrapper(session).get("https://google.com/api/v1/test", headers={})

@pytest.mark.parametrize("error, log_message", [
  (KeyError("foo"), "Error parsing information from https://google.com/api/v1/test"),
  (TypeError("foo"), "Error parsing information from https://google.com/api/v1/test"),
  (AuthError(401, "foo"), "Authentication error when creating auth or session."),
  (SessionError(401, "foo"), "Authentication error when creating auth or session."),
])
async def test_errors_are_logged_and_reraised(caplog, error, log_message):
  session = AsyncMock()
  session.get.side_effect = error

  with pytest.raises(type(error)) as exc_info:
    await APIWrapper(session).get("https://google.com/api/v1/test", headers={})

  assert exc_info.value is error
  assert log_message in caplog.text

@asynccontextmanager
async def stalling_server(status_line, close=False):
  """Send at most the headers and part of the body, then stall or hang up."""
  release = asyncio.Event()

  async def handle(reader, writer):
    await reader.readuntil(b"\r\n\r\n")
    if status_line:
      writer.write(f"HTTP/1.1 {status_line}\r\nContent-Type: application/json\r\nContent-Length: 10\r\n\r\n{{".encode())
      await writer.drain()
    if not close:
      await release.wait()
    writer.close()

  server = await asyncio.start_server(handle, "127.0.0.1", 0)
  try:
    yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
  finally:
    release.set()
    server.close()
    await server.wait_closed()

def header_tracer():
  """Record the status of each response whose headers arrived."""
  statuses = []

  async def on_request_end(session, context, params):
    statuses.append(params.response.status)

  trace = aiohttp.TraceConfig()
  trace.on_request_end.append(on_request_end)
  return trace, statuses

@pytest.mark.parametrize("status_line, expected", [
  (None, []), ("200 OK", [200]), ("401 Unauthorized", [401]),
])
async def test_stalled_server_is_a_connection_error(status_line, expected):
  trace, statuses = header_tracer()

  async with stalling_server(status_line) as url:
    async with aiohttp.ClientSession(trace_configs=[trace]) as session:
      with pytest.raises(ApiConnectionError, match="Timeout error"):
        await APIWrapper(session, timeout=0.5).get(url, headers={})

  assert statuses == expected

@pytest.mark.parametrize("method", ["put", "post", "delete"])
@pytest.mark.parametrize("status", [200, 201])
@pytest.mark.parametrize("close", [False, True])
async def test_successful_write_with_a_bad_body_is_not_an_error(method, status, close):
  async with stalling_server(f"{status} OK", close=close) as url:
    async with aiohttp.ClientSession() as session:
      kwargs = {} if method == "delete" else {"body": {}}
      response = await getattr(APIWrapper(session, timeout=0.5), method)(url, headers={}, **kwargs)

      assert response.status == status
      with pytest.raises(ApiConnectionError):
        await async_read_json(response)

@pytest.mark.parametrize("session_timeout", [
  aiohttp.ClientTimeout(total=0.2),
  aiohttp.ClientTimeout(sock_read=0.2),
])
async def test_tighter_session_timeouts_are_kept(session_timeout):
  async with stalling_server(None) as url:
    async with aiohttp.ClientSession(timeout=session_timeout) as session:
      with pytest.raises(ApiConnectionError, match="Timeout error"):
        await asyncio.wait_for(APIWrapper(session, timeout=30).get(url, headers={}), 5)

@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), float("-inf")])
async def test_zero_timeout_fails_without_a_request(timeout):
  session = AsyncMock()

  with pytest.raises(ApiTimeoutError, match="Timeout error"):
    await APIWrapper(session, timeout=timeout).get("https://google.com/api/v1/test", headers={})

  session.get.assert_not_called()

@pytest.mark.asyncio
async def test_api_error_is_not_reported_as_unexpected(caplog):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test', status=404, body="Not found")

    async with aiohttp.ClientSession() as session:
      with pytest.raises(APIError):
        await APIWrapper(session).get("https://google.com/api/v1/test", headers={})

  assert "Something really wrong happened" not in caplog.text


async def test_get_does_not_follow_redirects():
  async with aiohttp.ClientSession() as session:
    with aioresponses() as m:
      m.get(
        "https://example.com/a",
        status=307,
        headers={"Location": "https://evil.example/b"},
      )
      with pytest.raises(APIError):
        await APIWrapper(session).get("https://example.com/a", headers={"Authorization": "Bearer secret"})
      assert {url.host for _, url in m.requests} == {"example.com"}
      calls = m.requests[("GET", aiohttp.client.URL("https://example.com/a"))]
      assert calls[0].kwargs["allow_redirects"] is False
