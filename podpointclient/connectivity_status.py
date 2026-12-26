"""Connectivity State class, represents a 'Connectivity State' from the podpoint apis"""

from datetime import datetime
from typing import Dict, Any, List, Optional
from .errors import APIError
from .helpers.functions import as_dict, build_each, lazy_convert_to_datetime, lazy_iso_format_datetime
import json

# {
# 	"ppid": "PSL-123456",
# 	"evses": [{
# 		"id": 1,
# 		"connectivityState": {
# 			"protocol": "POW",
# 			"connectivityStatus": "ONLINE",
# 			"signalStrength": -68,
# 			"lastMessageAt": "2024-04-05T18:36:29Z",
# 			"connectionStartedAt": "2024-04-05T18:26:26.819Z",
# 			"connectionQuality": 3
# 		},
# 		"connectors": [{
# 			"id": 1,
# 			"door": "A",
# 			"chargingState": "SUSPENDED_EV"
# 		}],
# 		"architecture": "arch3",
# 		"energyOfferStatus": {
# 			"isOfferingEnergy": true,
# 			"reason": "CHARGE_SCHEDULE",
# 			"until": null,
# 			"randomDelay": null,
# 			"doNotCache": false
# 		}
# 	}],
# 	"connectedComponents": ["evses"]
# }

class Evse:
    """Represents a Location within a charge from pod point"""

    def __init__(self, data: Dict[str, Any]) -> None:
        self.id: Optional[int] = data.get('id', None)
        self.architecture: Optional[str] = data.get('architecture', None)

        connectivity_state_data = as_dict(data.get('connectivityState'))
        self.connectivity_state = self.ConnectivityState(data=connectivity_state_data)

        connectors_data = data.get('connectors')
        if not isinstance(connectors_data, list):
            connectors_data = []
        self.connectors: List[Evse.Connector] = []
        for connector in (item for item in connectors_data if isinstance(item, dict)):
            self.connectors.append(self.Connector(data=connector))

        energy_offer_status_data = as_dict(data.get('energyOfferStatus'))
        self.energy_offer_status = self.EnergyOfferStatus(data=energy_offer_status_data)

    @property
    def dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "architecture": self.architecture,
            "connectivityState": self.connectivity_state.dict,
            "connectors": [connector.dict for connector in self.connectors],
            "energyOfferStatus": self.energy_offer_status.dict
        }

    class ConnectivityState:
        """Represents a Location within a charge from pod point"""

        def __init__(self, data: Dict[str, Any]) -> None:
            self.protocol: Optional[str] = data.get('protocol', None)
            self.connectivity_status: Optional[str] = data.get('connectivityStatus', None)
            self.signal_strength: Optional[int] = data.get('signalStrength', None)
            self.last_message_at: Optional[datetime] = lazy_convert_to_datetime(data.get('lastMessageAt', None))
            self.connection_started_at: Optional[datetime] = lazy_convert_to_datetime(data.get('connectionStartedAt', None))
            self.connection_quality: Optional[int] = data.get('connectionQuality', None)

        @property
        def dict(self) -> Dict[str, Any]:
            return {
                "protocol": self.protocol,
                "connectivityStatus": self.connectivity_status,
                "signalStrength": self.signal_strength,
                "lastMessageAt": lazy_iso_format_datetime(self.last_message_at),
                "connectionStartedAt": lazy_iso_format_datetime(self.connection_started_at),
                "connectionQuality": self.connection_quality
            }

        def to_json(self) -> str:
            """JSON representation of a ConnectivityState object"""
            return json.dumps(self.dict, ensure_ascii=False)

    class Connector:
        """Represents a Location within a charge from pod point"""

        def __init__(self, data: Dict[str, Any]) -> None:
            self.id: Optional[int] = data.get('id', None)
            self.door: Optional[str] = data.get('door', None)
            self.charging_state: Optional[str] = data.get('chargingState', None)

        @property
        def dict(self) -> Dict[str, Any]:
            return {
                "id": self.id,
                "door": self.door,
                "chargingState": self.charging_state
            }

        def to_json(self) -> str:
            """JSON representation of a ConnectivityState object"""
            return json.dumps(self.dict, ensure_ascii=False)

    def to_json(self) -> str:
        """JSON representation of a ConnectivityState object"""
        return json.dumps(self.dict, ensure_ascii=False)

    class EnergyOfferStatus:
        """Represents a Location within a charge from pod point"""

        def __init__(self, data: Dict[str, Any]) -> None:
            offering = data.get('isOfferingEnergy', None)
            self.is_offering_energy: Optional[bool] = offering if isinstance(offering, bool) else None
            self.reason: Optional[str] = data.get('reason', None)
            self.until: Optional[datetime] = lazy_convert_to_datetime(data.get('until', None))
            self.random_delay: Any = data.get('randomDelay', None)
            do_not_cache = data.get('doNotCache', None)
            self.do_not_cache: Optional[bool] = (
                do_not_cache if isinstance(do_not_cache, bool) else None
            )

        @property
        def dict(self) -> Dict[str, Any]:
            return {
                "isOfferingEnergy": self.is_offering_energy,
                "reason": self.reason,
                "until": lazy_iso_format_datetime(self.until),
                "randomDelay": self.random_delay,
                "doNotCache": self.do_not_cache
            }

        def to_json(self) -> str:
            """JSON representation of a ConnectivityState object"""
            return json.dumps(self.dict, ensure_ascii=False)


class ConnectivityStatus:
    """Representation of a Connectivity State from pod point"""

    def __init__(self, data: Dict[str, Any]) -> None:
        self.ppid: Optional[str] = data.get('ppid', None)
        connected_components = data.get('connectedComponents')
        self.connected_components: List[str] = (
            connected_components if isinstance(connected_components, list) else []
        )

        evses_data = data.get('evses')
        if evses_data is None:
            evses_data = []
        if not isinstance(evses_data, list):
            raise APIError("Unexpected connectivity status response from Pod Point")
        self.evses: List[Evse] = build_each(lambda item: Evse(data=item), evses_data, 'evse')

    @property
    def dict(self) -> Dict[str, Any]:
        return {
            "ppid": self.ppid,
            "connected_components": self.connected_components,
            "evses": [evse.dict for evse in self.evses]
        }

    @property
    def _first_evse(self) -> Optional[Evse]:
        return self.evses[0] if self.evses else None

    @property
    def connectivity_status(self) -> Optional[str]:
        """Return the connectivity status of the first evse"""
        evse = self._first_evse
        if evse is None or evse.connectivity_state is None:
            return None

        return evse.connectivity_state.connectivity_status

    @property
    def last_message_at(self) -> Optional[datetime]:
        """Return the last message at of the first evse"""
        evse = self._first_evse
        if evse is None or evse.connectivity_state is None:
            return None

        return evse.connectivity_state.last_message_at

    @property
    def charging_state(self) -> Optional[str]:
        """Return the charging state of the first evse"""
        evse = self._first_evse
        if evse is None or not evse.connectors or evse.connectors[0] is None:
            return None

        return evse.connectors[0].charging_state

    @property
    def offering_energy(self) -> Optional[bool]:
        """Return the offering energy of the first evse"""
        evse = self._first_evse
        if evse is None or evse.energy_offer_status is None:
            return None

        return evse.energy_offer_status.is_offering_energy

    def to_json(self) -> str:
        """JSON representation of a ConnectivityState object"""
        return json.dumps(self.dict, ensure_ascii=False)
