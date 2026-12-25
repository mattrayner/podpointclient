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
        {"evses": [{"id": 1}, {"connectivityState": [SECRET]}, None]}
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
