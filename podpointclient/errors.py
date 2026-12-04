"""Custom errors"""

class APIError(Exception):
    """The most generic APIError"""
    # HTTP status of the response that caused the error, if any
    status = None

    def __init__(self, *args, status=None):
        super().__init__(*args)
        if status is not None:
            self.status = status

class AuthError(APIError):
    """An error relating to authentication with pod point"""
    def __init__(self, status, response):
        self.status = status
        message = f'Auth Error ({status}) - {response}'
        super().__init__(message)

class MfaRequired(AuthError):
    """The password was accepted and an SMS challenge must be completed."""

    def __init__(self):
        super().__init__(200, "Two-step verification is required")


class MfaError(AuthError):
    """The SMS challenge could not be started or completed."""


class MfaInvalidCode(MfaError):
    """The verification code is incorrect and can be retried."""


class SessionError(APIError):
    """An error relating to session creation with pod point"""
    def __init__(self, status, response):
        self.status = status
        message = f'Session Error ({status}) - {response}'
        super().__init__(message)

class ApiConnectionError(APIError):
    """An error relating to connecting to pod point"""
    def __init__(self, message, status=None):
        super().__init__(f'Connection Error: {message}', status=status)

class ApiServerError(ApiConnectionError):
    """A temporary server error, such as rate limiting (429) or a 5xx.

    Never an AuthError or SessionError, as the credentials may be fine. Retry later."""
    def __init__(self, status, response):  # pylint: disable=super-init-not-called
        APIError.__init__(self, f'Server Error ({status}) - {response}', status=status)

class ChargeOverrideValidationError(Exception):
    """An error relating to connecting to pod point"""
    def __init__(self):
        super().__init__(f'A validate error occured when processing charge override. Please ensure that an hour, minute or second value is passed and that it is > 0.')
