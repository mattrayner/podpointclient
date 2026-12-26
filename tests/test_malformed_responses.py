"""Tests for responses holding the wrong types"""
import logging

import pytest

from podpointclient.errors import APIError
from podpointclient.factories import (
    ChargeFactory,
    ChargeOverrideFactory,
    ConnectivityStatusFactory,
    FirmwareFactory,
    PodFactory,
    UserFactory,
)

SECRET = "PSL-123456"


@pytest.mark.parametrize("build,key,bad", [
    (ChargeFactory().build_charges, "charges", {"pod": 5}),
    (ChargeFactory().build_charges, "charges", [SECRET]),
    (FirmwareFactory().build_firmwares, "data", {"versionInfo": SECRET}),
])
def test_bad_items_are_skipped(caplog, build, key, bad):
    with caplog.at_level(logging.WARNING):
        items = build({key: [{}, bad, None, {}]})

    assert len(items) == 2
    assert len(caplog.records) == 1
    assert "AttributeError" in caplog.text or "TypeError" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize("bad", [{"location": [SECRET]}, {"statuses": 5}, SECRET])
def test_a_bad_pod_is_an_error(bad):
    """Leaving a pod out would look like it had been removed from the account"""
    with pytest.raises(APIError) as error:
        PodFactory().build_pods({"pods": [{}, bad]})

    assert SECRET not in str(error.value)


def test_bad_evses_are_skipped(caplog):
    status = ConnectivityStatusFactory().build_connectivity_status(
        {"evses": [{"id": 1}, [SECRET], None]}
    )

    assert [evse.id for evse in status.evses] == [1]
    assert "evse" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize("build,response", [
    (PodFactory().build_pods, [SECRET]),
    (PodFactory().build_pods, {"pods": {"id": SECRET}}),
    (ChargeFactory().build_charges, {"charges": SECRET}),
    (FirmwareFactory().build_firmwares, {"data": {"serialNumber": SECRET}}),
    (UserFactory().build_user, [SECRET]),
    (UserFactory().build_user, {"users": [SECRET]}),
    (UserFactory().build_user, {"users": {"account": [SECRET]}}),
    (ChargeOverrideFactory().build_charge_override, [SECRET]),
    (ConnectivityStatusFactory().build_connectivity_status, [SECRET]),
    (ConnectivityStatusFactory().build_connectivity_status, {"evses": {"id": SECRET}}),
])
def test_wrong_shape_raises_api_error(build, response):
    with pytest.raises(APIError) as error:
        build(response)

    assert SECRET not in str(error.value)


@pytest.mark.parametrize("build,response", [
    (PodFactory().build_pods, [SECRET]),
    (PodFactory().build_pods, {"pods": {"id": SECRET}}),
    (ChargeFactory().build_charges, {"charges": SECRET}),
    (FirmwareFactory().build_firmwares, {"data": {"serialNumber": SECRET}}),
    (UserFactory().build_user, [SECRET]),
    (UserFactory().build_user, {"users": [SECRET]}),
    (UserFactory().build_user, {"users": {"account": [SECRET]}}),
    (ChargeOverrideFactory().build_charge_override, [SECRET]),
    (ConnectivityStatusFactory().build_connectivity_status, [SECRET]),
    (ConnectivityStatusFactory().build_connectivity_status, {"evses": {"id": SECRET}}),
])
def test_wrong_shape_propagates_status(build, response):
    with pytest.raises(APIError) as error:
        build(response, status=200)

    assert error.value.status == 200


@pytest.mark.parametrize("bad_id", [{}, [], True])
def test_unhashable_or_bool_ids_are_rejected(bad_id):
    items = ChargeFactory().build_charges({"charges": [{"id": bad_id}, {"id": 1}]})
    assert [item.id for item in items] == [1]

    with pytest.raises(APIError):
        PodFactory().build_pods({"pods": [{"id": bad_id}]})


def test_no_readable_items_is_an_error():
    """Having no readable pods is not the same as an account having no pods"""
    with pytest.raises(APIError, match="Unable to read any charge"):
        ChargeFactory().build_charges({"charges": [5, None, "charge"]})

    assert PodFactory().build_pods({"pods": [None]}) == []


@pytest.mark.parametrize("part", ["connectivityState", "energyOfferStatus", "connectors"])
@pytest.mark.parametrize("bad", [5, "UNKNOWN", [None], {}])
def test_a_bad_part_does_not_lose_the_rest_of_an_evse(part, bad):
    evse = {
        "connectivityState": {"connectivityStatus": "ONLINE"},
        "energyOfferStatus": {"isOfferingEnergy": True},
        "connectors": [{"chargingState": "CHARGING"}],
    }
    status = ConnectivityStatusFactory().build_connectivity_status({"evses": [{**evse, part: bad}]})

    found = {
        "connectivityState": status.connectivity_status,
        "energyOfferStatus": status.offering_energy,
        "connectors": status.charging_state,
    }
    assert found.pop(part) is None
    assert None not in found.values()


@pytest.mark.parametrize("bad", ["3600", -300, True, 1.5, float("nan"), {"s": 10}])
def test_a_bad_charging_time_is_unknown(bad):
    [charge] = ChargeFactory().build_charges({"charges": [{"id": 1, "charging_duration": {"raw": bad}}]})
    assert charge.charging_duration.raw is None


@pytest.mark.parametrize("bad", ["2 hours", 120, [1], {"raw": None, "formatted": "2 hours"}])
def test_a_bad_charging_duration_does_not_lose_the_charge(bad):
    [charge] = ChargeFactory().build_charges({"charges": [{"id": 1, "charging_duration": bad}]})
    assert charge.charging_duration.formatted == []


@pytest.mark.parametrize("bad", [True, "1", {"bad": 1}])
def test_a_charge_with_a_bad_pod_id_is_skipped(bad):
    charges = ChargeFactory().build_charges({"charges": [{"id": 1, "pod": {"id": bad}}, {"id": 2}]})
    assert [charge.id for charge in charges] == [2]


@pytest.mark.parametrize("bad", [0, False, {}, ""])
def test_evses_which_are_not_a_list_are_an_error(bad):
    with pytest.raises(APIError):
        ConnectivityStatusFactory().build_connectivity_status({"evses": bad})
