"""Charge class, represents a 'Charge' from the podpoint apis"""

from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from .helpers.functions import lazy_convert_to_datetime

@dataclass
class ChargeDurationFormat:
    """Representation of Format within Duration within Charge from pod point"""
    value: Optional[str] = None
    unit: Optional[str]  = None

    def __str__(self) -> str:
        return " ".join(list(filter(None, [self.value, self.unit])))


class Charge:
    """Representation of a Charge from pod point"""
    def __init__(self, data: Dict[str, Any]) -> None:
        raw_id = data.get('id', None)
        if raw_id is not None and (isinstance(raw_id, bool) or not isinstance(raw_id, int)):
            raise TypeError("Charge id must be an int")
        self.id: Optional[int]             = raw_id
        self.kwh_used: Optional[float]     = data.get('kwh_used', 0.0)
        self.duration: Optional[int]       = data.get('duration', 0)
        self.starts_at: Optional[datetime] = lazy_convert_to_datetime(data.get('starts_at', None))
        self.ends_at: Optional[datetime]   = lazy_convert_to_datetime(data.get('ends_at', None))
        self.energy_cost: Optional[int]    = data.get('energy_cost', None)

        charging_duration_data = data.get('charging_duration')
        if not isinstance(charging_duration_data, dict):
            charging_duration_data = {}
        self.charging_duration = self.ChargingDuration(
            raw       = charging_duration_data.get('raw', None),
            formatted = charging_duration_data.get('formatted') or []
        )

        billing_event_data = data.get('billing_event') or {}
        self.billing_event = self.BillingEvent(
            id                   = billing_event_data.get('id', None),
            amount               = billing_event_data.get('amount', None),
            currency             = billing_event_data.get('currency', None),
            exchange_rate        = billing_event_data.get('exchange_rate', 0),
            presentment_amount   = billing_event_data.get('presentment_amount', None),
            presentment_currency = billing_event_data.get('presentment_currency', None)
        )

        location_data = data.get('location') or {}
        self.location = self.Location(data=location_data)

        pod_data = data.get('pod') or {}
        pod_id = pod_data.get('id', None)
        if pod_id is not None and type(pod_id) is not int:
            raise TypeError("Charge pod id must be an int")
        self.pod = self.Pod(id=pod_id)

        organisation_data = data.get('organisation') or {}
        self.organisation = self.Organisation(
            id = organisation_data.get('id', None),
            name = organisation_data.get('name', None)
        )

    @property
    def home(self) -> Optional[bool]:
        """Is this a 'home' charge?"""
        return self.location.home


    @dataclass
    class ChargingDuration:
        """Representation of a Duration within a Charge from pod point"""
        raw: Optional[int]                      = None
        formatted: List[ChargeDurationFormat]   = field(default_factory=list)

        def __init__(
            self,
            raw: Optional[int],
            formatted: Optional[List[Optional[Dict[str, Any]]]]
        ) -> None:
            # Callers add these up
            self.raw = raw if type(raw) is int and raw >= 0 else None
            self.formatted = []

            if isinstance(formatted, list):
                for formatted_data in (item for item in formatted if isinstance(item, dict)):
                    self.formatted.append(
                        ChargeDurationFormat(
                            value = formatted_data.get("value", None),
                            unit  = formatted_data.get("unit", None)
                        )
                    )

        def __str__(self) -> str:
            def dt_to_str(date_time: ChargeDurationFormat) -> str:
                return str(date_time)

            return " ".join(list(filter(None, map(dt_to_str ,self.formatted))))


    @dataclass
    class BillingEvent:
        """Represents a Billing Event from pod point"""
        id: Optional[int]           = None
        amount: Any                 = None
        currency: Any               = None
        exchange_rate: Optional[int] = 0
        presentment_amount: Any   = None
        presentment_currency: Any = None


    class Location:
        """Represents a Location within a charge from pod point"""
        def __init__(self, data: Dict[str, Any]) -> None:
            self.id: Optional[int]       = data.get('id', None)
            self.home: Optional[bool]    = data.get('home', None)
            self.timezone: Optional[str] = data.get('timezone', None)

            address_data = data.get('address') or {}
            self.address = self.Address(
                id=address_data.get('id', None),
                business_name=address_data.get('business_name', "")
            )


        @dataclass
        class Address:
            """Represents an address within a Location within a Charge from Pod Point"""
            id: Optional[int]            = None
            business_name: Optional[str] = ""


    @dataclass
    class Pod:
        """Represents a Pod within a Charge from pod point"""
        id: Optional[int] = None

    @dataclass
    class Organisation:
        """Repreents an Organisation within a Charge from pod point"""
        id: Optional[int]   = None
        name: Optional[str] = None
