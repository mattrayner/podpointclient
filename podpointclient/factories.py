"""Factories used to create top level objects such as pods, sessions and charges"""
from typing import Dict, Any, List, Optional
from .pod import Pod, Firmware
from .user import User
from .schedule import Schedule, ScheduleStatus
from .charge import Charge
from .charge_override import ChargeOverride
from .connectivity_status import ConnectivityStatus

class PodFactory:
    """Factory for creating Pod objects"""
    def build_pods(self, pods_response: Optional[Dict[str, Any]]) -> List[Pod]:
        """Build a number of pod objects based off of a response from pod point"""
        pods: List[Pod] = []

        pods_data = pods_response.get('pods', None)  if pods_response is not None else None
        if pods_data is None:
            return pods

        for pod_data in (item for item in pods_data if item is not None):
            pods.append(Pod(data=pod_data))

        return pods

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
    def build_charges(self, charge_response: Optional[Dict[str, Any]]) -> List[Charge]:
        """Build a list of charge objects based off of a response from pod point"""
        charges: List[Charge] = []

        charge_data = charge_response.get('charges', None) if charge_response is not None else None
        if charge_data is None:
            return charges

        for charge in (item for item in charge_data if item is not None):
            charges.append(Charge(data=charge))

        return charges

class ChargeOverrideFactory:
    """Factory  for creating Charge objects"""
    def build_charge_override(
        self,
        charge_override_response: Optional[Dict[str, Any]]
    ) -> Optional[ChargeOverride]:
        """Build a list of charge objects based off of a response from pod point"""
        if charge_override_response is None:
            return None

        return ChargeOverride(data=charge_override_response)

class FirmwareFactory:
    """Factory  for creating Firmware objects"""
    def build_firmwares(self, firmware_response: Optional[Dict[str, Any]]) -> List[Firmware]:
        """Build a list of firmware objects based off of a response from pod point"""
        firmwares: List[Firmware] = []

        firmware_data = firmware_response.get('data', None) if firmware_response is not None else None
        if firmware_data is None:
            return firmwares

        for firmware in (item for item in firmware_data if item is not None):
            firmwares.append(Firmware(data=firmware))

        return firmwares

class UserFactory:
    """Factory  for creating User objects"""
    def build_user(self, user_response: Optional[Dict[str, Any]]) -> Optional[User]:
        """Build a user object based off of a response from pod point"""
        user_data = user_response.get('users', None) if user_response is not None else None
        if user_data is None:
            return None

        return User(data=user_data)

class ConnectivityStatusFactory:
    """Factory  for creating ConnectivityStatus objects"""
    def build_connectivity_status(
        self,
        connectivity_status_response: Optional[Dict[str, Any]]
    ) -> Optional[ConnectivityStatus]:
        """Build a ConnectivityStatus object based off of a response from pod point"""
        if connectivity_status_response is None:
            return None

        return ConnectivityStatus(data=connectivity_status_response)
