import json
from enum import auto

import pytest

from podpointclient.charge_mode import ChargeMode
from podpointclient.helpers.enums import StringEnum
from podpointclient.pod import StatusName, StatusKeyName


@pytest.mark.parametrize("enum_class,expected", [
    (ChargeMode, {"MANUAL": "Manual", "SMART": "Smart", "OVERRIDE": "Override", "SCHEDULED": "Scheduled"}),
    (StatusName, {
        "AVAILABLE": "Available",
        "UNAVAILABLE": "Unavailable",
        "CHARGING": "Charging",
        "OUT_OF_SERVICE": "Out of Service",
        "SUSPENDED_EV": "Charged*",
    }),
    (StatusKeyName, {
        "AVAILABLE": "available",
        "UNAVAILABLE": "unavailable",
        "CHARGING": "charging",
        "OUT_OF_SERVICE": "out-of-service",
        "SUSPENDED_EV": "suspended-ev",
        "IDLE": "idle",
        "PENDING": "pending",
        "SUSPENDED_EVSE": "suspended-evse",
    }),
])
def test_string_enum_behaviour(enum_class, expected):
    assert [member.name for member in enum_class] == list(expected)

    for name, value in expected.items():
        member = enum_class[name]

        assert isinstance(member, str)
        assert member == value
        assert hash(member) == hash(value)
        assert enum_class(value) is member
        assert member.value == value
        assert str(member) == value
        assert format(member) == value
        assert f"{member}" == value
        assert f"{member:>16}" == f"{value:>16}"
        assert "%s" % member == value
        assert json.dumps(member) == json.dumps(value)
        assert json.dumps({member: member}) == json.dumps({value: value})


def test_auto_uses_the_member_name():
    class Example(StringEnum):
        UPPER_CASE = auto()
        MixedCase = auto()

    assert Example.UPPER_CASE == "UPPER_CASE"
    assert Example.MixedCase == "MixedCase"
