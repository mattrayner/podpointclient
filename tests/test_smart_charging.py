"""Tests for the vehicles linked to a Pod Home charger"""
from datetime import datetime, timezone
import re
from unittest.mock import AsyncMock

import aiohttp
from aioresponses import aioresponses
import pytest

from podpointclient.client import PodPointClient
from podpointclient.pod import Pod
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
    # One which cannot be read does not hide the one Pod Point say is primary
    ([link(True, batteryLevelPercent=2), None], 2),
    ([link(True, batteryLevelPercent=2), {"vehicle": {"id": "b"}}], 2),
])
def test_primary_vehicle(links, level):
    assert SmartCharging({"vehicleLinks": links}).primary_vehicle.battery_level == level


@pytest.mark.parametrize("links", [
    [link(False), link(False)], [link(True), link(True)], [], None, "x", {}, [None, 1],
    # Which is primary cannot be read
    [link(False), None],
])
def test_no_clear_primary_vehicle(links):
    assert SmartCharging({"vehicleLinks": links}).primary_vehicle is None


def test_whitespace_vehicle_id_is_rejected():
    vehicle = SmartCharging({"vehicleLinks": [{"isPrimary": True, "vehicle": {"id": "   "}}]}).primary_vehicle
    assert vehicle is not None
    assert vehicle.id is None


@pytest.mark.parametrize("value", [None, True, "80", -1, 101, float("nan"), [], {}])
def test_levels_which_are_not_percentages(value):
    vehicle = SmartCharging({"vehicleLinks": [link(batteryLevelPercent=value)]}).primary_vehicle
    assert vehicle.battery_level is None


@pytest.mark.parametrize("data", [None, [], "x", {"status": 1}, {"vehicleLinks": [{"vehicle": {"id": 1, "chargeState": "x"}}]}])
def test_unexpected_data(data):
    assert SmartCharging(data).status is None


@pytest.mark.parametrize("unread", [None, {}, 5])
def test_another_vehicle_is_not_taken_for_an_unreadable_primary_one(unread):
    links = [{"isPrimary": True, "vehicle": unread}, link(False, batteryLevelPercent=22)]
    assert SmartCharging({"vehicleLinks": links}).primary_vehicle.battery_level is None


def test_unsaid_vehicles_are_not_none_linked():
    assert SmartCharging({"status": "ACTIVE"}).vehicles is None
    assert SmartCharging({"vehicleLinks": []}).vehicles == []


def test_repr_has_no_personal_data():
    assert repr(SmartCharging({"vehicleLinks": [link()]}).vehicles) == "[<LinkedVehicle>]"


@pytest.mark.parametrize("answer", [{"status": 204}, {"body": "null"}])
async def test_no_reply_is_unsupported(answer):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient("a@example.com", "secret", session=session)
        client.auth.async_update_access_token = AsyncMock()
        client.auth.access_token = "token"
        with aioresponses() as m:
            m.get(re.compile(".*delegated-controls.*"), content_type="application/json", **answer)
            assert await client.async_get_smart_charging(Pod(data={"ppid": "PSL-1"})) is None
