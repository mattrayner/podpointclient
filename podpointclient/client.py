"""PodPoint Basic API Client."""
import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
import logging
from typing import Any, TypeVar

import aiohttp

from .endpoints import (
    API_BASE_URL,
    CHARGE_SCHEDULES,
    PODS,
    UNITS,
    USERS,
    CHARGES,
    FIRMWARE,
    AUTH,
    CHARGE_OVERRIDE,
    CHARGE_OVERRIDES,
    CHARGERS,
    CONNECTIVITY_STATUS,
    DELEGATED_CONTROLS,
    MANUAL_SCHEDULES,
    MOBILE_API_BASE_URL,
)
from .helpers.auth import Auth
from .helpers.functions import (
    async_read_json,
    async_read_json_value,
    auth_headers,
    path_segment,
)
from .helpers.api_wrapper import APIWrapper, TIMEOUT
from .helpers.redact import redact, redact_body, redact_text
from .factories import PodFactory, ScheduleFactory, ChargeFactory, FirmwareFactory, UserFactory, ChargeOverrideFactory, ConnectivityStatusFactory
from .pod import Pod, Firmware
from .charge import Charge
# No longer used here, but re-exported so existing imports from this module still work
from .charge_mode import ChargeMode as ChargeMode  # pylint: disable=unused-import
from .charge_override import ChargeOverride
from .connectivity_status import ConnectivityStatus
from .schedule import Schedule, ScheduleStatus
from .smart_charging import SmartCharging
from .user import User
from .errors import (
    APIError, ApiConnectionError, AuthError, ChargeOverrideValidationError, SessionError,
    SignInError
)

# Far more pages than an account has, so a wrong page_count cannot loop for ever
MAX_PAGES = 1000

_LOGGER: logging.Logger = logging.getLogger(__name__)

DEFAULT_POD_INCLUDES = ["statuses", "price", "model",
                    "unit_connectors", "charge_schedules", "charge_override"]
DEFAULT_USER_INCLUDES = ["account", "vehicle", "vehicle.make", "unit.pod.unit_connectors", "unit.pod.statuses", "unit.pod.model", "unit.pod.charge_schedules", "unit.pod.charge_override"]

def _is_rejection(exception: APIError, *statuses: int) -> bool:
    """Did Pod Point itself reject the request with one of these statuses?

    A temporary block can also have a status of 403, but raises ApiServerError. It
    says nothing about what the charger supports, so must not trigger a fallback."""
    # An AuthError or SessionError comes from signing in again, not from the request
    return exception.status in statuses and not isinstance(
        exception, (ApiConnectionError, AuthError, SessionError, SignInError)
    )

_Result = TypeVar("_Result")
_Item = TypeVar("_Item", Pod, Charge)
# The objects on a page, how many entries it held (None if it had no list), the
# total number of pages if the response said, and whether any entry was skipped
_Page = tuple[list[_Item], int | None, int | None, bool]

def _page(items: list[_Item], response: dict[str, Any] | None, key: str) -> _Page[_Item]:
    """Describe a page of results, for reading every page"""
    response = response or {}
    raw_items = response.get(key)
    meta = response.get("meta")
    pagination = meta.get("pagination") if isinstance(meta, dict) else None
    page_count = pagination.get("page_count") if isinstance(pagination, dict) else None

    return (
        items,
        len(raw_items) if isinstance(raw_items, list) else None,
        # pylint: disable-next=unidiomatic-typecheck
        page_count if type(page_count) is int and page_count > 0 else None,
        isinstance(raw_items, list) and sum(item is not None for item in raw_items) > len(items),
    )

