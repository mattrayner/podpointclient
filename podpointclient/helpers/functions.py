"""A set of helper functions used internally"""
import asyncio
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from json import loads
import logging
import re
from typing import Any, TypeVar, cast
from urllib.parse import quote

import aiohttp

from ..errors import APIError, ApiConnectionError, ApiTimeoutError
from .redact import redact_text


HEADERS = {"Content-type": "application/json; charset=UTF-8"}

# Google's Identity Toolkit reports throttling as a 400 with one of these
# messages, which must not look like rejected credentials.
TEMPORARY_ERROR_MESSAGES = ("TOO_MANY_ATTEMPTS_TRY_LATER", "QUOTA_EXCEEDED")
TEMPORARY_ERROR_REASONS = ("rateLimitExceeded", "userRateLimitExceeded")
# Google's messages when our API key, rather than the credentials, is the problem
API_KEY_ERROR_MESSAGES = ("API key not valid", "API key expired")

_LOGGER: logging.Logger = logging.getLogger(__name__)

def as_dict(value: Any) -> dict[str, Any]:
    """Return value if it is a dict, otherwise an empty dict."""
    return value if isinstance(value, dict) else {}

def request_timeout(
    session: aiohttp.ClientSession | None,
    timeout: float | None,
) -> aiohttp.ClientTimeout:
    """Our total timeout, keeping any tighter settings of the session."""
    session_timeout = getattr(session, "timeout", None)
    if not isinstance(session_timeout, aiohttp.ClientTimeout):
        return aiohttp.ClientTimeout(total=timeout)

    totals = [value for value in (timeout, session_timeout.total) if value]
    return aiohttp.ClientTimeout(
        total=min(totals, default=None),
        connect=session_timeout.connect,
        sock_connect=session_timeout.sock_connect,
        sock_read=session_timeout.sock_read
    )

def auth_headers(access_token: str | None) -> dict[str, str]:
    """Given an access token, return the headers we should send to pod point."""
    auth_header = {"Authorization": f"Bearer {access_token}"}
    combined_headers = HEADERS.copy()
    combined_headers.update(auth_header)
    return combined_headers

def path_segment(value: object) -> str:
    """Encode an identifier so that it is always exactly one segment of a URL path"""
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int)):
        raise APIError("Unable to build a Pod Point URL from an invalid identifier")
    segment = str(value)
    if segment in ("", ".", ".."):
        raise APIError("Unable to build a Pod Point URL from an invalid identifier")
    return quote(segment, safe="")

async def async_read_json_value(response: aiohttp.ClientResponse) -> Any:
    """Read any JSON value from a response, raising library errors.

    These are never AuthError or SessionError, as an unreadable reply (such as a
    maintenance page) does not mean the credentials are wrong."""
    closed = False
    try:
        return await response.json()
    except aiohttp.ContentTypeError:
        raise APIError(
            f"Unexpected non-JSON response ({response.status}) from Pod Point",
            status=response.status
        ) from None  # the aiohttp error holds the request URL
    except (ValueError, RecursionError):
        raise APIError(
            f"Invalid JSON in response ({response.status}) from Pod Point",
            status=response.status
        ) from None
    # Before ClientError, as aiohttp's timeouts are both
    except asyncio.TimeoutError as exception:
        closed = True
        if hasattr(response, "close"):
            response.close()
        raise ApiTimeoutError(
            f"Timeout reading response from Pod Point - {redact_text(exception)}",
            status=response.status
        ) from None
    except aiohttp.ClientError as exception:
        closed = True
        if hasattr(response, "close"):
            response.close()
        raise ApiConnectionError(
            f"Error reading response from Pod Point - {redact_text(exception)}",
            status=response.status
        ) from None
    finally:
        if not closed and hasattr(response, "release"):
            response.release()

