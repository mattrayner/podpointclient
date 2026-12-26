"""Session module handled session lifecycle"""
import logging
from typing import Optional

import aiohttp
from .functions import async_read_json, auth_headers

from ..errors import APIError, SessionError
from ..endpoints import API_BASE_URL, SESSIONS
from .api_wrapper import APIWrapper, TIMEOUT
from .redact import redact

_LOGGER: logging.Logger = logging.getLogger(__name__)

class Session:
    """Session lifecycle handler"""
    def __init__(
        self,
        email: str,
        password: str,
        access_token: Optional[str],
        session: Optional[aiohttp.ClientSession] = None,
        http_debug: Optional[bool] = None,
        timeout: Optional[float] = TIMEOUT
    ) -> None:
        self.email: str = email
        self.password: str = password
        self.access_token: Optional[str] = access_token
        self.session_id: Optional[str] = None
        self.user_id: Optional[str] = None
        # HTTP status of the last session response
        self.response_status: Optional[int] = None
        self._session: Optional[aiohttp.ClientSession] = session
        self._http_debug: bool = http_debug if http_debug is not None else False
        self._timeout: Optional[float] = timeout

    async def create(self) -> bool:
        """Create a session using credentials passed in initialisation"""
        return_value = False

        try:
            wrapper = APIWrapper(
                session=self._session, timeout=self._timeout, http_debug=self._http_debug
            )
            response = await wrapper.post(
                url=f"{API_BASE_URL}{SESSIONS}",
                body={"email": self.email, "password": self.password},
                headers=auth_headers(self.access_token),
                exception_class=SessionError
            )
            self.response_status = response.status

            json = await async_read_json(response)

            if self._http_debug:
                _LOGGER.debug(redact(json))

            if json and json.get('sessions', None):
                sessions = json['sessions']
                user_id = sessions['user_id']
                session_id = sessions['id']
                if (
                    user_id is None
                    or isinstance(user_id, bool)
                    or not isinstance(user_id, (str, int))
                    or str(user_id).strip() in ("", ".", "..")
                ):
                    raise APIError(
                        "Unexpected session data from Pod Point",
                        status=self.response_status,
                    )
                # Pod Point sends an int, but it is only used in URLs
                self.user_id = str(user_id)
                self.session_id = session_id
                return_value = True
        except TypeError:
            raise APIError(
                "Unexpected session data from Pod Point", status=self.response_status
            ) from None
        except KeyError as exception:
            # The session was accepted, so this is not a SessionError
            raise APIError(
                f"Error processing session response ({self.response_status}). "
                f"({type(exception).__name__})",
                status=self.response_status
            ) from None

        return return_value
