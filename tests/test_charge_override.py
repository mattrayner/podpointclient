import json
import pytest
from freezegun import freeze_time
from podpointclient.charge_override import ChargeOverride
from podpointclient.factories import ChargeOverrideFactory
from datetime import datetime, timezone, timedelta
from podpointclient.errors import APIError, ChargeOverrideValidationError

@freeze_time("Jan 1st, 2022")
def test_complete_charge_override():
    charge_override_data = {
        "ppid": "PSL-123456",
        "requested_at": "2022-01-01T00:00:00.000Z",
        "received_at": "2022-01-01T00:00:00.000Z",
        "ends_at": "2022-01-01T03:02:01.000Z"
    }
    charge_override = ChargeOverride(data=charge_override_data)

    assert charge_override.ppid == 'PSL-123456'
    assert charge_override.requested_at == datetime(2022, 1, 1, 0, 0, tzinfo=timezone.utc) 
    assert charge_override.received_at == datetime(2022, 1, 1, 0, 0, tzinfo=timezone.utc) 
    assert charge_override.ends_at == datetime(2022, 1, 1, 3, 2, 1, tzinfo=timezone.utc) 

    assert charge_override.dict == {
        "ppid": "PSL-123456",
        "requested_at": "2022-01-01T00:00:00+00:00",
        "received_at": "2022-01-01T00:00:00+00:00",
        "ends_at": "2022-01-01T03:02:01+00:00"
    }

    # Test active
    assert charge_override.active is True
    assert charge_override.remaining_time == timedelta(hours=3, minutes=2, seconds=1)
    
    charge_override.ends_at = datetime(2021, 1, 1, 3, 2, 1, tzinfo=timezone.utc) 
    assert charge_override.active is False
    assert charge_override.remaining_time is None
    
    charge_override.ends_at = None
    assert charge_override.active is False
    assert charge_override.remaining_time is None

def test_empty_charge_override():
    charge_override = ChargeOverride(data={})

    assert charge_override.ppid is None
    assert charge_override.requested_at is None
    assert charge_override.received_at is None
    assert charge_override.ends_at is None

    assert charge_override.dict == {
        "ppid": None,
        "requested_at": None,
        "received_at": None,
        "ends_at": None
    }

    assert charge_override.active is False


def test_charge_override_to_json():
    charge_override = ChargeOverride(data={"ppid": "PSL-123456", "ends_at": "2022-01-01T03:02:01.000Z"})

    assert json.loads(charge_override.to_json()) == {
        "ppid": "PSL-123456",
        "requested_at": None,
        "received_at": None,
        "ends_at": "2022-01-01T03:02:01+00:00"
    }


def test_charge_override_factory():
    factory = ChargeOverrideFactory()

    assert factory.build_charge_override(None) is None
    assert factory.build_charge_override({"ppid": "PSL-123456"}).ppid == "PSL-123456"


def test_validation_error_is_an_api_error_and_a_value_error():
    error = ChargeOverrideValidationError()

    assert isinstance(error, APIError)
    assert isinstance(error, ValueError)
    assert error.status is None
