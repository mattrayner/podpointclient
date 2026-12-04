import asyncio
from unittest.mock import AsyncMock
from urllib import response
import aiohttp
from podpointclient.errors import APIError, ApiConnectionError, AuthError, SessionError
from podpointclient.helpers.api_wrapper import APIWrapper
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

      assert "(401, 'AuthError')" in str(exc_info.value)

@pytest.mark.asyncio     
async def test_connection_errors(aiohttp_client):
  with aioresponses() as m:
    m.get('https://google.com/api/v1/test?foo=bar', timeout=True)

    async with aiohttp.ClientSession() as session:
      wrapper = APIWrapper(session)

      with pytest.raises(ApiConnectionError) as exc_info:   
        await wrapper.get("https://google.com/api/v1/test", headers={}, params={"foo": "bar"})

      assert "Connection Error: Timeout error fetching information from https://google.com/api/v1/test - Connection timeout test" in str(exc_info.value)

async def test_unsupported_method(caplog):
  wrapper = APIWrapper(session=None)

  with pytest.raises(ValueError, match="Method 'patch' not supported"):
    await wrapper._APIWrapper__wrapper(method="patch", url="https://google.com/api/v1/test")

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

@pytest.mark.parametrize("status_line", [None, "200 OK", "401 Unauthorized"])
async def test_stalled_server_is_a_connection_error(status_line):
  release = asyncio.Event()

  async def stall(reader, writer):
    await reader.readuntil(b"\r\n\r\n")
    if status_line:
      writer.write(f"HTTP/1.1 {status_line}\r\nContent-Length: 10\r\n\r\n".encode())
    await release.wait()
    writer.close()

  server = await asyncio.start_server(stall, "127.0.0.1", 0)
  url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"

  try:
    async with aiohttp.ClientSession() as session:
      with pytest.raises(ApiConnectionError, match="Timeout error"):
        await APIWrapper(session, timeout=0.1).get(url, headers={})
  finally:
    release.set()
    server.close()
    await server.wait_closed()
