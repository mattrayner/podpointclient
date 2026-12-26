"""Represents Pod Point's 'delegated controls', which is what smart charging is based on"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from .helpers.functions import lazy_convert_to_datetime


def _dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _percent(value: Any) -> Optional[float]:
    """A percentage, or None for anything which cannot be one"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if 0 <= value <= 100 else None


class LinkedVehicle:
    """A vehicle linked to a charger in the Pod Point app.

    Its state comes from the vehicle's manufacturer, so can be hours old: see last_updated"""

    def __init__(self, data: Any) -> None:
        link = _dict(data)
        vehicle = _dict(link.get("vehicle"))
        state = _dict(vehicle.get("chargeState"))

        vehicle_id = vehicle.get("id")
        self.id: Optional[str] = (vehicle_id or None) if isinstance(vehicle_id, str) else None
        self.is_primary: bool = link.get("isPrimary") is True
        self.battery_level: Optional[float] = _percent(state.get("batteryLevelPercent"))
        self.charge_limit: Optional[float] = _percent(state.get("chargeLimitPercent"))
        self.last_updated: Optional[datetime] = (
            lazy_convert_to_datetime(state.get("lastUpdated") or None)
        )

    def __repr__(self) -> str:
        # Everything about it is personal data
        return "<LinkedVehicle>"


class SmartCharging:
    """The smart charging status of a charger, and the vehicles linked to it"""

    def __init__(self, data: Any) -> None:
        data = _dict(data)
        status = data.get("status")
        self.status: Optional[str] = status if isinstance(status, str) else None
        links = data.get("vehicleLinks")
        # None if Pod Point did not say, which is not the same as there being none. One
        # which cannot be read is kept, so that another is not taken for the primary one
        self.vehicles: Optional[List[LinkedVehicle]] = (
            [LinkedVehicle(link) for link in links] if isinstance(links, list) else None
        )

    @property
    def primary_vehicle(self) -> Optional[LinkedVehicle]:
        """The primary vehicle, or the only one. None if it is not clear which that is"""
        vehicles = self.vehicles or []
        candidates = [vehicle for vehicle in vehicles if vehicle.is_primary] or vehicles
        return candidates[0] if len(candidates) == 1 else None