class PodPointClient:
    """API Client for communicating with Pod Point."""

    def __init__(
        self,
        username: str,
        password: str,
        session: aiohttp.ClientSession | None = None,
        include_timestamp: bool = False,
        http_debug: bool | None = None,
        refresh_token: str | None = None,
        on_refresh_token: Callable[[str], None] | None = None,
        timeout: float | None = TIMEOUT,
    ) -> None:
        """Pod Point API Client."""
        self.email = username
        self.password = password
        # Only close a session we created, never one the caller passed in
        self._owns_session = session is None
        self._session: aiohttp.ClientSession | None = session
        self._http_debug = http_debug if http_debug is not None else False
        self.auth = Auth(
            email=self.email,
            password=self.password,
            session=self._session,
            http_debug=self._http_debug,
            refresh_token=refresh_token,
            on_refresh_token=on_refresh_token,
            timeout=timeout,
            ensure_session=self._async_ensure_session,
        )
        self.api_wrapper = APIWrapper(
            session=self._session, timeout=timeout, http_debug=self._http_debug
        )
        self.include_timestamp = include_timestamp

    async def _async_ensure_session(self) -> aiohttp.ClientSession:
        """Create the owned HTTP session lazily inside a running event loop."""
        if self._session is None:
            self._session = aiohttp.ClientSession()
            self.auth.set_session(self._session)
            self.api_wrapper.set_session(self._session)
        return self._session

    async def async_close(self) -> None:
        """Close the HTTP session, if this client created it"""
        if self._owns_session and self._session is not None:
            await self._session.close()
            self._session = None
            self.auth.set_session(None)
            self.api_wrapper.set_session(None)

    async def __aenter__(self) -> "PodPointClient":
        await self._async_ensure_session()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.async_close()

    async def async_sign_in(self) -> None:
        """Sign in, raising an error if that fails. The account may have no pods."""
        await self._async_ensure_session()
        await self._signing_in(self.auth.async_update_access_token())

    async def async_credentials_verified(self) -> bool:
        """Perform a minimum call to verify we have working credentials and can get one Pod.

        False means that the credentials work, but the account has no pods. Rejected
        credentials raise an AuthError or SessionError."""
        await self._async_ensure_session()
        await self._signing_in(self.auth.async_update_access_token())

        pods = await self.async_get_pods(perpage=1, page=1, includes=[])
        return len(pods) > 0

    async def async_get_all_pods(
        self,
        perpage: str | int = 5,
        includes: list[str] | None = None
    ) -> list[Pod]:
        """Get all pods from the API"""
        return await self._async_get_all(
            lambda page: self._async_get_pods_page(perpage=perpage, page=page, includes=includes),
            self._page_size(perpage)
        )

    async def async_get_pods(
        self,
        perpage: str | int = 5,
        page: str | int = 1,
        includes: list[str] | None = None
    ) -> list[Pod]:
        """Get pods from the API"""
        pods, _, _, _ = await self._async_get_pods_page(perpage=perpage, page=page, includes=includes)
        return pods

    async def _async_get_pods_page(
        self,
        perpage: str | int,
        page: str | int,
        includes: list[str] | None
    ) -> _Page[Pod]:
        """Get one page of pods, along with its pagination details"""
        await self._signing_in(self.auth.async_update_access_token())

        if includes is None:
            includes = DEFAULT_POD_INCLUDES

        params: dict[str, Any] = {"perpage": perpage, "page": page}
        if len(includes) > 0:
            params["include"] = ",".join(includes)

        response = await self._request(
            "get",
            url=self._url_from_path(path=f"{USERS}/{path_segment(self.auth.user_id)}{PODS}"),
            params=self._generate_complete_params(params=params)
        )

        json = await self._handle_json_response(response=response)

        pods = PodFactory().build_pods(pods_response=json, status=response.status)

        return _page(pods, json, "pods")

    async def async_get_pod(self, pod_id: int) -> Pod | None:
        """Get specific pod from the API"""
        pods = await self.async_get_all_pods()
        return next((pod for pod in pods if pod.id == pod_id), None)

    async def _async_put_schedules(self, pod: Pod, body: dict[str, Any]) -> bool:
        """Sign in and PUT a charge-schedules payload for the given pod."""
        await self._signing_in(self.auth.async_update_access_token())

        unit_id = pod.unit_id

        response = await self._request(
            "put",
            url=self._url_from_path(
                path=f"{UNITS}/{path_segment(unit_id)}{CHARGE_SCHEDULES}"),
            params=self._generate_complete_params(params=None),
            body=body,
        )

        #  Quick exit if the response code is 201
        if response.status == 201:
            if hasattr(response, "release"):
                response.release()
            return True

        closed = False
        try:
            text = redact_body(await response.text(errors="replace"))
        except (aiohttp.ClientError, asyncio.TimeoutError) as exception:
            closed = True
            if hasattr(response, "close"):
                response.close()
            text = f"(unreadable body: {redact_text(repr(exception))})"
        finally:
            if not closed and hasattr(response, "release"):
                response.release()
        _LOGGER.warning(
            "Expected to recieve 201 status code when creating schedules. Got (%s) - %s",
            response.status,
            text
        )
        return False

    async def async_set_schedule(self, enabled: bool, pod: Pod) -> bool:
        """Send data from the API."""
        _LOGGER.debug(
            "Updating pod schedule (enabled=%s)",
            enabled
        )
        return await self._async_put_schedules(
            pod=pod,
            body=self._schedule_data(enabled=enabled, pod=pod),
        )

    async def async_set_schedules(
        self, pod: Pod, schedules: Sequence[Schedule]
    ) -> bool:
        """Set explicit charge schedules for a pod."""
        body = self._schedules_body(schedules)
        _LOGGER.debug(
            "Updating pod schedules (%s entries)",
            len(body["data"]),
        )
        return await self._async_put_schedules(pod=pod, body=body)

    async def async_get_all_charges(
        self,
        perpage: str | int = 50
    ) -> list[Charge]:
        """Get all charges from the API"""
        return await self._async_get_all(
            lambda page: self._async_get_charges_page(perpage=perpage, page=page),
            self._page_size(perpage)
        )

    async def async_get_charges(
        self,
        perpage: str | int = 5,
        page: str | int = 1
    ) -> list[Charge]:
        """Get charges from the API."""
        charges, _, _, skipped = await self._async_get_charges_page(perpage=perpage, page=page)
        if skipped and not charges:
            raise APIError("Unable to read any charge from Pod Point")
        return charges

    async def _async_get_charges_page(
        self,
        perpage: str | int,
        page: str | int
    ) -> _Page[Charge]:
        """Get one page of charges, along with its pagination details"""
        await self._signing_in(self.auth.async_update_access_token())

        response = await self._request(
            "get",
            url=self._url_from_path(
                path=f"{USERS}/{path_segment(self.auth.user_id)}{CHARGES}"),
            params=self._generate_complete_params(
                params={"perpage": perpage, "page": page})
        )

        json = await self._handle_json_response(response=response)

        charges = ChargeFactory().build_charges(
            charge_response=json, require_one=False, status=response.status
        )

        return _page(charges, json, "charges")

    async def async_get_firmware(self, pod: Pod) -> list[Firmware]:
        """Get firmware information for a given unit."""
        await self._signing_in(self.auth.async_update_access_token())
        
        response = await self._request(
            "get",
            url=self._url_from_path(
                path=f"{UNITS}/{path_segment(pod.unit_id)}{FIRMWARE}"),
            params=self._generate_complete_params(params=None)
        )

        json = await self._handle_json_response(response=response)

        firmwares = FirmwareFactory().build_firmwares(
            firmware_response=json, status=response.status
        )

        return firmwares

    async def async_get_user(self, includes: list[str] | None = None) -> User | None:
        """Get user from the API"""
        await self._signing_in(self.auth.async_update_access_token())

        if includes is None:
            includes = DEFAULT_USER_INCLUDES

        params: dict[str, Any] = {}
        if len(includes) > 0:
            params["include"] = ",".join(includes)

        response = await self._request(
            "get",
            url=self._url_from_path(path=f"{AUTH}"),
            params=self._generate_complete_params(params=params)
        )

        json = await self._handle_json_response(response=response)

        user = UserFactory().build_user(user_response=json, status=response.status)

        return user

    async def async_get_charge_override(self, pod: Pod) -> ChargeOverride | None:
        if pod.is_pod_home and pod.ppid:
            return await self.async_get_charger_charge_overrides(pod)

        await self._signing_in(self.auth.async_update_access_token())
        
        try:
            response = await self._request(
                "get",
                url=self._url_from_path(
                    path=f"{UNITS}/{path_segment(pod.unit_id)}{CHARGE_OVERRIDE}"),
                params=self._generate_complete_params(params=None)
            )
        except APIError as exception:
            # As with the other charge override methods, it may be a Pod Home charger
            if _is_rejection(exception, 403) and pod.ppid:
                return await self.async_get_charger_charge_overrides(pod)
            raise

        # If there is no charge mode (smart mode), return None
        if response.status == 204:
            if hasattr(response, "release"):
                response.release()
            return None

        json = await self._handle_json_response(response=response)

        return ChargeOverrideFactory().build_charge_override(
            charge_override_response=json, status=response.status
        )

    async def async_delete_charge_override(self, pod:Pod) -> bool:
        await self._signing_in(self.auth.async_update_access_token())

        try:
            if pod.is_pod_home and pod.ppid:
                return await self._async_delete_charger_charge_overrides(pod)

            try:
                response = await self._request(
                    "delete",
                    url=self._url_from_path(
                        path=f"{UNITS}/{path_segment(pod.unit_id)}{CHARGE_OVERRIDE}"),
                    params=self._generate_complete_params(params=None)
                )
                response.release()
                # Pod Home chargers reply to the same request with a 200
                return response.status in (200, 204)
            except APIError as exception:
                if _is_rejection(exception, 403) and pod.ppid:
                    return await self._async_delete_charger_charge_overrides(pod)
                raise
        except APIError as exception:
            # Nothing is active, so there is nothing to delete
            if _is_rejection(exception, 404):
                return True
            raise

    async def async_get_connectivity_status(self, pod: Pod) -> ConnectivityStatus | None:
        if not pod.ppid:
            return None

        await self._signing_in(self.auth.async_update_access_token())

        response = await self._request(
            "get",
            url=self._url_from_path(
                path=f"{CHARGERS}/{path_segment(pod.ppid)}{CONNECTIVITY_STATUS}",
                base=MOBILE_API_BASE_URL
            ),
            params=self._generate_complete_params(params=None)
        )

        json = await self._handle_json_response(response=response)

        return ConnectivityStatusFactory().build_connectivity_status(
            connectivity_status_response=json, status=response.status
        )

    async def async_set_charge_override(self, pod: Pod, hours: int = 0, minutes: int = 0, seconds: int = 0) -> ChargeOverride | None:
        valid_hours = (hours is not None and type(hours) is int and hours >= 0)
        valid_minutes = (minutes is not None and type(minutes) is int  and minutes >= 0)
        valid_seconds = (seconds is not None and type(seconds) is int  and seconds >= 0)
        valid = (
            valid_hours
            and valid_minutes
            and valid_seconds
            and (
                hours > 0
                or minutes > 0
                or seconds > 0
            )
        )

        if valid is False:
            raise ChargeOverrideValidationError()

        await self._signing_in(self.auth.async_update_access_token())
        
        now = datetime.now().astimezone()
        ends_at = now + timedelta(hours=hours, minutes=minutes, seconds=seconds)
        datetime_format_string = "%Y-%m-%dT%H:%M:%S%z"

        body = {
            "requested_at": now.strftime(datetime_format_string),
            "ends_at": ends_at.strftime(datetime_format_string)
        }

        if pod.is_pod_home and pod.ppid:
            return await self._async_create_charger_charge_override(
                pod=pod,
                requested_at=now,
                end_at=ends_at,
            )

        try:
            response = await self._request(
                "put",
                url=self._url_from_path(
                    path=f"{UNITS}/{path_segment(pod.unit_id)}{CHARGE_OVERRIDE}"),
                params=self._generate_complete_params(params=None),
                body=body
            )
            json = await self._handle_json_response(response=response)
            return ChargeOverrideFactory().build_charge_override(
                charge_override_response=json, status=response.status
            )
        except APIError as exception:
            if _is_rejection(exception, 403) and pod.ppid:
                return await self._async_create_charger_charge_override(
                    pod=pod,
                    requested_at=now,
                    end_at=ends_at,
                )
            raise

    async def async_set_charge_mode_manual(self, pod: Pod) -> bool:
        """Set user's pod into 'manual' charge mode"""
        await self._signing_in(self.auth.async_update_access_token())

        if pod.smart_charging_status is not None and pod.ppid:
            return await self.async_set_smart_charging(pod, enabled=False)

        now = datetime.now().astimezone()
        body = {
            "requested_at": now.strftime("%Y-%m-%dT%H:%M:%S%z") #2023-04-25T09:35:34+01:00
        }

        try:
            response = await self._async_set_charge_mode(pod, body)
        except APIError as exception:
            if _is_rejection(exception, 403) and pod.ppid:
                try:
                    override = await self._async_create_charger_charge_override(
                        pod=pod,
                        requested_at=now,
                    )
                    return override is not None
                except APIError as override_error:
                    if _is_rejection(override_error, 400, 403, 409, 422):
                        return await self.async_set_smart_charging(pod, enabled=False)
                    raise
            raise

        expected_response = (
            response is not None
            and response.ppid == pod.ppid 
            and response.requested_at is not None
            and response.received_at is not None
            and response.ends_at is None)

        return expected_response

    async def async_set_charge_mode_smart(self, pod: Pod) -> bool:
        """Set the user's pod into 'smart' charge mode"""
        await self._signing_in(self.auth.async_update_access_token())

        if pod.smart_charging_status is not None and pod.ppid:
            return await self.async_set_smart_charging(pod, enabled=True)

        try:
            response = await self._request(
                "delete",
                url=self._url_from_path(
                    path=f"{UNITS}/{path_segment(pod.unit_id)}{CHARGE_OVERRIDE}"
                ),
                params=self._generate_complete_params(params=None)
            )
            response.release()
            return response.status == 204
        except APIError as exception:
            # There was no override to delete, so it is in smart mode already
            if _is_rejection(exception, 404):
                return True
            if _is_rejection(exception, 403) and pod.ppid:
                deleted = False
                try:
                    deleted = await self._async_delete_charger_charge_overrides(pod)
                except APIError as override_error:
                    if not _is_rejection(override_error, 403, 404):
                        raise
                try:
                    return await self.async_set_smart_charging(pod, enabled=True)
                except APIError as smart_error:
                    # Without delegated control, removing the override is enough
                    if deleted and _is_rejection(smart_error, 403, 404):
                        return True
                    raise
            raise

    @staticmethod
    def _utc_iso(value: datetime) -> str:
        """Format an aware datetime as UTC ISO 8601 with trailing Z."""
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _parse_charger_charge_override(
        payload: Any,
        pod: Pod,
    ) -> ChargeOverride | None:
        """Extract the active ChargeOverride from a Pod Home charger-overrides payload."""
        if isinstance(payload, dict) and isinstance(payload.get("data"), (dict, list)):
            payload = payload["data"]
        entries = payload if isinstance(payload, list) else [payload]

        overrides: list[ChargeOverride] = []
        for item in entries:
            if not isinstance(item, dict) or item.get("deletedAt") or item.get("deleted_at"):
                continue

            raw_station = item.get("chargingStation")
            station: dict[str, Any] = raw_station if isinstance(raw_station, dict) else {}
            override = ChargeOverride(data={
                "ppid": station.get("ppid") or item.get("ppid") or pod.ppid,
                "requested_at": item.get("requestedAt") or item.get("requested_at"),
                "received_at": item.get("receivedAt") or item.get("received_at"),
                "ends_at": item.get("endAt") or item.get("endsAt") or item.get("ends_at"),
            })
            # Something else entirely, such as an empty object
            if override.requested_at is None and override.ends_at is None:
                continue
            overrides.append(override)

        # The order of the list is not documented, so prefer an active timed
        # boost, then an open-ended override, then the most recent
        return max(
            overrides,
            key=lambda item: (
                item.active,
                item.ends_at is None,
                item.requested_at.timestamp() if item.requested_at else 0.0,
            ),
            default=None,
        )

    async def async_get_charger_charge_overrides(
        self,
        pod: Pod,
    ) -> ChargeOverride | None:
        """Return the active charger-centric override for a Pod Home charger, or None."""
        if not pod.ppid:
            return None

        await self._signing_in(self.auth.async_update_access_token())
        try:
            response = await self._request(
                "get",
                url=self._url_from_path(
                    path=f"{CHARGERS}/{path_segment(pod.ppid)}{CHARGE_OVERRIDES}",
                    base=MOBILE_API_BASE_URL,
                ),
            )
        except APIError as exception:
            if _is_rejection(exception, 403, 404):
                return None
            raise

        if response.status == 204:
            if hasattr(response, "release"):
                response.release()
            return None

        payload = await self._handle_json_value(response=response)
        return self._parse_charger_charge_override(payload, pod)

    async def async_get_manual_schedules(self, pod: Pod) -> list[Schedule]:
        """Return Pod Home manual schedules for a charger, or [] if unsupported."""
        if not pod.ppid:
            return []

        await self._signing_in(self.auth.async_update_access_token())
        try:
            response = await self._request(
                "get",
                url=self._url_from_path(
                    path=f"{CHARGERS}/{path_segment(pod.ppid)}{MANUAL_SCHEDULES}",
                    base=MOBILE_API_BASE_URL,
                ),
            )
        except APIError as exception:
            if _is_rejection(exception, 403, 404):
                return []
            raise

        if response.status == 204:
            if hasattr(response, "release"):
                response.release()
            return []

        payload = await self._handle_json_value(response=response)
        raw_items: Any = payload.get("data", []) if isinstance(payload, dict) else payload
        if not isinstance(raw_items, list):
            return []

        schedules: list[Schedule] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            raw_status = entry.get("status")
            status_dict: dict[str, Any] = raw_status if isinstance(raw_status, dict) else {}
            is_active = status_dict.get("isActive")
            if is_active is None:
                is_active = status_dict.get("is_active")
            start_day = entry.get("startDay")
            if start_day is None:
                start_day = entry.get("start_day")
            start_time = entry.get("startTime")
            if start_time is None:
                start_time = entry.get("start_time")
            end_day = entry.get("endDay")
            if end_day is None:
                end_day = entry.get("end_day")
            end_time = entry.get("endTime")
            if end_time is None:
                end_time = entry.get("end_time")
            schedules.append(
                Schedule(
                    uid=entry.get("uid"),
                    start_day=start_day,
                    start_time=start_time,
                    end_day=end_day,
                    end_time=end_time,
                    status=ScheduleStatus(is_active=is_active is True),
                )
            )
        return schedules

    async def async_set_basic_charge_mode_always_on(self, pod: Pod) -> bool:
        """Set Pod Home Basic mode to Always On via an open-ended charger override."""
        if not pod.ppid:
            return False

        await self._signing_in(self.auth.async_update_access_token())
        override = await self._async_create_charger_charge_override(
            pod=pod,
            requested_at=datetime.now().astimezone(),
        )
        return override is not None

    async def async_set_basic_charge_mode_scheduled(self, pod: Pod) -> bool:
        """Return Pod Home Basic mode to its configured manual schedule."""
        if not pod.ppid:
            return False

        await self._signing_in(self.auth.async_update_access_token())
        try:
            return await self._async_delete_charger_charge_overrides(pod)
        except APIError as exception:
            if _is_rejection(exception, 404):
                return True
            raise

    async def _async_create_charger_charge_override(
        self,
        pod: Pod,
        requested_at: datetime,
        end_at: datetime | None = None,
    ) -> ChargeOverride | None:
        """Create a timed or open-ended override via the Pod Home charger API."""
        body: dict[str, Any] = {"requestedAt": self._utc_iso(requested_at)}
        if end_at is not None:
            body["endAt"] = self._utc_iso(end_at)

        response = await self._request(
            "post",
            url=self._url_from_path(
                path=f"{CHARGERS}/{path_segment(pod.ppid)}{CHARGE_OVERRIDES}",
                base=MOBILE_API_BASE_URL,
            ),
            body=body,
        )
        if response.status == 204:
            # Accepted without a body, so describe what was asked for
            response.release()
            return ChargeOverride(data={
                "ppid": pod.ppid,
                "requested_at": body["requestedAt"],
                "ends_at": body.get("endAt"),
            })

        payload = await self._handle_json_value(response=response)
        return self._parse_charger_charge_override(payload, pod)

    async def _async_delete_charger_charge_overrides(self, pod: Pod) -> bool:
        """Delete active overrides via the Pod Home charger API."""
        response = await self._request(
            "delete",
            url=self._url_from_path(
                path=f"{CHARGERS}/{path_segment(pod.ppid)}{CHARGE_OVERRIDES}",
                base=MOBILE_API_BASE_URL,
            ),
        )
        # The body is not needed, so give the connection back
        response.release()
        return response.status in (200, 204)

    async def async_get_smart_charging_status(self, pod: Pod) -> str | None:
        """Return Pod Home delegated smart-charging status ('ACTIVE' / 'INACTIVE'), or None if unsupported."""
        smart_charging = await self.async_get_smart_charging(pod)
        return smart_charging.status if smart_charging is not None else None

    async def async_get_smart_charging(self, pod: Pod) -> SmartCharging | None:
        """Return the smart charging status of a Pod Home charger and the vehicles linked to
        it, or None if unsupported. This is one request, as is just getting the status."""
        if not pod.ppid:
            return None

        await self._signing_in(self.auth.async_update_access_token())
        try:
            response = await self._request(
                "get",
                url=self._url_from_path(
                    path=f"{DELEGATED_CONTROLS}/{path_segment(pod.ppid)}",
                    base=MOBILE_API_BASE_URL,
                ),
            )
        except APIError as exception:
            if _is_rejection(exception, 403, 404):
                return None
            raise

        if response.status == 204:
            response.release()
            return None
        data = await self._handle_json_response(response=response)
        return SmartCharging(data) if data is not None else None

    async def async_set_smart_charging(self, pod: Pod, enabled: bool) -> bool:
        """Enable or disable Pod Home delegated smart charging."""
        if not pod.ppid:
            return False

        desired = "ACTIVE" if enabled else "INACTIVE"
        await self._signing_in(self.auth.async_update_access_token())
        try:
            response = await self._request(
                "patch",
                url=self._url_from_path(
                    path=f"{DELEGATED_CONTROLS}/{path_segment(pod.ppid)}",
                    base=MOBILE_API_BASE_URL,
                ),
                body={"status": desired},
            )
        except APIError as exception:
            # Pod Point returns 400 if smart charging is already in the requested state
            if _is_rejection(exception, 400):
                try:
                    if await self.async_get_smart_charging_status(pod) == desired:
                        return True
                except (ApiConnectionError, AuthError, SessionError, SignInError):
                    raise
                except APIError:
                    pass
            raise
        # The body is not needed, so give the connection back
        response.release()
        return response.status in (200, 204)

 
    async def _async_set_charge_mode(
        self,
        pod: Pod,
        body: dict[str, Any]
    ) -> ChargeOverride | None:
        """Given a body object, set the charge mode for a user's pod"""
        response = await self._request(
            "put",
            url=self._url_from_path(
                path=f"{UNITS}/{path_segment(pod.unit_id)}{CHARGE_OVERRIDE}"),
            params=self._generate_complete_params(params=None),
            body=body
        )

        json = await self._handle_json_response(response=response)

        return ChargeOverrideFactory().build_charge_override(
            charge_override_response=json, status=response.status
        )


    @staticmethod
    def _coerce_day(value: Any) -> int | None:
        """Coerce a schedule day number to an int in 1..7, or None if invalid."""
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if not isinstance(value, (int, str)):
            return None
        try:
            day = int(value)
        except ValueError:
            return None
        return day if 1 <= day <= 7 else None

    def _schedules_body(self, schedules: Sequence[Schedule]) -> dict[str, Any]:
        """Validate and serialize explicit schedules for the charge-schedules endpoint."""
        if not schedules:
            raise ValueError("At least one schedule is required")

        normalized: list[Schedule] = []
        for schedule in schedules:
            start_day = self._coerce_day(schedule.start_day)
            if start_day is None:
                raise ValueError(f"Invalid schedule start_day: {schedule.start_day!r}")
            if schedule.end_day is None:
                end_day = start_day
            else:
                coerced_end = self._coerce_day(schedule.end_day)
                if coerced_end is None:
                    raise ValueError(f"Invalid schedule end_day: {schedule.end_day!r}")
                end_day = coerced_end
            if not (
                isinstance(schedule.start_time, str)
                and schedule.start_time.strip()
                and isinstance(schedule.end_time, str)
                and schedule.end_time.strip()
            ):
                raise ValueError("Schedule start_time and end_time are required")
            normalized.append(
                Schedule(
                    start_day=start_day,
                    start_time=schedule.start_time,
                    end_day=end_day,
                    end_time=schedule.end_time,
                    status=ScheduleStatus(is_active=bool(schedule.is_active)),
                )
            )
        return {"data": [item.dict for item in normalized]}

    def _schedule_data(self, enabled: bool, pod: Pod | None = None) -> dict[str, Any]:
        """Generate a new schedule body with all the enable attributes set to the `enabled` value"""
        schedules: list[Schedule]
        current_week = self._weekly_schedules(pod)
        if current_week:
            schedules = []
            for day, current in enumerate(current_week, start=1):
                start_day = self._coerce_day(current.start_day) or day
                end_day = self._coerce_day(current.end_day) or start_day
                schedules.append(
                    Schedule(
                        start_day=start_day,
                        start_time=current.start_time,
                        end_day=end_day,
                        end_time=current.end_time,
                        status=ScheduleStatus(is_active=enabled),
                    )
                )
        else:
            times: dict[str, str] = {}
            day_offset = 0
            if pod and pod.charge_schedules:
                current = pod.charge_schedules[0]
                if current.start_time and current.end_time:
                    times = {"start_time": current.start_time, "end_time": current.end_time}
                    coerced_start = self._coerce_day(current.start_day)
                    coerced_end = self._coerce_day(current.end_day)
                    if coerced_start is not None and coerced_end is not None:
                        # Keep overnight windows ending on the following day
                        day_offset = (coerced_end - coerced_start) % 7
            schedules = ScheduleFactory(
            ).build_schedules(enabled=enabled, **times)
            for day, schedule in enumerate(schedules, start=1):
                # The factory numbers the schedules from 1, as start_day
                schedule.end_day = (day - 1 + day_offset) % 7 + 1

        d_list = [schedule.dict for schedule in schedules]

        return {"data": d_list}

    @classmethod
    def _weekly_schedules(cls, pod: Pod | None) -> list[Schedule]:
        """The pod's schedules in day order, if there is a complete one for each day"""
        schedules = pod.charge_schedules if pod else []
        by_day: dict[int, Schedule] = {}
        for schedule in schedules:
            if not (schedule.start_time and schedule.end_time):
                continue
            start_day = cls._coerce_day(schedule.start_day)
            if start_day is not None:
                by_day[start_day] = schedule
        if len(schedules) != 7 or set(by_day) != set(range(1, 8)):
            return []

        return [by_day[day] for day in range(1, 8)]

    async def _async_get_all(
        self,
        fetch: Callable[[int], Awaitable[_Page[_Item]]],
        page_size: int | None
    ) -> list[_Item]:
        """Read every page, dropping repeated ids. Any error is raised, so that a
        partial list is never returned."""
        items: list[_Item] = []
        seen: set[int] = set()
        pages_seen: set[frozenset[int]] = set()
        page = 1
        any_skipped = False

        while True:
            new_items, raw_count, page_count, skipped = await fetch(page)
            any_skipped = any_skipped or skipped
            if raw_count is None:
                if page > 1:
                    raise APIError("Pod Point returned a page of results without a list")
                break

            ids = {item.id for item in new_items if item.id is not None}
            adds_ids = not ids <= seen
            # Without page_count, the same results again means that `page` was ignored.
            # Results can also repeat as new ones are added while reading, so a page
            # which could not all be read is only the same if its ids are
            repeated = bool(new_items) and not adds_ids and (
                len(new_items) == raw_count or frozenset(ids) in pages_seen
            )
            if page_count is None and page > 1 and ids and repeated:
                break
            pages_seen.add(frozenset(ids))

            for item in new_items:
                if item.id is not None:
                    if item.id in seen:
                        continue
                    seen.add(item.id)
                items.append(item)

            if raw_count == 0:
                break
            if page_count is not None:
                if page >= page_count:
                    break
            elif page_size is None or raw_count < page_size or repeated:
                break
            elif not new_items:
                # Nothing shows whether there are more pages, or if `page` was ignored
                raise APIError("Unable to read any result on a page from Pod Point")
            if page >= MAX_PAGES:
                raise APIError("Pod Point returned too many pages of results")
            page += 1

        if any_skipped and not items:
            raise APIError("Unable to read any result from Pod Point")

        return items

    def _page_size(self, perpage: str | int) -> int | None:
        """The number of results a full page holds, None if there is only one page"""
        if perpage == "all":
            return None
        if isinstance(perpage, bool):
            raise ValueError("perpage must be a positive integer or 'all'")
        size = int(perpage)
        if size <= 0:
            raise ValueError("perpage must be a positive integer or 'all'")
        return size

    async def _request(self, method: str, **kwargs: Any) -> aiohttp.ClientResponse:
        """Make an authenticated request, replacing a rejected access token once"""
        await self._async_ensure_session()
        await self._signing_in(self.auth.async_update_access_token())
        token = self.auth.access_token

        try:
            return await self.api_wrapper.request(
                method, headers=auth_headers(access_token=token), **kwargs
            )
        except APIError as exception:
            # Writes are safe to repeat, as a 401 was not acted on
            if exception.status != 401 or isinstance(exception, ApiConnectionError):
                raise
            if not await self._signing_in(self.auth.async_replace_rejected_token(token)):
                raise

        return await self.api_wrapper.request(
            method, headers=auth_headers(access_token=self.auth.access_token), **kwargs
        )

    @staticmethod
    async def _signing_in(attempt: Awaitable[_Result]) -> _Result:
        """Await a sign in, so that its status is not taken for the endpoint's own.

        Nothing was sent to the endpoint, so this is never its rejection"""
        try:
            return await attempt
        except (ApiConnectionError, AuthError, SessionError, SignInError):
            raise
        except APIError as exception:
            raise SignInError(exception.status) from None

    def _url_from_path(self, path: str, base: str = API_BASE_URL) -> str:
        """Given a path, return a complete API URL"""
        return f"{base}{path}"

    def _generate_complete_params(
        self,
        params: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Given a params object, add optional params if required"""
        if not self.include_timestamp:
            return params

        if params is None:
            params = {}

        params["timestamp"] = datetime.now().astimezone().timestamp()
        return params

    async def _handle_json_response(
        self,
        response: aiohttp.ClientResponse
    ) -> dict[str, Any] | None:
        """Given a Coroutine (assuming a response from ApiWrapper), await calling
        json() and if needed, debug log the response"""
        json = await async_read_json(response)

        if self._http_debug:
            _LOGGER.debug(redact(json))

        return json

    async def _handle_json_value(self, response: aiohttp.ClientResponse) -> Any:
        """As _handle_json_response, for endpoints which can return a list"""
        value = await async_read_json_value(response)

        if self._http_debug:
            _LOGGER.debug(redact(value))

        return value