async def async_read_json(response: aiohttp.ClientResponse) -> dict[str, Any] | None:
    """As async_read_json_value, but only accepting a JSON object (or null)."""
    json = await async_read_json_value(response)

    if json is not None and not isinstance(json, dict):
        raise APIError(
            f"Unexpected JSON in response ({response.status}) from Pod Point",
            status=response.status
        )

    return cast(dict[str, Any] | None, json)

def is_temporary_error(status: int, body: Any) -> bool:
    """Is an error response temporary (rate limiting or a server error), rather
    than a rejection of the request or credentials?"""
    if status in (408, 429) or status >= 500:
        return True

    if body is None:
        return False

    try:
        if isinstance(body, str):
            try:
                body = loads(body)
            except (ValueError, RecursionError):
                # Pod Point and Google reject credentials with JSON. A 403 page which
                # is not JSON comes from something in front of them blocking requests
                return status == 403
        if not isinstance(body, dict):
            return status == 403
        error = body["error"]
        message = error.get("message")
        error_status = error.get("status")
        reasons = [
            item.get("reason") for item in error.get("errors") or [] if isinstance(item, dict)
        ]
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False

    if isinstance(message, str) and message.split(" ", 1)[0] in TEMPORARY_ERROR_MESSAGES:
        return True
    if any(reason in TEMPORARY_ERROR_REASONS for reason in reasons):
        return True
    return bool(error_status == "RESOURCE_EXHAUSTED")

def is_api_key_error(status: int, body: Any) -> bool:
    """Has Google rejected the API key, which says nothing about the credentials?"""
    if status != 400:
        return False

    try:
        if isinstance(body, str):
            body = loads(body)
        message = body["error"]["message"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return False

    return isinstance(message, str) and message.startswith(API_KEY_ERROR_MESSAGES)

def lazy_convert_to_datetime(date_string: str | None) -> datetime | None:
    """Convert a string datetime representation to a time-zoned datetime object.

    A string without an offset is taken to be UTC."""
    if date_string is None or not isinstance(date_string, str):
        return None

    # Convert a 'Z' or 'z' ending string to +00:00 for correct support
    date_string = re.sub(r"[zZ]$", "+00:00", date_string)

    # Python 3.9 and 3.10 only accept offsets with a colon, and fractions of
    # exactly 3 or 6 digits
    date_string = re.sub(r"(T[\d:.]+[+-]\d{2})(\d{2})$", r"\1:\2", date_string)
    date_string = re.sub(
        r"(T\d{2}:\d{2}:\d{2})\.(\d+)",
        lambda match: f"{match[1]}.{match[2][:6].ljust(6, '0')}",
        date_string
    )

    date_time: datetime | None = None
    # Example: 2022-01-25T09:00:00+00:00
    try:
        date_time = datetime.fromisoformat(date_string)
    except ValueError as error:
        _LOGGER.warning(
            "Could not parse datetime (%s)",
            type(error).__name__,
        )

    if date_time is not None and date_time.tzinfo is None:
        date_time = date_time.replace(tzinfo=UTC)

    return date_time

def lazy_iso_format_datetime(date_time: datetime | None) -> str | None:
    """Format a datetime object into an iso_format, if a datetime is passed."""
    if not isinstance(date_time, datetime):
        return None

    return date_time.isoformat()

_Built = TypeVar("_Built")

def build_each(
    build: Callable[[Any], _Built],
    items: Iterable[Any],
    item_type: str,
    require_one: bool = True,
    status: int | None = None,
) -> list[_Built]:
    """Build an object for each item which is not null, skipping any which cannot be read.

    Raises an APIError if none of them can be, as that is not the same as having none,
    unless require_one is False because the caller checks that itself."""
    built: list[_Built] = []
    skipped = False
    for item in items:
        if item is None:
            continue
        try:
            built.append(build(item))
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            skipped = True
            # The item and the error message can both hold personal information
            _LOGGER.warning(
                "Skipping a %s which could not be read (%s)", item_type, type(error).__name__
            )
    if require_one and skipped and not built:
        raise APIError(f"Unable to read any {item_type} from Pod Point", status=status)
    return built
