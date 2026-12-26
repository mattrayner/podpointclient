"""Representation of a Pod from pod point"""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Any, List, Optional, Union
import json
import logging

from .helpers.enums import StringEnum
from .helpers.functions import lazy_convert_to_datetime, lazy_iso_format_datetime
from .schedule import Schedule, ScheduleStatus
from .charge import Charge
from .charge_mode import ChargeMode
from .charge_override import ChargeOverride
from .connectivity_status import ConnectivityStatus
from .smart_charging import LinkedVehicle


_LOGGER: logging.Logger = logging.getLogger(__name__)


class StatusName(StringEnum):
    """An ENUM representing the statuses for a given connector/door on a pod point pod"""
    AVAILABLE      = "Available"
    UNAVAILABLE    = "Unavailable"
    CHARGING       = "Charging"
    OUT_OF_SERVICE = "Out of Service"
    SUSPENDED_EV   = "Charged*"


class StatusKeyName(StringEnum):
    """"An ENUM representing the status key names for a pod connector/door"""
    AVAILABLE      = "available"
    UNAVAILABLE    = "unavailable"
    CHARGING       = "charging"
    OUT_OF_SERVICE = "out-of-service"
    SUSPENDED_EV   = "suspended-ev"
    IDLE           = "idle"
    PENDING        = "pending"
    SUSPENDED_EVSE = "suspended-evse"


@dataclass
class Socket:
    """Representation of a Socket within a Connector within a Pod from pod point"""
    type: Optional[str]
    description: Optional[str]
    ocpp_name: Optional[str]
    ocpp_code: Optional[int]

    @property
    def dict(self) -> Dict[str, Any]:
        """Dictionary conversion for a Socket"""
        return {
            "type": self.type,
            "description": self.description,
            "ocpp_name": self.ocpp_name,
            "ocpp_code": self.ocpp_code
        }

    def to_json(self) -> str:
        """JSON representation of a socket"""
        return json.dumps(self.dict, ensure_ascii=False)


@dataclass
class FirmwareVersion:
    """Representation of the Firmware Version object reported by PodPoint"""
    manifest_id: Optional[str]

    @property
    def dict(self) -> Dict[str, Any]:
        """Dictionary conversion for FirmwareVersion"""
        return { "manifest_id": self.manifest_id }

    def to_json(self) -> str:
        """JSON representation of a FirmwareVersion object"""
        return json.dumps(self.dict, ensure_ascii=False)


@dataclass
class FirmwareStatus:
    """Representation of the FirmwareStatus object reported by PodPoint"""
    is_update_available: Optional[bool]

    @property
    def dict(self) -> Dict[str, Any]:
        """Dictionary conversion of FirmwareStatus"""
        return { "is_update_available": self.is_update_available }

    def to_json(self) -> str:
        """JSON representation of a FirmwareStatus object"""
        return json.dumps(self.dict, ensure_ascii=False)


class Firmware:
    """Representation of the pod's Firmware report"""
    def __init__(self, data: Dict[str, Any]) -> None:
        # Pod Point send camelCase names, older responses used snake_case
        self.serial_number: Optional[str] = data.get('serialNumber') or data.get('serial_number')
        self.version_info: Optional[FirmwareVersion] = None
        self.update_status: Optional[FirmwareStatus] = None

        firmware_version_data = data.get('versionInfo') or data.get('version_info')
        if firmware_version_data:
            self.version_info = FirmwareVersion(
                manifest_id=firmware_version_data.get('manifestId')
                or firmware_version_data.get('manifest_id')
            )

        update_status_data = data.get('updateStatus') or data.get('update_status')
        if update_status_data:
            # False is a real value, so this cannot fall back with `or`
            is_update_available = update_status_data.get('isUpdateAvailable')
            if is_update_available is None:
                is_update_available = update_status_data.get('is_update_available')
            self.update_status = FirmwareStatus(is_update_available=is_update_available)

    @property
    def firmware_version(self) -> Optional[str]:
        if self.version_info is None:
            return None

        return self.version_info.manifest_id

    @property
    def update_available(self) -> Optional[bool]:
        if self.update_status is None:
            return None

        return self.update_status.is_update_available

    @property
    def dict(self) -> Dict[str, Any]:
        dictionary: Dict[str, Any] = {
            "serial_number": self.serial_number,
            "version_info": None,
            "update_status": None
        }

        if self.version_info:
            dictionary["version_info"] = self.version_info.dict
            
        if self.update_status:
            dictionary["update_status"] = self.update_status.dict

        return dictionary

    def to_json(self) -> str:
        """JSON representation of a Firmware object"""
        return json.dumps(self.dict, ensure_ascii=False)


