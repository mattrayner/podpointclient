"""Custom errors"""
from typing import Optional

class APIError(Exception):
    """The most generic APIError"""
    # HTTP status of the response that caused the error, if any
    status: Optional[int] = None

    def __init__(self, *args: object, status: Optional[int] = None) -> None:
        super().__init__(*args)
        if status is not None:
            self.status = status

class AuthError(APIError):
    """An error relating to authentication with pod point"""
    def __init__(self, status: Optional[int], response: object) -> None:
        self.status = status
        message = f'Auth Error ({status}) - {response}'
        super().__init__(message)

class MfaRequired(AuthError):
    """The password was accepted and an SMS challenge must be completed."""

    def __init__(self) -> None:
        super().__init__(200, "Two-step verification is required")


class MfaError(AuthError):
    """The SMS challenge could not be started or completed."""


class MfaInvalidCode(MfaError):
    """The verification code is incorrect and can be retried."""


class SessionError(APIError):
    """An error relating to session creation with pod point"""
    def __init__(self, status: Optional[int], response: object) -> None:
        self.status = status
        message = f'Session Error ({status}) - {response}'
        super().__init__(message)

class SignInError(APIError):
    """Pod Point gave an unexpected reply while signing in, such as a 404.

    The credentials may be fine. The request being signed in for was not sent, though an
    earlier one of the same call may have been."""
    def __init__(self, status: Optional[int]) -> None:
        super().__init__(f'Unable to sign in (status {status})', status=status)

class ApiConnectionError(APIError):
    """An error relating to connecting to pod point"""
    def __init__(self, message: object, status: Optional[int] = None) -> None:
        super().__init__(f'Connection Error: {message}', status=status)

class ApiTimeoutError(ApiConnectionError):
    """Pod Point did not reply in time. A write may still have been made."""

class ApiServerError(ApiConnectionError):
    """A temporary server error, such as rate limiting (429) or a 5xx.

    Never an AuthError or SessionError, as the credentials may be fine. Retry later."""
    # Seconds to wait before retrying, if the response had a Retry-After header
    retry_after: Optional[float] = None

    def __init__(  # pylint: disable=super-init-not-called
        self,
        status: Optional[int],
        response: object,
        retry_after: Optional[float] = None
    ) -> None:
        APIError.__init__(self, f'Server Error ({status}) - {response}', status=status)
        self.retry_after = retry_after

class ChargeOverrideValidationError(APIError, ValueError):
    """The duration given for a charge override is not valid"""
    def __init__(self) -> None:
        super().__init__(f'A validate error occured when processing charge override. Please ensure that an hour, minute or second value is passed and that it is > 0.')
