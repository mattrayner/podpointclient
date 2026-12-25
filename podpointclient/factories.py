"""Factories used to create top level objects such as pods, sessions and charges"""
from typing import Callable, Dict, Any, List, Optional, TypeVar
from .pod import Pod, Firmware
from .user import User
from .schedule import Schedule, ScheduleStatus
from .charge import Charge
from .charge_override import ChargeOverride
from .connectivity_status import ConnectivityStatus
from .errors import APIError
from .helpers.functions import build_each

_Built = TypeVar("_Built")

def _require_object(value: Any, item_type: str, status: Optional[int] = None) -> None:
    """Raise if a response, or the object within it, is not a JSON object"""
    if not isinstance(value, dict):
        raise APIError(f"Unexpected {item_type} response from Pod Point", status=status)

def _list_from(
    response: Optional[Dict[str, Any]],
    key: str,
    status: Optional[int] = None,
) -> List[Any]:
    """The list held by a response, empty if the response or list is missing"""
    if response is None:
        return []

    _require_object(response, key, status=status)
    items = response.get(key, None)
    if items is None:
        return []
    if not isinstance(items, list):
        raise APIError(f"Unexpected {key} response from Pod Point", status=status)

    return items

def _build_one(
    build: Callable[..., _Built],
    data: Any,
    item_type: str,
    status: Optional[int] = None,
) -> _Built:
    """Build a single object, raising APIError if it cannot be read"""
    _require_object(data, item_type, status=status)
    try:
        return build(data=data)
    except APIError as error:
        if error.status is None and status is not None:
            error.status = status
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        # `from None`, as the original message can hold personal information
        raise APIError(
            f"Unable to read the {item_type} from Pod Point ({type(error).__name__})",
            status=status,
        ) from None

class PodFactory:
    """Factory for creating Pod objects"""
    def build_pods(
        self,
        pods_response: Optional[Dict[str, Any]],
        status: Optional[int] = None,
    ) -> List[Pod]:
        """Build a number of pod objects based off of a response from pod point"""
        # None may be skipped, as callers take the list to be every pod
        return [
            _build_one(Pod, data, 'pod', status=status)
            for data in _list_from(pods_response, 'pods', status=status) if data is not None
        ]

class ScheduleFactory:
    """Factory for creating Schedule objects"""
    def build_schedules(
        self,
        enabled: bool,
        start_time: str = "00:00:00",
        end_time: str = "00:00:01"
    ) -> List[Schedule]:
        """Build a number of schedule objects based off of a response from pod point"""
        schedules: List[Schedule] = []

        for iterator in range(7):
            day = iterator + 1

            schedule = Schedule(
                start_day=day,
                start_time=start_time,
                end_day=day,
                end_time=end_time,
                status=ScheduleStatus(is_active=enabled)
            )

            schedules.append(schedule)

        return schedules


class ChargeFactory:
    """Factory  for creating Charge objects"""
    def build_charges(
        self,
        charge_response: Optional[Dict[str, Any]],
        require_one: bool = True,
        status: Optional[int] = None,
    ) -> List[Charge]:
        """Build a list of charge objects based off of a response from pod point"""
        return build_each(
            lambda data: Charge(data=data),
            _list_from(charge_response, 'charges', status=status),
            'charge',
            require_one=require_one,
            status=status,
        )

class ChargeOverrideFactory:
    """Factory  for creating Charge objects"""
    def build_charge_override(
        self,
        charge_override_response: Optional[Dict[str, Any]],
        status: Optional[int] = None,
    ) -> Optional[ChargeOverride]:
        """Build a list of charge objects based off of a response from pod point"""
        if charge_override_response is None:
            return None

        return _build_one(
            ChargeOverride, charge_override_response, 'charge override', status=status
        )

class FirmwareFactory:
    """Factory  for creating Firmware objects"""
    def build_firmwares(
        self,
        firmware_response: Optional[Dict[str, Any]],
        status: Optional[int] = None,
    ) -> List[Firmware]:
        """Build a list of firmware objects based off of a response from pod point"""
        return build_each(
            lambda data: Firmware(data=data),
            _list_from(firmware_response, 'data', status=status),
            'firmware',
            status=status,
        )

class UserFactory:
    """Factory  for creating User objects"""
    def build_user(
        self,
        user_response: Optional[Dict[str, Any]],
        status: Optional[int] = None,
    ) -> Optional[User]:
        """Build a user object based off of a response from pod point"""
        if user_response is None:
            return None

        _require_object(user_response, 'user', status=status)
        user_data = user_response.get('users', None)
        if user_data is None:
            return None

        return _build_one(User, user_data, 'user', status=status)

class ConnectivityStatusFactory:
    """Factory  for creating ConnectivityStatus objects"""
    def build_connectivity_status(
        self,
        connectivity_status_response: Optional[Dict[str, Any]],
        status: Optional[int] = None,
    ) -> Optional[ConnectivityStatus]:
        """Build a ConnectivityStatus object based off of a response from pod point"""
        if connectivity_status_response is None:
            return None

        return _build_one(
            ConnectivityStatus,
            connectivity_status_response,
            'connectivity status',
            status=status,
        )