class Pod:
    """Representation of a Pod from pod point"""
    def __init__(self, data: Dict[str, Any]) -> None:
        raw_id = data.get('id', None)
        if raw_id is not None and (isinstance(raw_id, bool) or not isinstance(raw_id, int)):
            raise TypeError("Pod id must be an int")
        self.id: Optional[int]                   = raw_id
        self.name: Optional[str]                 = data.get('name', None)
        self.ppid: Optional[str]                 = data.get('ppid', None)
        self.payg: Optional[bool]                = data.get('payg', None)
        self.home: Optional[bool]                = data.get('home', None)
        self.public: Optional[bool]              = data.get('public', None)
        self.ev_zone: Optional[bool]             = data.get('evZone', None)
        self.address_id: Optional[int]           = data.get('address_id', None)
        self.description: Optional[str]          = data.get('description', "")
        self.commissioned_at: Optional[datetime] = lazy_convert_to_datetime(data.get('commissioned_at', None))
        self.created_at: Optional[datetime]      = lazy_convert_to_datetime(data.get('created_at', None))
        self.last_contact_at: Optional[datetime] = lazy_convert_to_datetime(data.get('last_contact_at', None))
        self.contactless_enabled: Optional[bool] = data.get('contactless_enabled', None)
        self.unit_id: Optional[int]              = data.get('unit_id', None)
        self.timezone: Optional[str]             = data.get('timezone', None)
        self.price: Optional[int]                = data.get('price', None)
        self.charges: List[Charge]     = []
        self.total_kwh: float          = 0.0
        self.total_charge_seconds: int = 0
        self.current_kwh: float        = 0.0
        self.total_cost: int           = 0
        # Not from the pod's own data: for callers to fill in from its charges
        self.last_charge_cost: Optional[int]     = None
        self.offering_energy: Optional[bool]     = False
        self.last_message_at: Optional[datetime] = None
        self.charging_state: Optional[str]       = None
        self.connectivity_status: Optional[ConnectivityStatus] = None
        self.smart_charging_status: Optional[str] = None
        self.vehicle: Optional[LinkedVehicle] = None
        self.manual_schedules: List[Schedule] = []

        self.firmware: Union[Firmware, None] = None

        model_data = data.get('model') or {}
        self.model = self.Model(
            id                   = model_data.get('id', None),
            name                 = model_data.get('name', None),
            vendor               = model_data.get('vendor', None),
            supports_payg        = model_data.get('supports_payg', False),
            supports_ocpp        = model_data.get('supports_ocpp', False),
            supports_contactless = model_data.get('supports_contactless', False),
            image_url            = model_data.get('image_url', None)
        )

        location_data = data.get('location') or {}
        self.location = self.Location(
            lat = location_data.get('lat', 0.0),
            lng = location_data.get('lng', 0.0)
        )

        self.statuses: List[Pod.Status] = []
        statuses_data = data.get('statuses') or []
        for status in (item for item in statuses_data if item is not None):
            self.statuses.append(
                self.Status(
                    id       = status.get('id', None),
                    name     = status.get('name', None),
                    key_name = status.get('key_name', None),
                    label    = status.get('label', None),
                    door     = status.get('door', None),
                    door_id  = status.get('door_id', None),
                )
            )

        self.unit_connectors: List[Pod.Connector] = []
        unit_connectors_data = data.get('unit_connectors') or []
        for unit_connector in (item for item in unit_connectors_data if item is not None):
            connector_data = unit_connector.get('connector') or {}

            socket_obj: Optional[Socket] = None
            socket_data = connector_data.get('socket', None)
            if socket_data is not None:
                socket_obj = Socket(
                    type = socket_data.get('type', None),
                    description = socket_data.get('description', None),
                    ocpp_name = socket_data.get('ocpp_name', None),
                    ocpp_code = socket_data.get('ocpp_code', None),
                )

            self.unit_connectors.append(
                self.Connector(
                    id = connector_data.get('id', None),
                    door = connector_data.get('door', None),
                    door_id = connector_data.get('door_id', None),
                    power = connector_data.get('power', None),
                    current = connector_data.get('current', None),
                    voltage = connector_data.get('voltage', None),
                    charge_method = connector_data.get('charge_method', None),
                    has_cable = connector_data.get('has_cable', None),
                    socket=socket_obj
                )
            )

        self.charge_schedules: List[Schedule] = []
        charge_schedules_data = data.get('charge_schedules') or []
        for charge_schedule_data in (item for item in charge_schedules_data if item is not None):
            status_data = charge_schedule_data.get('status', None)
            # Pod Point can return a null status, treat that as inactive
            status_obj = ScheduleStatus()
            if status_data:
                status_obj = ScheduleStatus(
                    is_active = status_data.get('is_active', None)
                )

            self.charge_schedules.append(
                Schedule(
                    uid = charge_schedule_data.get('uid', None),
                    start_day = charge_schedule_data.get('start_day', None),
                    start_time = charge_schedule_data.get('start_time', None),
                    end_day = charge_schedule_data.get('end_day', None),
                    end_time = charge_schedule_data.get('end_time', None),
                    status = status_obj
                )
            )

        self.charge_override: Optional[ChargeOverride] = None
        charge_override_data = data.get('charge_override', None)
        if charge_override_data is not None:
            self.charge_override = ChargeOverride(data=charge_override_data)


    @property
    def dict(self) -> Dict[str, Any]:
        """Dictionary representaion of a Pod"""
        dictionary: Dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "ppid": self.ppid,
            "payg": self.payg,
            "home": self.home,
            "public": self.public,
            "evZone": self.ev_zone,
            "location": self.location.dict,
            "address_id": self.address_id,
            "description": self.description,
            "commissioned_at": lazy_iso_format_datetime(self.commissioned_at),
            "created_at": lazy_iso_format_datetime(self.created_at),
            "last_contact_at": lazy_iso_format_datetime(self.last_contact_at),
            "contactless_enabled": self.contactless_enabled,
            "unit_id": self.unit_id,
            "timezone": self.timezone,
            "model": self.model.dict,
            "price": self.price,
            "statuses": [],
            "unit_connectors": [],
            "charge_schedules": [],
            "total_kwh": self.total_kwh,
            "total_charge_seconds": self.total_charge_seconds,
            "current_kwh": self.current_kwh,
            "total_cost": self.total_cost,
            "firmware": None,
            "charge_override": None,
            "offering_energy": self.offering_energy,
            "last_message_at": lazy_iso_format_datetime(self.last_message_at),
            "charging_state": self.charging_state if self.charging_state is not None else "Unknown",
            "connectivity_status": self.connectivity_status.dict if self.connectivity_status is not None else None,
        }

        for status in self.statuses:
            dictionary['statuses'].append(status.dict)

        for unit_connector in self.unit_connectors:
            dictionary['unit_connectors'].append(
                { "connector": unit_connector.dict }
            )

        for charge_schedule in self.charge_schedules:
            dictionary['charge_schedules'].append(charge_schedule.dict)

        if isinstance(self.firmware, Firmware):
            dictionary['firmware'] = self.firmware.dict

        if isinstance(self.charge_override, ChargeOverride):
            dictionary['charge_override'] = self.charge_override.dict

        return dictionary

    def to_json(self) -> str:
        """JSON representation of a Pod"""
        return json.dumps(self.dict, ensure_ascii=False)
    
    @property
    def is_pod_home(self) -> bool:
        """Whether this pod is managed by Pod Home delegated smart charging."""
        return self.smart_charging_status is not None

    @property
    def charge_mode(self) -> Optional[ChargeMode]:
        """what is the current charge override mode?"""
        override = self.charge_override

        if override is not None and override.active:
            return ChargeMode.OVERRIDE

        if self.smart_charging_status is not None:
            if self.smart_charging_status == "ACTIVE":
                return ChargeMode.SMART
            if self.smart_charging_status == "INACTIVE":
                # Only an open-ended override keeps charging always on
                if (
                    override is not None
                    and override.ends_at is None
                    and override.requested_at is not None
                ):
                    return ChargeMode.MANUAL
                return ChargeMode.SCHEDULED

            # A status we do not know about says nothing about the mode
            return None

        if override is None or override.ppid is None:
            return ChargeMode.SMART

        # An override which has run out no longer applies
        if override.ends_at is not None:
            return ChargeMode.SMART

        if override.requested_at is not None and override.received_at is not None:
            return ChargeMode.MANUAL

        _LOGGER.warning("Unable to calculate charge mode")
        return None

    @dataclass
    class Model:
        """Representation of a Model within a Pod from pod point"""
        id: Optional[int]
        name: Optional[str]
        vendor: Optional[str]
        supports_payg: Optional[bool] = False
        supports_ocpp: Optional[bool] = False
        supports_contactless: Optional[bool] = False
        image_url: Optional[str] = None

        @property
        def model(self) -> Optional[str]:
            """Returns the model name"""
            return self.name

        @property
        def dict(self) -> Dict[str, Any]:
            """A dictionary representation of a Model"""
            return {
                "id": self.id,
                "name": self.name,
                "vendor": self.vendor,
                "supports_payg": self.supports_payg,
                "supports_ocpp": self.supports_ocpp,
                "supports_contactless": self.supports_contactless,
                "image_url": self.image_url
            }

        def to_json(self) -> str:
            """JSON representation of a Model"""
            return json.dumps(self.dict, ensure_ascii=False)


    @dataclass
    class Location:
        """Representation of a Location within a Pod from pod point"""
        lat: Optional[float]
        lng: Optional[float]

        @property
        def dict(self) -> Dict[str, Optional[float]]:
            """Dictionary representation of a Locatiom"""
            return {
                "lat": self.lat,
                "lng": self.lng
            }

        def to_json(self) -> str:
            """JSON representation of a Location"""
            return json.dumps(self.dict, ensure_ascii=False)


    @dataclass
    class Status:
        """Representation of a Status within a Pod from pod point"""
        id: Optional[int]
        name: Optional[str]
        key_name: Optional[str]
        label: Optional[str]
        door: Optional[str]
        door_id: Optional[int]

        @property
        def dict(self) -> Dict[str, Any]:
            """Dictionary representation of a Status"""
            return {
                "id": self.id,
                "name": self.name,
                "key_name": self.key_name,
                "label": self.label,
                "door": self.door,
                "door_id": self.door_id
            }

        def to_json(self) -> str:
            """JSON representation of a Status"""
            return json.dumps(self.dict, ensure_ascii=False)


    @dataclass
    class Connector:
        """Representation of a Connector within a Pod from pod point"""
        id: Optional[int]
        door: Optional[str]
        door_id: Optional[int]
        power: Optional[int]
        current: Optional[int]
        voltage: Optional[int]
        charge_method: Optional[str]
        has_cable: Optional[bool]
        socket: Optional[Socket]

        @property
        def dict(self) -> Dict[str, Any]:
            """Dictionary representation of a Connector"""
            return {
                "id": self.id,
                "door": self.door,
                "door_id": self.door_id,
                "power": self.power,
                "current": self.current,
                "voltage": self.voltage,
                "charge_method": self.charge_method,
                "has_cable": self.has_cable,
                "socket": self.socket.dict if self.socket is not None else None
            }

        def to_json(self) -> str:
            """JSON representation of a Connector"""
            return json.dumps(self.dict, ensure_ascii=False)
