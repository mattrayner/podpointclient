import asyncio
from datetime import datetime, timezone, timedelta
import logging
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import aiohttp
import pytest

from podpointclient.errors import APIError, ApiConnectionError, ApiTimeoutError
from podpointclient.helpers.functions import (
    async_read_json_value, auth_headers, is_temporary_error, lazy_convert_to_datetime,
    lazy_iso_format_datetime, path_segment,
)

def test_auth_headers():
    expected = {"Content-type": "application/json; charset=UTF-8", "Authorization": "Bearer 1234"}

    assert auth_headers("1234") == expected

def test_lazy_convert_to_datetime(caplog):
    # Correct type but wrong content
    caplog.set_level(logging.WARNING)
    caplog.clear()
    assert lazy_convert_to_datetime("Break Me") is None
    assert caplog.record_tuples == [
        ("podpointclient.helpers.functions", logging.WARNING, "Could not parse datetime (ValueError)")
    ]
    assert "Break Me" not in caplog.text

    # Unsupported data types
    assert lazy_convert_to_datetime(None) is None
    assert lazy_convert_to_datetime(1) is None
    assert lazy_convert_to_datetime(False) is None
    assert lazy_convert_to_datetime({}) is None

    ams = ZoneInfo("Europe/Amsterdam")

    # Successful conversions
    assert lazy_convert_to_datetime("2022-01-25T09:00:00+00:00:00") == datetime(2022,1,25,9,0,0, tzinfo=timezone.utc)
    assert lazy_convert_to_datetime("2022-01-25T09:00:00+01:00:00") == datetime(2022,1,25,9,0,0, tzinfo=ams)
    assert lazy_convert_to_datetime("2022-01-25T09:00:00Z") == datetime(2022,1,25,9,0,0, tzinfo=timezone.utc)

def test_lazy_iso_format_datetime():
    # When passing a non-datetime
    assert lazy_iso_format_datetime(date_time=12345) == None

    # When passing a datetime
    assert lazy_iso_format_datetime(date_time=datetime(2022,1,25,9,0,0, tzinfo=timezone.utc)) == "2022-01-25T09:00:00+00:00"

@pytest.mark.parametrize("value, expected", [
    ("2022-01-25T09:00:00+0100", "2022-01-25T09:00:00+01:00"),
    ("2022-01-25T09:00:00z", "2022-01-25T09:00:00+00:00"),
    ("2022-01-25T09:00:00.5Z", "2022-01-25T09:00:00.500000+00:00"),
    ("2022-01-25T09:00:00.5z", "2022-01-25T09:00:00.500000+00:00"),
    ("2022-01-25T09:00:00.1234567-0530", "2022-01-25T09:00:00.123456-05:30"),
    ("2022-01-25", "2022-01-25T00:00:00+00:00"),
])
def test_lazy_convert_to_datetime_unusual_formats(value, expected):
    assert lazy_convert_to_datetime(value).isoformat() == expected


@pytest.mark.parametrize("status, body, expected", [
    (429, "", True),
    (500, None, True),
    (503, "<html>", True),
    (400, '{"error": {"message": "TOO_MANY_ATTEMPTS_TRY_LATER : Try again later."}}', True),
    (400, {"error": {"message": "QUOTA_EXCEEDED"}}, True),
    (403, '{"error": {"status": "RESOURCE_EXHAUSTED"}}', True),
    (403, '{"error": {"errors": [{"reason": "rateLimitExceeded"}]}}', True),
    (403, {"error": {"errors": ["x", {"reason": "userRateLimitExceeded"}]}}, True),
    (403, '{"error": {"errors": [{"reason": "forbidden"}]}}', False),
    (403, '{"error": {"errors": 5}}', False),
    (403, '"Forbidden"', True),
    (403, "null", True),
    (403, "[]", True),
    (403, None, False),
    (400, "[" * 100000 + "]" * 100000, False),
    (400, '{"error": {"message": "INVALID_PASSWORD"}}', False),
    (400, '{"error": {"message": "INVALID_REFRESH_TOKEN"}}', False),
    (400, '{"error": "invalid_grant"}', False),
    (400, '{"error": {"message": 5}}', False),
    (400, '["not", "a", "dict"]', False),
    (400, "not json", False),
    (401, None, False),
])
def test_is_temporary_error(status, body, expected):
    assert is_temporary_error(status, body) is expected


@pytest.mark.parametrize("value", ["2022-01-25T09:00:00", "2022-01-25 09:00:00.5", "2022-01-25"])
def test_lazy_convert_to_datetime_assumes_utc(value):
    assert lazy_convert_to_datetime(value).utcoffset() == timedelta(0)


@pytest.mark.parametrize("value", [True, False, 1.5, [], {}, object()])
def test_path_segment_rejects_non_str_or_int(value):
    with pytest.raises(APIError):
        path_segment(value)


async def test_async_read_json_value_releases_on_success_and_parse_errors():
    ok = AsyncMock(status=200)
    ok.json.return_value = {"ok": True}
    ok.release = Mock()
    ok.close = Mock()
    assert await async_read_json_value(ok) == {"ok": True}
    ok.release.assert_called_once_with()
    ok.close.assert_not_called()

    for error in (
        aiohttp.ContentTypeError(Mock(), ()),
        ValueError("bad json"),
        RecursionError("too deep"),
    ):
        bad = AsyncMock(status=200)
        bad.json.side_effect = error
        bad.release = Mock()
        bad.close = Mock()
        with pytest.raises(APIError):
            await async_read_json_value(bad)
        bad.release.assert_called_once_with()
        bad.close.assert_not_called()


@pytest.mark.parametrize("error,expected", [
    (asyncio.TimeoutError(), ApiTimeoutError),
    (aiohttp.ClientPayloadError(), ApiConnectionError),
])
async def test_async_read_json_value_closes_on_transport_errors(error, expected):
    response = AsyncMock(status=200)
    response.json.side_effect = error
    response.release = Mock()
    response.close = Mock()
    with pytest.raises(expected):
        await async_read_json_value(response)
    response.close.assert_called_once_with()
    response.release.assert_not_called()
