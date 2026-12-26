"""Auth module for pod point, handled access token lifecycle."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
import logging
import math
import time
from typing import Any, NoReturn
from urllib.parse import urlencode

import aiohttp

from ..errors import (
    APIError, ApiConnectionError, ApiServerError, ApiTimeoutError, AuthError, MfaError,
    MfaInvalidCode, MfaRequired, SessionError
)
from .session import Session
from ..endpoints import (
    GOOGLE_BASE_URL, PASSWORD_VERIFY, GOOGLE_TOKEN_BASE_URL, TOKEN,
    MFA_START, MFA_FINALIZE,
)
from .functions import HEADERS, async_read_json, is_temporary_error, request_timeout
from .api_wrapper import APIWrapper, TIMEOUT, _retry_after
from .redact import debug_error_body, redact_body

_LOGGER: logging.Logger = logging.getLogger(__name__)

# Seconds before the real expiry at which an access token is replaced
EXPIRY_MARGIN = 60
# Seconds within which a rejected replacement token is not itself replaced
REPLACEMENT_INTERVAL = 300

class Auth():
    """Manages authentication lifecycle for a user"""
    def __init__(
        self,
        email: str,
        password: str,
        session: aiohttp.ClientSession | None = None,
        http_debug: bool | None = None,
        refresh_token: str | None = None,
        on_refresh_token: Callable[[str], None] | None = None,
        timeout: float | None = TIMEOUT,
        ensure_session: Callable[[], Awaitable[aiohttp.ClientSession]] | None = None,
    ) -> None:
        self.email: str = email
        self.password: str = password
        self.access_token: str | None = None
        self.refresh_token: str | None = refresh_token
        self._on_refresh_token: Callable[[str], None] | None = on_refresh_token
        self._reported_refresh_token: str | None = refresh_token
        self._token_lock = asyncio.Lock()
        # The last token which replaced a rejected one, and when
        self._replacement: tuple[str | None, float] | None = None
        self._mfa_pending_credential: str | None = None
        self._mfa_enrollment_id: str | None = None
        self._mfa_session_info: str | None = None
        self.access_token_expiry: datetime | None = None
        self.session: Session | None = None
        # A token still waiting for its first session, with what it was made from
        self._awaiting_session: tuple[datetime, tuple[str | None, ...]] | None = None
        self._session: aiohttp.ClientSession | None = session
        self._ensure_session: Callable[[], Awaitable[aiohttp.ClientSession]] | None = ensure_session
        self._timeout: float | None = timeout
        self._http_debug: bool = http_debug if http_debug is not None else False
        self._api_wrapper: APIWrapper = APIWrapper(
            session=self._session, timeout=timeout, http_debug=self._http_debug
        )

    def set_session(self, session: aiohttp.ClientSession | None) -> None:
        """Attach an HTTP session to Auth and its API wrapper."""
        self._session = session
        self._api_wrapper.set_session(session)

    async def _async_ensure_session(self) -> aiohttp.ClientSession:
        session = self._session
        if session is None:
            if self._ensure_session is None:
                raise RuntimeError("HTTP session is not initialised")
            session = await self._ensure_session()
            self.set_session(session)
        return session

    @property
    def user_id(self) -> str | None:
        """Return the user_id for a given session"""
        if self.session:
            return self.session.user_id
        return None

    def check_access_token(self) -> bool:
        """Does the current access token need refreshing?"""
        access_token_not_expired: bool = self.access_token_expired() is False

        return bool(self.access_token_set() and access_token_not_expired)

    def access_token_set(self) -> bool:
        return (
                self.access_token is not None and self.access_token_expiry is not None
        )

    def access_token_expired(self) -> bool:
        """Is the current access token expired"""
        return (
            self.access_token_set()
            and self.access_token_expiry is not None
            # astimezone() treats a naive value, set by a caller, as local time
            and datetime.now(UTC) > self.access_token_expiry.astimezone(UTC)
        )

    async def async_update_access_token(self) -> bool:
        """Update access token, if needed."""
        async with self._token_lock:
            if self.check_access_token():
                return True
            return await self._async_update_session()

    async def async_replace_rejected_token(self, rejected_token: str | None) -> bool:
        """Get a new access token, after Pod Point rejected the one that was sent.

        False if that token was itself a recent replacement, as an endpoint which
        rejects every token would otherwise mean signing in on every call."""
        async with self._token_lock:
            # A different token means that another request has already replaced it
            if self.access_token == rejected_token:
                if self._replacement is not None:
                    token, replaced_at = self._replacement
                    if token == rejected_token and time.monotonic() - replaced_at < REPLACEMENT_INTERVAL:
                        return False
                self.access_token_expiry = None
            if not self.check_access_token():
                await self._async_update_session()
                self._replacement = (self.access_token, time.monotonic())
            return True

    async def _async_update_session(self) -> bool:
        try:
            access_token_updated: bool = True
            if not self._resume_awaiting_session():
                _LOGGER.debug('Updating access token')
                refresh = bool(self.refresh_token)
                try:
                    access_token_updated = await self.__update_access_token(refresh=refresh)
                except AuthError as exception:
                    # A rejected refresh token (revoked or expired) will never work
                    # again, so sign in with the password instead.
                    if not (refresh and self.password and getattr(exception, "status", None) == 400):
                        raise
                    _LOGGER.debug("Refresh token rejected, signing in with password")
                    self.refresh_token = None
                    access_token_updated = await self.__update_access_token(refresh=False)

                _LOGGER.debug(
                    "Updated access token. New expiration: %s",
                    self.access_token_expiry
                )

                self._report_refresh_token()
            try:
                http_session = await self._async_ensure_session()
                session = Session(
                    email=self.email,
                    password=self.password,
                    access_token=self.access_token,
                    session=http_session,
                    http_debug=self._http_debug,
                    timeout=self._timeout
                )
                session_created = await session.create()
            except ApiConnectionError as exception:
                # Discarding the token would mean signing in again on every call
                # for as long as Pod Point is unavailable
                if self._has_session():
                    _LOGGER.debug("Keeping the existing session. %s", exception)
                    return access_token_updated
                if self.access_token_expiry is not None:
                    self._awaiting_session = (self.access_token_expiry, self._token_source())
                self.access_token_expiry = None
                raise
            except BaseException:  # includes cancellation
                # Without a session there is no user_id, so don't treat the
                # access token as usable on the next call.
                self.access_token_expiry = None
                raise

            if session_created is False:
                self.access_token_expiry = None
                # Not a SessionError: nothing suggests the credentials are bad
                raise APIError(
                    "No session data in response from Pod Point",
                    status=session.response_status
                )

            self.session = session

            return access_token_updated
        except MfaRequired:
            raise
        except AuthError as exception:
            _LOGGER.error("Error updating access token. %s", exception)
            raise exception
        except SessionError as exception:
            _LOGGER.error("Error creating session. %s", exception)
            raise exception

    def _has_session(self) -> bool:
        """Is there a session from an earlier success with these credentials?"""
        return bool(
            self.session
            and self.session.user_id
            and self.session.email == self.email
            and self.session.password == self.password
        )

    def _token_source(self) -> tuple[str | None, ...]:
        return (self.email, self.password, self.access_token, self.refresh_token)

    def _resume_awaiting_session(self) -> bool:
        """Reuse a token which has no session yet, if it is still valid"""
        awaiting, self._awaiting_session = self._awaiting_session, None
        if awaiting is None:
            return False
        expiry, source = awaiting
        if source != self._token_source() or datetime.now(UTC) > expiry:
            return False
        self.access_token_expiry = expiry
        return True

    async def __update_access_token(self, refresh: bool = False) -> bool:
        return_value = False
        id_token_response = 'idToken'
        refresh_token_response = 'refreshToken'
        expires_in_response = 'expiresIn'

        body: str | dict[str, Any]
        response: aiohttp.ClientResponse | None = None
        try:
            http_session = await self._async_ensure_session()
            self._api_wrapper.set_session(http_session)

            if refresh:
                _LOGGER.debug('Refreshing access token')
                headers = HEADERS.copy()
                headers["Content-type"] = 'application/x-www-form-urlencoded'

                url = f"{GOOGLE_TOKEN_BASE_URL}{TOKEN}"
                body = urlencode(
                    {"grant_type": "refresh_token", "refresh_token": self.refresh_token}
                )

                id_token_response = 'id_token'
                refresh_token_response = 'refresh_token'
                expires_in_response = 'expires_in'
            else:
                _LOGGER.debug('Getting a new access token')

                url = f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}"
                body = {"email": self.email, "returnSecureToken": True, "password": self.password}
                headers = HEADERS.copy()

            response = await self._api_wrapper.post(
                url=url,
                body=body,
                headers=headers,
                exception_class=AuthError)

            if response.status != 200:
                await self.__handle_response_error(response)

            json = await async_read_json(response)
            if json is None:
                raise APIError(
                    "Empty authentication response from Pod Point", status=response.status
                )
            if not refresh and json.get("mfaPendingCredential"):
                self._prepare_mfa(json)
                raise MfaRequired()
            access_token = json[id_token_response]
            refresh_token = json[refresh_token_response]
            if not isinstance(access_token, str) or not access_token:
                raise ValueError("Invalid access token")
            if refresh_token is not None and (
                not isinstance(refresh_token, str) or not refresh_token
            ):
                raise ValueError("Invalid refresh token")
            lifetime = int(json[expires_in_response])
            # No more than half the lifetime, so a new token is never already stale
            margin = min(EXPIRY_MARGIN, max(lifetime, 0) // 2)
            expiry = datetime.now(UTC) + timedelta(seconds=lifetime - margin)
            self.access_token = access_token
            self.refresh_token = refresh_token
            self.access_token_expiry = expiry
            return_value = True

            if self._http_debug:
                _LOGGER.debug("Received authentication token response")
        except AuthError as exception:
            raise exception
        # The credentials were accepted, so a malformed response is not an AuthError
        except KeyError as exception:
            status = response.status if response is not None else None
            raise APIError(
                f"Error processing access token response ({status}). "
                f"({type(exception).__name__})",
                status=status
            ) from None
        except (TypeError, ValueError, OverflowError) as exception:
            status = response.status if response is not None else None
            raise APIError(
                f"Error processing access token response ({status}). "
                f"({type(exception).__name__})",
                status=status
            ) from None
        except APIError as exception:
            raise exception

        return return_value

    def _report_refresh_token(self) -> None:
        """Tell the caller about a refresh token it has not seen yet"""
        if (
            self._on_refresh_token is None
            or self.refresh_token is None
            or self.refresh_token == self._reported_refresh_token
        ):
            return
        try:
            self._on_refresh_token(self.refresh_token)
            self._reported_refresh_token = self.refresh_token
        except Exception as exception:  # pylint: disable=broad-except
            _LOGGER.error("on_refresh_token callback failed (%s)", type(exception).__name__)

    def _prepare_mfa(self, response: dict[str, Any]) -> None:
        self._mfa_pending_credential = None
        self._mfa_enrollment_id = None
        self._mfa_session_info = None
        mfa_info = response.get("mfaInfo", [])
        if not isinstance(mfa_info, list):
            raise MfaError(200, "Expected exactly one enrolled SMS factor")
        phone_factors = []
        for factor in mfa_info:
            if not isinstance(factor, dict):
                raise MfaError(200, "Expected exactly one enrolled SMS factor")
            enrollment_id = factor.get("mfaEnrollmentId")
            if factor.get("phoneInfo") and isinstance(enrollment_id, str) and enrollment_id:
                phone_factors.append(enrollment_id)
        if len(phone_factors) != 1:
            raise MfaError(200, "Expected exactly one enrolled SMS factor")
        pending_credential = response.get("mfaPendingCredential")
        if not isinstance(pending_credential, str) or not pending_credential:
            raise MfaError(200, "Expected exactly one enrolled SMS factor")
        self._mfa_enrollment_id = phone_factors[0]
        self._mfa_pending_credential = pending_credential

    async def async_start_mfa(self) -> None:
        """Request an SMS code after password sign-in raises MfaRequired."""
        async with self._token_lock:
            if not self._mfa_pending_credential:
                raise MfaError(400, "No pending two-step verification")
            self._mfa_session_info = None
            try:
                response = await self._mfa_request(MFA_START, {
                    "mfaPendingCredential": self._mfa_pending_credential,
                    "mfaEnrollmentId": self._mfa_enrollment_id,
                    "phoneSignInInfo": {},
                })
            except ApiServerError as exception:
                # Callers expect only MfaError when starting the challenge
                raise MfaError(exception.status, "Verification request failed") from exception
            phone_info = response.get("phoneResponseInfo")
            if not isinstance(phone_info, dict):
                raise MfaError(200, "Missing SMS session")
            session_info = phone_info.get("sessionInfo")
            if not isinstance(session_info, str) or not session_info:
                raise MfaError(200, "Missing SMS session")
            self._mfa_session_info = session_info

    async def async_complete_mfa(self, code: str) -> bool:
        """Verify the SMS code and create the Pod Point session."""
        async with self._token_lock:
            if not self._mfa_session_info:
                raise MfaError(400, "No active SMS challenge")
            response = await self._mfa_request(MFA_FINALIZE, {
                "mfaPendingCredential": self._mfa_pending_credential,
                "mfaEnrollmentId": self._mfa_enrollment_id,
                "phoneVerificationInfo": {"sessionInfo": self._mfa_session_info, "code": code},
            })
            self._mfa_pending_credential = None
            self._mfa_enrollment_id = None
            self._mfa_session_info = None
            refresh_token = response.get("refreshToken")
            if not isinstance(refresh_token, str) or not refresh_token:
                raise MfaError(200, "Missing refresh token after verification")
            # Finalize does not return an expiry. Exchange the refresh token to
            # obtain the usual access token, expiry and Pod Point session.
            self.refresh_token = refresh_token
        return await self.async_update_access_token()

    async def _mfa_request(self, url: str, body: dict[str, Any]) -> dict[str, Any]:
        # MFA request and response bodies contain one-time credentials.
        if self._timeout is not None and (
            not math.isfinite(self._timeout) or self._timeout <= 0
        ):
            raise ApiTimeoutError("Timeout error contacting the verification service")
        try:
            session = await self._async_ensure_session()
            async with session.post(
                url,
                json=body,
                timeout=request_timeout(session, self._timeout),
                allow_redirects=False,
            ) as response:
                headers = getattr(response, "headers", None) or {}
                retry_after = _retry_after(headers.get("Retry-After"))
                # Rate limiting and server errors are worth retrying, whatever the body
                if is_temporary_error(response.status, None):
                    raise ApiServerError(
                        response.status, "Verification request failed", retry_after=retry_after
                    )
                try:
                    payload = await response.json()
                except (ValueError, aiohttp.ContentTypeError, RecursionError):
                    payload = None
                    if response.status != 403:
                        raise MfaError(response.status, "Invalid verification response") from None
                if not isinstance(payload, dict):
                    if response.status == 403:
                        raise ApiServerError(
                            response.status, "Verification request failed", retry_after=retry_after
                        )
                    raise MfaError(response.status, "Invalid verification response")
                if response.status != 200:
                    if is_temporary_error(response.status, payload):
                        raise ApiServerError(
                            response.status, "Verification request failed", retry_after=retry_after
                        )
                    error = payload.get("error")
                    if isinstance(error, dict) and error.get("message") == "INVALID_CODE":
                        raise MfaInvalidCode(response.status, "Incorrect verification code")
                    raise MfaError(response.status, "Verification request failed")
                return payload
        except (aiohttp.ClientError, asyncio.TimeoutError):
            raise MfaError(0, "Could not contact the verification service") from None

    async def __handle_response_error(self, response: aiohttp.ClientResponse) -> NoReturn:
        status = response.status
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
            _LOGGER.debug(debug_error_body(body, getattr(response, "content_type", None)))

        # The wrapper has already raised for error statuses, so this is an
        # unexpected success status, which says nothing about the credentials
        raise APIError(
            f"Unexpected response ({status}) - {redact_body(body)}", status=status
        )
