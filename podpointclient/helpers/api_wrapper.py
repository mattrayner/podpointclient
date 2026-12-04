"""Wrapper around calls to the pod point API"""
import asyncio
from typing import Any, Dict
import time
import logging
from socket import gaierror
import aiohttp

from ..errors import APIError, AuthError, SessionError, ApiConnectionError, ApiServerError
from .functions import is_temporary_error

TIMEOUT=10
HEADERS = {"Content-type": "application/json; charset=UTF-8"}

_LOGGER: logging.Logger = logging.getLogger(__package__)


class APIWrapper:
    """Wrapper around calls to the pod point API"""
    def __init__(self, session: aiohttp.ClientSession, timeout: int = TIMEOUT) -> None:
        self._timeout: int = timeout
        self._session: aiohttp.ClientSession = session

    async def get(
        self,
        url: str,
        headers: Dict[str, Any],
        params: Dict[str, Any] = None,
        exception_class=APIError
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
        headers: Dict[str, Any],
        params: Dict[str, Any] = None,
        exception_class=APIError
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
        headers: Dict[str, Any],
        params: Dict[str, Any] = None,
        exception_class=APIError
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

    async def delete(
        self,
        url: str,
        headers: Dict[str, Any],
        params: Dict[str, Any] = None,
        exception_class=APIError
    ) -> aiohttp.ClientResponse:
        """Make a GET request"""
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
        data: Dict[str, Any] = None,
        headers: Dict[str, Any] = None,
        params: Dict[str, Any] = None,
        exception_class=APIError
    ) -> aiohttp.ClientResponse:
        """Get information from the API."""
        if data is None:
            data = {}
        if headers is None:
            headers = {}
        if params is None:
            params = {}

        try:
            # As before, a timeout of zero or less fails without making a request
            if self._timeout is not None and self._timeout <= 0:
                raise asyncio.TimeoutError()

            timeout = self.__request_timeout()
            start_time = time.time()
            _LOGGER.debug("%s %s", method.upper(), url.split("?", 1)[0])

            response = None

            if method == "get":
                response = await self._session.get(
                    url, headers=headers, params=params, timeout=timeout
                )

            elif method == "put":
                response = await self._session.put(
                    url,
                    headers=headers,
                    params=params,
                    json=data,
                    timeout=timeout
                )

            elif method == "post":
                if isinstance(data, str):
                    response = await self._session.post(
                        url,
                        headers=headers,
                        params=params,
                        data=data,
                        timeout=timeout
                    )
                else:
                    response = await self._session.post(
                        url,
                        headers=headers,
                        params=params,
                        json=data,
                        timeout=timeout
                    )

            elif method == "delete":
                response = await self._session.delete(
                    url, headers=headers, params=params, timeout=timeout
                )

            else:
                raise ValueError(f'Method \'{method}\' not supported')

            if response is None:
                raise APIError(
                    "Unexpected error from Pod Point API. \
Received a None response when querying."
                )

            end_time = time.time()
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
            message = f"Timeout error fetching information from {url} - {exception}"
            raise ApiConnectionError(message) from exception

        except (KeyError, TypeError) as exception:
            _LOGGER.error(
                "Error parsing information from %s - %s",
                url,
                exception,
            )
            raise exception

        except (aiohttp.ClientError, gaierror) as exception:
            message = f"Error connecting to Pod Point ({url}) - {exception}"
            raise ApiConnectionError(message) from exception

        except ApiServerError:
            raise

        except (AuthError, SessionError) as exception:
            _LOGGER.error(
                "Authentication error when creating auth or session. (%s)",
                type(exception)
            )
            raise exception

        except Exception as exception:  # pylint: disable=broad-except
            _LOGGER.error("Something really wrong happened")
            raise exception

    def __request_timeout(self) -> aiohttp.ClientTimeout:
        """Our total timeout, keeping any tighter settings of the session."""
        session_timeout = getattr(self._session, "timeout", None)
        if not isinstance(session_timeout, aiohttp.ClientTimeout):
            return aiohttp.ClientTimeout(total=self._timeout)

        totals = [value for value in (self._timeout, session_timeout.total) if value]
        return aiohttp.ClientTimeout(
            total=min(totals, default=None),
            connect=session_timeout.connect,
            sock_connect=session_timeout.sock_connect,
            sock_read=session_timeout.sock_read
        )

    async def __handle_response_error(self, response: aiohttp.ClientResponse, exception_class):
        status = response.status
        response = await response.text()

        if is_temporary_error(status, response):
            raise ApiServerError(status, response)

        error = exception_class(status, response)
        error.status = status
        raise error
