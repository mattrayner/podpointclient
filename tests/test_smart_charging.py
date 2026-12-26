"""Tests for the vehicles linked to a Pod Home charger"""
from datetime import datetime, timezone

import pytest

from podpointclient.smart_charging import SmartCharging


def link(primary=True, **state):
    return {"isPrimary": primary, "vehicle": {"id": "a", "chargeState": state}}


def test_vehicle():
    smart = SmartCharging({"status": "INACTIVE", "vehicleLinks": [link(
        batteryLevelPercent=80, chargeLimitPercent=90, lastUpdated="2026-12-26T09:15:38.000Z"
    )]})
    vehicle = smart.primary_vehicle
    assert smart.status == "INACTIVE"
    assert (vehicle.id, vehicle.battery_level, vehicle.charge_limit) == ("a", 80, 90)
    assert vehicle.last_updated == datetime(2026, 12, 26, 9, 15, 38, tzinfo=timezone.utc)


@pytest.mark.parametrize("links,level", [
    ([link(False, batteryLevelPercent=1), link(True, batteryLevelPercent=2)], 2),
    ([link(False, batteryLevelPercent=1)], 1),
])
def test_primary_vehicle(links, level):
    assert SmartCharging({"vehicleLinks": links}).primary_vehicle.battery_level == level


@pytest.mark.parametrize("links", [
    [link(False), link(False)], [link(True), link(True)], [], None, "x", {}, [None, 1, {}, {"vehicle": None}],
])
def test_no_clear_primary_vehicle(links):
    assert SmartCharging({"vehicleLinks": links}).primary_vehicle is None


@pytest.mark.parametrize("value", [None, True, "80", -1, 101, float("nan"), [], {}])
def test_levels_which_are_not_percentages(value):
    vehicle = SmartCharging({"vehicleLinks": [link(batteryLevelPercent=value)]}).primary_vehicle
    assert vehicle.battery_level is None


@pytest.mark.parametrize("data", [None, [], "x", {"status": 1}, {"vehicleLinks": [{"vehicle": {"id": 1, "chargeState": "x"}}]}])
def test_unexpected_data(data):
    assert SmartCharging(data).status is None
