"""Tests for the Pod Home charger endpoints, and for how they fail"""
from datetime import datetime, timedelta, timezone
import logging
import re
from unittest.mock import AsyncMock, patch

import aiohttp
from aioresponses import aioresponses
import pytest

from podpointclient.charge_mode import ChargeMode
from podpointclient.charge_override import ChargeOverride
from podpointclient.client import PodPointClient
from podpointclient.errors import (
    APIError, ApiConnectionError, ApiServerError, AuthError, MfaError, SessionError
)
from podpointclient.helpers.api_wrapper import APIWrapper
from podpointclient.helpers.functions import path_segment
from podpointclient.helpers.redact import REDACTED, debug_error_body, redact, redact_text
from podpointclient.pod import Pod

BASE = "https://mobile-api.pod-point.com"
OVERRIDES = f"{BASE}/chargers/PSL-1/charge-overrides"
SCHEDULES = f"{BASE}/chargers/PSL-1/manual-schedules"
CONTROLS = f"{BASE}/smart-charging/delegated-controls/PSL-1"
LEGACY = f"{BASE}/api3/v5/units/1/charge-override"
BLOCKED = {"status": 403, "body": "<html>Blocked</html>", "content_type": "text/html"}
NOW = datetime.now(timezone.utc).replace(microsecond=0)


