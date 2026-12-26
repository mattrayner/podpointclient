"""Wrapper around calls to the pod point API"""
import asyncio
import math
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import logging
from socket import gaierror
import time
from typing import Any, NoReturn

import aiohttp

from ..errors import APIError, AuthError, SessionError, ApiConnectionError, ApiTimeoutError, ApiServerError
from .functions import is_api_key_error, is_temporary_error, request_timeout
from .redact import debug_error_body, redact_body, redact_text

TIMEOUT = 10
# The longest wait to report from a Retry-After header, in seconds
MAX_RETRY_AFTER = 3600
# The statuses which mean that sign in or session creation rejected the credentials
REJECTION_STATUSES = (400, 401, 403, 422)

_LOGGER: logging.Logger = logging.getLogger(__name__)


def _retry_after(value: Any) -> float | None:
    """Seconds to wait, from a Retry-After header holding seconds or an HTTP date"""
    if not isinstance(value, str):
        return None

    value = value.strip()
    try:
        if re.fullmatch(r"\d+", value, re.ASCII):
            seconds = float(value)
        else:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=UTC)
            seconds = (date - datetime.now(UTC)).total_seconds()
    except (TypeError, ValueError, OverflowError):
        return None

    if seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER)


class APIWrapper:
    """Wrapper around calls to the pod point API"""
    def __init__(
        self,
        session: aiohttp.ClientSession | None = None,
        timeout: float | None = TIMEOUT,
        http_debug: bool = False
    ) -> None:
        self._timeout: float | None = timeout
        self._http_debug: bool = http_debug
        self._session: aiohttp.ClientSession | None = session

    def set_session(self, session: aiohttp.ClientSession | None) -> None:
        """Attach an HTTP session to this wrapper."""
        self._session = session

    async def request(
        self,
        method: str,
        url: str,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        body: Any = None,
        exception_class: type[APIError] = APIError,
    ) -> aiohttp.ClientResponse:
        """Make an HTTP request using the named method."""
        if method == "get":
            return await self.get(url=url, headers=headers, params=params, exception_class=exception_class)
        if method == "put":
            return await self.put(url=url, body=body, headers=headers, params=params, exception_class=exception_class)
        if method == "post":
            return await self.post(url=url, body=body, headers=headers, params=params, exception_class=exception_class)
        if method == "patch":
            return await self.patch(url=url, body=body, headers=headers, params=params, exception_class=exception_class)
        if method == "delete":
            return await self.delete(url=url, headers=headers, params=params, exception_class=exception_class)
        raise ValueError(f"Method '{method}' not supported")

    async def get(
        self,
        url: str,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Make a GET request"""
        return await self.__wrapper(
            method="get",
            url=url,
            params=params,
            headers=headers,
            exception_class=exception_class
        )

    async def put(
        self,
        url: str,
        body: Any,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Make a PUT request"""
        return await self.__wrapper(
            method="put",
            url=url,
            params=params,
            data=body,
            headers=headers,
            exception_class=exception_class
        )

    async def post(
        self,
        url: str,
        body: Any,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Make a POST request"""
        return await self.__wrapper(
            method="post",
            url=url,
            params=params,
            data=body,
            headers=headers,
            exception_class=exception_class
        )

    async def patch(
        self,
        url: str,
        body: Any,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Make a PATCH request"""
        return await self.__wrapper(
            method="patch",
            url=url,
            params=params,
            data=body,
            headers=headers,
            exception_class=exception_class
        )

    async def delete(
        self,
        url: str,
        headers: dict[str, Any],
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Make a DELETE request"""
        return await self.__wrapper(
            method="delete",
            url=url,
            params=params,
            headers=headers,
            exception_class=exception_class
        )

    async def __wrapper(
        self,
        method: str,
        url: str,
        data: Any = None,
        headers: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        exception_class: type[APIError] = APIError
    ) -> aiohttp.ClientResponse:
        """Get information from the API."""
        if data is None:
            data = {}
        if headers is None:
            headers = {}
        if params is None:
            params = {}

        try:
            # As before, a timeout that is not finite and positive fails without making a request
            if self._timeout is not None and (
                not math.isfinite(self._timeout) or self._timeout <= 0
            ):
                raise asyncio.TimeoutError()

            timeout = request_timeout(self._session, self._timeout)
            start_time = time.monotonic()
            _LOGGER.debug("%s %s", method.upper(), redact_text(url))

            if method not in ("get", "put", "post", "patch", "delete"):
                raise ValueError(f'Method \'{method}\' not supported')

            session = self._session
            if session is None:
                raise RuntimeError("HTTP session is not initialised")

            response: aiohttp.ClientResponse | None = None

            # Requests never follow redirects, as a 3xx would leak Authorization
            # headers or body credentials to another host
            if method == "get":
                response = await session.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=timeout,
                    allow_redirects=False,
                )

            elif method == "put":
                response = await session.put(
                    url,
                    headers=headers,
                    params=params,
                    json=data,
                    timeout=timeout,
                    allow_redirects=False
                )

            elif method == "post":
                if isinstance(data, str):
                    response = await session.post(
                        url,
                        headers=headers,
                        params=params,
                        data=data,
                        timeout=timeout,
                        allow_redirects=False
                    )
                else:
                    response = await session.post(
                        url,
                        headers=headers,
                        params=params,
                        json=data,
                        timeout=timeout,
                        allow_redirects=False
                    )

            elif method == "patch":
                response = await session.patch(
                    url,
                    headers=headers,
                    params=params,
                    json=data,
                    timeout=timeout,
                    allow_redirects=False
                )

            elif method == "delete":
                response = await session.delete(
                    url,
                    headers=headers,
                    params=params,
                    timeout=timeout,
                    allow_redirects=False
                )

            if response is None:
                raise APIError(
                    "Unexpected error from Pod Point API. \
Received a None response when querying."
                )

            end_time = time.monotonic()
            _LOGGER.debug("%s - %ss", response.status, end_time - start_time)

            if response.status < 200 or response.status > 204:
                await self.__handle_response_error(
                    response=response,
                    exception_class=exception_class
                )

            # Read the body here, so that a timeout or dropped connection while
            # receiving it is handled below. aiohttp caches it for the caller.
            # Not for writes: the API has already accepted them.
            if method == "get":
                await response.read()

            return response

        except asyncio.TimeoutError as exception:
            message = redact_text(f"Timeout error fetching information from {url} - {exception}")
            # aiohttp errors can hold the request URL, so are not chained
            raise ApiTimeoutError(message) from None

        except (KeyError, TypeError) as exception:
            _LOGGER.error(
                "Error parsing information from %s - %s",
                redact_text(url),
                redact_text(exception),
            )
            raise exception

        except (aiohttp.ClientError, gaierror) as exception:
            message = redact_text(f"Error connecting to Pod Point ({url}) - {exception}")
            _LOGGER.debug("Connection error type: %s", type(exception).__name__)
            raise ApiConnectionError(message) from None

        except ApiServerError:
            raise

        except (AuthError, SessionError) as exception:
            _LOGGER.error(
                "Authentication error when creating auth or session. (%s)",
                type(exception)
            )
            raise exception

        except APIError:
            # An ordinary API error, which the caller handles
            raise

        except Exception as exception:  # pylint: disable=broad-except
            _LOGGER.error("Something really wrong happened")
            raise exception

    async def __handle_response_error(
        self,
        response: aiohttp.ClientResponse,
        exception_class: type[APIError]
    ) -> NoReturn:
        status = response.status
        content_type = getattr(response, "content_type", None)
        closed = False
        try:
            body = await response.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            closed = True
            if hasattr(response, "close"):
                response.close()
            raise
        finally:
            if not closed and hasattr(response, "release"):
                response.release()

        if self._http_debug:
            _LOGGER.debug(debug_error_body(body, content_type))

        if is_temporary_error(status, body):
            headers = getattr(response, "headers", None) or {}
            raise ApiServerError(
                status, redact_body(body), retry_after=_retry_after(headers.get("Retry-After"))
            )

        # Anything else must not tell the caller that their credentials are wrong
        if issubclass(exception_class, (AuthError, SessionError)) and (
            status not in REJECTION_STATUSES or is_api_key_error(status, body)
        ):
            raise APIError(f"Request failed ({status}) - {redact_body(body)}", status=status)

        error = exception_class(status, redact_body(body))
        error.status = status
        raise error
