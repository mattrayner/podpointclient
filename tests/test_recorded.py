"""The client against replies recorded from a real Pod Home charger"""
import json
import re

import aiohttp
from aioresponses import CallbackResult, aioresponses
import pytest

from podpointclient.client import PodPointClient
from podpointclient.helpers.redact import REDACTED, redact

from recorded import REPLIES, RecordedPodPoint, reply


@pytest.fixture
async def recorded():
    """A signed out client, and the Pod Point it talks to"""
    pod_point = RecordedPodPoint()

    def answer(method):
        def callback(url, **kwargs):
            answer = pod_point.handle(method, url.path, kwargs.get("json"))
            body = answer["body"]
            return CallbackResult(
                status=answer["status"],
                body="" if body is None else json.dumps(body),
                content_type=answer["content_type"] or "application/octet-stream",
            )
        return callback

    with aioresponses() as m:
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            m.add(re.compile(".*"), method, callback=answer(method), repeat=True)
        async with aiohttp.ClientSession() as session:
            yield PodPointClient("jane@example.com", "secret", session=session), pod_point


async def test_reads(recorded):
    client, _ = recorded
    [pod] = await client.async_get_all_pods()
    assert (pod.id, pod.unit_id, pod.ppid, pod.timezone) == (12234, 198765, "PSL-123456", "UTC")
    assert [status.key_name for status in pod.statuses] == ["available"]
    assert [schedule.is_active for schedule in pod.charge_schedules] == [False] * 7
    assert pod.charge_override.ends_at is None

    connectivity = await client.async_get_connectivity_status(pod)
    assert connectivity.connectivity_status == "ONLINE"
    assert connectivity.charging_state == "IDLE"
    assert connectivity.offering_energy is True
    assert connectivity.last_message_at.tzinfo is not None

    schedules = await client.async_get_manual_schedules(pod)
    assert [schedule.start_day for schedule in schedules] == [1, 2, 3, 4, 5, 6, 7]
    assert {(s.start_time, s.end_time, s.is_active) for s in schedules} == {
        ("00:00:00", "00:00:01", False)
    }

    [firmware] = await client.async_get_firmware(pod)
    assert firmware.update_available is False
    assert (await client.async_get_user()).email == "jane@example.com"


async def test_charges(recorded):
    client, _ = recorded
    charges = await client.async_get_all_charges(perpage=500)

    # The second has no cost, and the last no charging time
    costs = [charge["energy_cost"] for charge in REPLIES["charges"]["body"]["charges"]]
    assert [charge.energy_cost for charge in charges] == costs
    assert None in costs
    assert [charge.location.home for charge in charges].count(False) >= 1
    assert None in [charge.charging_duration.raw for charge in charges]


async def test_every_mode(recorded):
    client, pod_point = recorded
    [pod] = await client.async_get_all_pods()

    async def state():
        override = await client.async_get_charger_charge_overrides(pod)
        [from_pods] = await client.async_get_all_pods()
        assert (override is None) == (from_pods.charge_override is None)
        if override is not None:
            assert override.ends_at == from_pods.charge_override.ends_at
            assert override.requested_at == from_pods.charge_override.requested_at
        kind = None if override is None else ("timed" if override.ends_at else "open")
        return await client.async_get_smart_charging_status(pod), kind

    assert await state() == ("INACTIVE", "open")

    # Pod Point answer 400 to a change which has already been made
    for _ in range(2):
        assert await client.async_set_smart_charging(pod, True) is True
        assert await state() == ("ACTIVE", None)

    # A boost is accepted during smart charging, and ends along with it
    assert (await client.async_set_charge_override(pod, minutes=15)).active is True
    assert await state() == ("ACTIVE", "timed")
    for _ in range(2):
        assert await client.async_set_smart_charging(pod, False) is True
        assert await state() == ("INACTIVE", None)

    # An empty text/html reply, whether or not there was anything to delete
    assert await client.async_set_basic_charge_mode_always_on(pod) is True
    for _ in range(2):
        assert await client.async_set_basic_charge_mode_scheduled(pod) is True
        assert await state() == ("INACTIVE", None)

    # A second boost replaces the first
    for minutes in (15, 20):
        boost = await client.async_set_charge_override(pod, minutes=minutes)
        assert (boost.ends_at - boost.requested_at).total_seconds() == minutes * 60
        assert await state() == ("INACTIVE", "timed")
        assert (await client.async_get_charge_override(pod)).ends_at == boost.ends_at

    for _ in range(2):
        assert await client.async_delete_charge_override(pod) is True
        assert await state() == ("INACTIVE", None)
    assert pod_point.mode == "scheduled"


async def test_token_refresh(recorded):
    client, pod_point = recorded
    [pod] = await client.async_get_all_pods()
    del pod_point.requests[:]

    assert await client.auth.async_replace_rejected_token(client.auth.access_token)
    assert [path.rsplit("/", 1)[-1] for _, path in pod_point.requests] == ["token", "sessions"]
    assert await client.async_get_smart_charging_status(pod) == "INACTIVE"


@pytest.mark.parametrize("name", sorted(REPLIES))
def test_personal_details_are_redacted(name):
    """Marks every value which is personal in the real reply, then looks for them"""
    personal = {
        "email", "displayName", "idToken", "refreshToken", "localId", "access_token",
        "refresh_token", "id_token", "ppid", "first_name", "last_name", "uid", "uuid",
        "lat", "lng", "address_id", "address1", "town", "postcode", "serialNumber",
        "enodeUserId", "unit_id", "user_id", "enodeVehicleId", "vehicleRegistrationPlate",
        "thirdPartyManagerProviderId", "brand", "model", "colour",
    }

    def mark(value, key=""):
        if isinstance(value, dict):
            return {k: mark(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [mark(v, key) for v in value]
        return "PERSONAL" if key in personal and value is not None else value

    redacted = json.dumps(redact(mark(reply(name)["body"])))
    assert "PERSONAL" not in redacted, redacted
    # Every UUID in the recording was made up in this form
    assert "00000000-0000-4000" not in redacted, redacted
    assert REDACTED in redacted or name not in ("pods", "user", "sign_in")