def iso(**delta):
    return (NOW + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(name="pod")
def pod_fixture():
    return Pod(data={"unit_id": 1, "ppid": "PSL-1"})


@pytest.fixture(name="client")
async def client_fixture():
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(
            username="user", password="password", session=session, http_debug=True
        )
        with patch.object(client.auth, "async_update_access_token", AsyncMock()):
            yield client


READS = [
    ("async_get_smart_charging_status", CONTROLS),
    ("async_get_charger_charge_overrides", OVERRIDES),
    ("async_get_manual_schedules", SCHEDULES),
]


@pytest.mark.parametrize("method,url", READS)
async def test_temporary_block_is_not_mistaken_for_unsupported(client, pod, method, url):
    with aioresponses() as m:
        m.get(url, **BLOCKED)
        with pytest.raises(ApiServerError):
            await getattr(client, method)(pod)


@pytest.mark.parametrize("method,url", READS)
@pytest.mark.parametrize("status", [403, 404])
async def test_rejection_means_unsupported(client, pod, method, url, status):
    with aioresponses() as m:
        m.get(url, status=status, payload={})
        assert not await getattr(client, method)(pod)


@pytest.mark.parametrize("method,url", READS)
@pytest.mark.parametrize("body,content_type", [
    ("<html>Maintenance PSL-1</html>", "text/html"),
    ("{broken", "application/json"),
])
async def test_unreadable_reads_raise_library_errors(
    client, pod, method, url, body, content_type
):
    with aioresponses() as m:
        m.get(url, status=200, body=body, content_type=content_type)
        with pytest.raises(APIError) as error:
            await getattr(client, method)(pod)
    assert "PSL-1" not in str(error.value)
    assert not isinstance(error.value.__cause__, aiohttp.ClientError)


async def test_unreadable_write_raises_a_library_error(client, pod):
    with aioresponses() as m:
        m.post(OVERRIDES, status=200, body="<html>", content_type="text/html")
        with pytest.raises(APIError):
            await client.async_set_basic_charge_mode_always_on(pod)


async def test_dropped_connection_reading_a_write(client, pod):
    with aioresponses() as m, patch(
        "aiohttp.ClientResponse.json", side_effect=aiohttp.ClientPayloadError("PSL-1")
    ):
        m.post(OVERRIDES, status=200, payload=[])
        with pytest.raises(ApiConnectionError) as error:
            await client.async_set_basic_charge_mode_always_on(pod)
    assert "PSL-1" not in str(error.value)


async def test_empty_responses(client, pod):
    with aioresponses() as m:
        m.get(OVERRIDES, status=204)
        m.get(SCHEDULES, status=204)
        m.post(OVERRIDES, status=204)
        assert await client.async_get_charger_charge_overrides(pod) is None
        assert await client.async_get_manual_schedules(pod) == []
        assert await client.async_set_basic_charge_mode_always_on(pod) is True


async def test_list_responses_are_redacted_when_debugging(client, pod, caplog):
    with aioresponses() as m, caplog.at_level(logging.DEBUG):
        m.get(OVERRIDES, payload=[{"requestedAt": iso(), "ppid": "ABC123"}])
        await client.async_get_charger_charge_overrides(pod)
    assert "requestedAt" in caplog.text
    assert "ABC123" not in caplog.text


@pytest.mark.parametrize("payload,ends_at,found", [
    ({}, None, False),
    ([], None, False),
    (None, None, False),
    ("text", None, False),
    ([None, {"id": 1}], None, False),
    ([{"requestedAt": iso(), "deletedAt": iso()}], None, False),
    ([{"requested_at": iso(), "deleted_at": iso()}], None, False),
    ({"data": [{"requestedAt": iso()}]}, None, True),
    ({"requestedAt": iso(), "endsAt": iso(hours=1)}, iso(hours=1), True),
    # In either order, the one which still applies wins
    ([{"requestedAt": iso(hours=-1)},
      {"requestedAt": iso(hours=-9), "endAt": iso(hours=-8)}], None, True),
    ([{"requestedAt": iso(hours=-9), "endAt": iso(hours=-8)},
      {"requestedAt": iso(hours=-1)}], None, True),
    # Then the most recent
    ([{"requestedAt": iso(hours=-1), "endAt": iso(hours=2)},
      {"requestedAt": iso(hours=-2), "endAt": iso(hours=1)}], iso(hours=2), True),
    # Active timed boost beats open-ended override even without requestedAt
    ([{"requestedAt": iso()}, {"endAt": iso(hours=1)}], iso(hours=1), True),
    ([{"endAt": iso(hours=1)}, {"requestedAt": iso()}], iso(hours=1), True),
])
def test_choosing_an_override(pod, payload, ends_at, found):
    override = PodPointClient._parse_charger_charge_override(payload, pod)

    assert (override is not None) is found
    if override is not None:
        assert override.ppid == "PSL-1"
        assert (override.ends_at is None) is (ends_at is None)
        if ends_at is not None:
            assert override.ends_at.strftime("%Y-%m-%dT%H:%M:%SZ") == ends_at


async def test_smart_fallback_enables_smart_charging(client, pod):
    with aioresponses() as m:
        m.delete(LEGACY, status=403, payload={})
        m.delete(OVERRIDES, status=200, payload=[])
        m.patch(CONTROLS, status=200, payload={"status": "ACTIVE"})
        assert await client.async_set_charge_mode_smart(pod) is True
        assert any(method == "PATCH" for method, _ in m.requests)


@pytest.mark.parametrize("delete_status,succeeds", [(204, True), (404, False)])
async def test_smart_fallback_without_delegated_control(
    client, pod, delete_status, succeeds
):
    with aioresponses() as m:
        m.delete(LEGACY, status=403, payload={})
        m.delete(OVERRIDES, status=delete_status, payload={})
        m.patch(CONTROLS, status=404, payload={})
        if succeeds:
            assert await client.async_set_charge_mode_smart(pod) is True
        else:
            with pytest.raises(APIError):
                await client.async_set_charge_mode_smart(pod)


async def test_blocked_writes_do_not_fall_back(client, pod):
    with aioresponses() as m:
        m.delete(LEGACY, **BLOCKED)
        m.delete(LEGACY, **BLOCKED)
        m.put(LEGACY, **BLOCKED)
        m.put(LEGACY, **BLOCKED)
        for command in (
            client.async_set_charge_mode_smart(pod),
            client.async_delete_charge_override(pod),
            client.async_set_charge_mode_manual(pod),
            client.async_set_charge_override(pod, hours=1),
        ):
            with pytest.raises(ApiServerError):
                await command
        assert {url.path for _, url in m.requests} == {"/api3/v5/units/1/charge-override"}


async def test_nothing_is_sent_without_a_ppid(client):
    pod = Pod(data={"unit_id": 1})
    with aioresponses() as m:
        assert await client.async_get_smart_charging_status(pod) is None
        assert await client.async_get_charger_charge_overrides(pod) is None
        assert await client.async_get_manual_schedules(pod) == []
        assert await client.async_get_connectivity_status(pod) is None
        assert await client.async_set_smart_charging(pod, enabled=True) is False
        assert await client.async_set_basic_charge_mode_always_on(pod) is False
        assert await client.async_set_basic_charge_mode_scheduled(pod) is False
        assert not m.requests


@pytest.mark.parametrize("status,override,expected", [
    ("ACTIVE", None, ChargeMode.SMART),
    ("ACTIVE", {"requested_at": iso()}, ChargeMode.SMART),
    ("INACTIVE", None, ChargeMode.SCHEDULED),
    ("INACTIVE", {"requested_at": iso()}, ChargeMode.MANUAL),
    ("INACTIVE", {"requested_at": iso(), "ends_at": iso(hours=1)}, ChargeMode.OVERRIDE),
    ("INACTIVE", {"requested_at": iso(hours=-3), "ends_at": iso(hours=-1)},
     ChargeMode.SCHEDULED),
    ("SOMETHING_NEW", None, None),
])
def test_pod_home_charge_mode(pod, status, override, expected):
    assert pod.is_pod_home is False
    pod.smart_charging_status = status
    pod.charge_override = ChargeOverride(data=override) if override else None

    assert pod.is_pod_home is True
    assert pod.charge_mode == expected


def test_path_segment():
    assert path_segment(1234) == "1234"
    assert path_segment("PSL-1") == "PSL-1"
    assert path_segment("../users?a#b") == "..%2Fusers%3Fa%23b"
    for value in (None, "", ".", ".."):
        with pytest.raises(APIError):
            path_segment(value)


def test_redaction_of_pod_home_identifiers():
    assert "211092" not in redact_text(f"{BASE}/smart-charging/delegated-controls/211092")
    assert "psl-1234" not in redact_text("charger psl-1234")
    assert "abc.def" not in redact_text("authorization: bearer abc.def")
    assert redact({"address_id": 987}) == {"address_id": REDACTED}


@pytest.mark.parametrize("prefix", ["\ufeff", ")]}'\n", " \ufeff\n"])
def test_broken_json_is_never_shown(prefix):
    assert "secret-name" not in debug_error_body(prefix + '{"name": "secret-name')


@pytest.mark.parametrize("method", ["put", "post", "patch", "delete"])
async def test_writes_do_not_follow_redirects(method):
    async with aiohttp.ClientSession() as session:
        with aioresponses() as m:
            getattr(m, method)(
                "https://example.com/a",
                status=307,
                headers={"Location": "https://evil.example/b"},
            )
            kwargs = {} if method == "delete" else {"body": {"password": "x"}}
            with pytest.raises(APIError):
                await getattr(APIWrapper(session), method)(
                    "https://example.com/a", headers={}, **kwargs
                )
            assert {url.host for _, url in m.requests} == {"example.com"}


async def test_mfa_does_not_follow_redirects(client):
    with aioresponses() as m:
        m.post(
            "https://example.com/mfa",
            status=308,
            headers={"Location": "https://evil.example/b"},
        )
        with pytest.raises(MfaError):
            await client.auth._mfa_request("https://example.com/mfa", {"code": "1"})
        assert {url.host for _, url in m.requests} == {"example.com"}


@pytest.fixture(name="pod_home")
def pod_home_fixture(pod):
    pod.smart_charging_status = "INACTIVE"
    return pod


async def test_pod_home_overrides_skip_the_legacy_endpoint(client, pod_home):
    with aioresponses() as m:
        m.post(OVERRIDES, payload=[{"requestedAt": iso(), "endAt": iso(hours=1)}])
        m.get(OVERRIDES, payload=[{"requestedAt": iso(), "endAt": iso(hours=1)}])
        m.delete(OVERRIDES, status=204)

        assert (await client.async_set_charge_override(pod_home, hours=1)).active
        assert (await client.async_get_charge_override(pod_home)).active
        assert await client.async_delete_charge_override(pod_home) is True
        assert {url.path for _, url in m.requests} == {"/chargers/PSL-1/charge-overrides"}


@pytest.mark.parametrize("legacy_status", [404, 403])
async def test_deleting_a_missing_override_succeeds(client, pod, legacy_status):
    with aioresponses() as m:
        m.delete(LEGACY, status=legacy_status, payload={})
        m.delete(OVERRIDES, status=404, payload={})
        assert await client.async_delete_charge_override(pod) is True


async def test_deleting_a_missing_pod_home_override_succeeds(client, pod_home):
    with aioresponses() as m:
        m.delete(OVERRIDES, status=404, payload={})
        assert await client.async_delete_charge_override(pod_home) is True


async def test_other_delete_errors_are_still_raised(client, pod_home):
    with aioresponses() as m:
        m.delete(OVERRIDES, status=403, payload={})
        with pytest.raises(APIError):
            await client.async_delete_charge_override(pod_home)


async def test_get_override_falls_back_to_pod_home(client, pod):
    with aioresponses() as m:
        m.get(LEGACY, status=403, payload={})
        m.get(OVERRIDES, status=200, payload=[{"requestedAt": iso(), "endAt": iso(hours=1)}])
        override = await client.async_get_charge_override(pod)
    assert override.ends_at == NOW + timedelta(hours=1)


@pytest.mark.parametrize("response,error", [(BLOCKED, ApiServerError), ({"status": 404}, APIError)])
async def test_get_override_only_falls_back_when_refused(client, pod, response, error):
    with aioresponses() as m:
        m.get(LEGACY, **response)
        with pytest.raises(error):
            await client.async_get_charge_override(pod)


@pytest.mark.parametrize("enabled,status", [(False, "INACTIVE"), (True, "ACTIVE")])
async def test_set_smart_charging_succeeds_when_already_in_desired_state(
    client, pod_home, enabled, status
):
    with aioresponses() as m:
        m.patch(CONTROLS, status=400, payload={"message": "Request failed with status code 400"})
        m.get(CONTROLS, status=200, payload={"status": status})
        assert await client.async_set_smart_charging(pod_home, enabled) is True


async def test_set_smart_charging_raises_400_when_state_does_not_match(client, pod_home):
    with aioresponses() as m:
        m.patch(CONTROLS, status=400, payload={"message": "Request failed with status code 400"})
        m.get(CONTROLS, status=200, payload={"status": "ACTIVE"})
        with pytest.raises(APIError) as exc_info:
            await client.async_set_smart_charging(pod_home, False)
        assert exc_info.value.status == 400


async def test_set_smart_charging_raises_a_server_error_from_the_followup_get(client, pod_home):
    with aioresponses() as m:
        m.patch(CONTROLS, status=400, payload={"message": "Request failed with status code 400"})
        m.get(CONTROLS, status=500, body="Server error")
        with pytest.raises(ApiServerError) as exc_info:
            await client.async_set_smart_charging(pod_home, False)
        assert exc_info.value.status == 500


async def test_set_smart_charging_raises_the_400_if_the_status_is_not_known(client, pod_home):
    with aioresponses() as m:
        m.patch(CONTROLS, status=400, payload={"message": "Request failed with status code 400"})
        m.get(CONTROLS, status=422, payload={})
        with pytest.raises(APIError) as exc_info:
            await client.async_set_smart_charging(pod_home, False)
        assert exc_info.value.status == 400


@pytest.mark.parametrize("auth_error", [AuthError(401, "Bad token"), SessionError(401, "Expired")])
async def test_set_smart_charging_reraises_auth_errors_from_followup_get(
    client, pod_home, auth_error
):
    with aioresponses() as m, patch.object(
        client, "async_get_smart_charging_status", AsyncMock(side_effect=auth_error)
    ):
        m.patch(CONTROLS, status=400, payload={"message": "Request failed with status code 400"})
        with pytest.raises(type(auth_error)):
            await client.async_set_smart_charging(pod_home, False)


async def test_charge_mode_smart_without_an_override_to_delete(client):
    legacy = Pod(data={"unit_id": 1, "ppid": "PSL-1"})
    with aioresponses() as m:
        m.delete(re.compile(f"^{re.escape(LEGACY)}"), status=404, payload={})
        assert await client.async_set_charge_mode_smart(legacy) is True
