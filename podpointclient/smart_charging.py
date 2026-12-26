"""Represents Pod Point's 'delegated controls', which is what smart charging is based on"""

from datetime import datetime
from typing import Any

from .helpers.functions import as_dict, lazy_convert_to_datetime


def _percent(value: Any) -> float | None:
    """A percentage, or None for anything which cannot be one"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if 0 <= value <= 100 else None


class LinkedVehicle:
    """A vehicle linked to a charger in the Pod Point app.

    Its state comes from the vehicle's manufacturer, so can be hours old: see last_updated"""

    def __init__(self, data: Any) -> None:
        link = as_dict(data)
        vehicle = as_dict(link.get("vehicle"))
        state = as_dict(vehicle.get("chargeState"))

        vehicle_id = vehicle.get("id")
        self.id: str | None = (
            vehicle_id if isinstance(vehicle_id, str) and vehicle_id.strip() else None
        )
        raw_primary = link.get("isPrimary")
        self.is_primary: bool = raw_primary is True
        self._has_known_primary: bool = isinstance(data, dict) and isinstance(raw_primary, bool)
        self.battery_level: float | None = _percent(state.get("batteryLevelPercent"))
        self.charge_limit: float | None = _percent(state.get("chargeLimitPercent"))
        self.last_updated: datetime | None = (
            lazy_convert_to_datetime(state.get("lastUpdated") or None)
        )

    def __repr__(self) -> str:
        # Everything about it is personal data
        return "<LinkedVehicle>"


class SmartCharging:
    """The smart charging status of a charger, and the vehicles linked to it"""

    def __init__(self, data: Any) -> None:
        data = as_dict(data)
        status = data.get("status")
        self.status: str | None = status if isinstance(status, str) else None
        links = data.get("vehicleLinks")
        # None if Pod Point did not say, which is not the same as there being none. One
        # which cannot be read is kept, so that another is not taken for the primary one
        self.vehicles: list[LinkedVehicle] | None = (
            [LinkedVehicle(link) for link in links] if isinstance(links, list) else None
        )

    @property
    def primary_vehicle(self) -> LinkedVehicle | None:
        """The primary vehicle, or the only one. None if it is not clear which that is"""
        vehicles = self.vehicles or []
        if len(vehicles) == 1:
            return vehicles[0]
        if any(not vehicle._has_known_primary for vehicle in vehicles):  # pylint: disable=protected-access
            return None
        candidates = [vehicle for vehicle in vehicles if vehicle.is_primary]
        return candidates[0] if len(candidates) == 1 else None
