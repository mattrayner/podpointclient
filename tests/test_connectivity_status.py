import json
import pytest
from podpointclient.connectivity_status import ConnectivityStatus, Evse
from datetime import datetime, timezone


@pytest.fixture
def connectivity_state_data():
    return {
        "ppid": "PSL-123456",
        "evses": [{
            "id": 1,
            "connectivityState": {
                "protocol": "POW",
                "connectivityStatus": "ONLINE",
                "signalStrength": -68,
                "lastMessageAt": "2024-04-05T18:36:29Z",
                "connectionStartedAt": "2024-04-05T18:26:26.819Z",
                "connectionQuality": 3
            },
            "connectors": [{
                "id": 1,
                "door": "A",
                "chargingState": "SUSPENDED_EV"
            }],
            "architecture": "arch3",
            "energyOfferStatus": {
                "isOfferingEnergy": True,
                "reason": "CHARGE_SCHEDULE",
                "until": None,
                "randomDelay": None,
                "doNotCache": False
            }
        }],
        "connectedComponents": ["evses"]
    }


def test_connectivity_state_initialization(connectivity_state_data):
    cs = ConnectivityStatus(connectivity_state_data)
    assert cs.ppid == "PSL-123456"
    assert cs.connected_components == ["evses"]
    assert len(cs.evses) == 1

    assert Evse == type(cs.evses[0])
    assert cs.evses[0].id == 1
    assert cs.evses[0].connectivity_state.protocol == "POW"
    assert cs.evses[0].connectivity_state.connectivity_status == "ONLINE"
    assert cs.evses[0].connectivity_state.signal_strength == -68
    assert cs.evses[0].connectivity_state.last_message_at == datetime(
        year=2024,
        month=4,
        day=5,
        hour=18,
        minute=36,
        second=29,
        tzinfo=timezone.utc
    )
    assert cs.evses[0].connectivity_state.connection_started_at == datetime(
        year=2024,
        month=4,
        day=5,
        hour=18,
        minute=26,
        second=26,
        microsecond=819000,
        tzinfo=timezone.utc
    )
    assert cs.evses[0].connectivity_state.connection_quality == 3
    assert cs.evses[0].connectors[0].id == 1
    assert cs.evses[0].connectors[0].door == "A"
    assert cs.evses[0].connectors[0].charging_state == "SUSPENDED_EV"
    assert cs.evses[0].architecture == "arch3"

    print(cs.evses[0].energy_offer_status)

    assert cs.evses[0].energy_offer_status.is_offering_energy is True
    assert cs.evses[0].energy_offer_status.reason == "CHARGE_SCHEDULE"
    assert cs.evses[0].energy_offer_status.until is None
    assert cs.evses[0].energy_offer_status.random_delay is None
    assert cs.evses[0].energy_offer_status.do_not_cache is False


def test_connectivity_state_to_json(connectivity_state_data):
    cs = ConnectivityStatus(connectivity_state_data)
    json_data = cs.to_json()
    assert isinstance(json_data, str)


def test_connectivity_status_properties(connectivity_state_data):
    cs = ConnectivityStatus(connectivity_state_data)
    assert cs.connectivity_status == "ONLINE"
    assert cs.last_message_at == datetime(2024, 4, 5, 18, 36, 29, tzinfo=timezone.utc)
    assert cs.charging_state == "SUSPENDED_EV"
    assert cs.offering_energy is True


def test_connectivity_status_serialisation(connectivity_state_data):
    cs = ConnectivityStatus(connectivity_state_data)
    evse = cs.evses[0]
    expected_evse = connectivity_state_data["evses"][0]
    expected_evse["connectivityState"]["lastMessageAt"] = "2024-04-05T18:36:29+00:00"
    expected_evse["connectivityState"]["connectionStartedAt"] = "2024-04-05T18:26:26.819000+00:00"

    assert cs.dict == {
        "ppid": "PSL-123456",
        "connected_components": ["evses"],
        "evses": [expected_evse],
    }
    assert json.loads(cs.to_json()) == cs.dict
    assert json.loads(evse.to_json()) == expected_evse
    assert json.loads(evse.connectivity_state.to_json()) == expected_evse["connectivityState"]
    assert json.loads(evse.energy_offer_status.to_json()) == expected_evse["energyOfferStatus"]


@pytest.mark.parametrize("name", [
    "connectivity_status", "last_message_at", "charging_state", "offering_energy"
])
def test_connectivity_status_properties_with_none_evse(name):
    cs = ConnectivityStatus({})
    cs.evses = [None]

    assert getattr(cs, name) is None


@pytest.mark.parametrize("name, attribute", [
    ("connectivity_status", "connectivity_state"),
    ("last_message_at", "connectivity_state"),
    ("offering_energy", "energy_offer_status"),
])
def test_connectivity_status_properties_with_missing_component(
    connectivity_state_data, name, attribute
):
    cs = ConnectivityStatus(connectivity_state_data)
    setattr(cs.evses[0], attribute, None)

    assert getattr(cs, name) is None


def test_charging_state_with_none_connector(connectivity_state_data):
    cs = ConnectivityStatus(connectivity_state_data)
    cs.evses[0].connectors = [None]

    assert cs.charging_state is None


def test_connectivity_status_without_evses():
    assert ConnectivityStatus({}).connectivity_status is None


def test_charging_state_without_connectors():
    assert ConnectivityStatus({"evses": [{}]}).charging_state is None


def test_connector_to_json(connectivity_state_data):
    connector = ConnectivityStatus(connectivity_state_data).evses[0].connectors[0]

    assert json.loads(connector.to_json()) == connector.dict


def test_non_list_connected_components_and_non_bool_do_not_cache():
    cs = ConnectivityStatus({
        "connectedComponents": "evses",
        "evses": [{"energyOfferStatus": {"doNotCache": "true"}}],
    })
    assert cs.connected_components == []
    assert cs.evses[0].energy_offer_status.do_not_cache is None
