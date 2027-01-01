import asyncio
from unittest.mock import AsyncMock, Mock, patch
from podpointclient.errors import APIError, ApiConnectionError
import subprocess
import sys

from aioresponses import CallbackResult, aioresponses
import aiohttp
from podpointclient.client import PodPointClient
from typing import List
from podpointclient.pod import Pod, Firmware
from podpointclient.charge import Charge
from podpointclient.charge_override import ChargeOverride
from podpointclient.connectivity_status import ConnectivityStatus, Evse
from podpointclient.schedule import Schedule, ScheduleStatus
from podpointclient.user import User
from podpointclient.errors import ChargeOverrideValidationError
import pytest
from datetime import datetime, timezone
from freezegun import freeze_time
import json
from datetime import timedelta

from podpointclient.endpoints import GOOGLE_BASE_URL, PASSWORD_VERIFY, API_BASE_URL, AUTH, CHARGE_SCHEDULES, CHARGES, FIRMWARE, PODS, SESSIONS, UNITS, USERS, CHARGE_OVERRIDE, MOBILE_API_BASE_URL, CHARGERS, CONNECTIVITY_STATUS

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_credentials_verified():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pods_response = {
            "pods": [
                json.load(f)
            ]
        }
    
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?perpage=1&page=1&timestamp=1640995200.0', payload=pods_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_credentials_verified()
            assert pods is True

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_credentials_verified_returns_false_if_no_pods():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    pods_response = {
        "pods": []
    }
    
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?perpage=1&page=1&timestamp=1640995200.0', payload=pods_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_credentials_verified()
            assert pods is False

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_credentials_verified_returns_false_if_body_unexpected():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    pods_response = { "foo": "bar" }
    
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?perpage=1&page=1&timestamp=1640995200.0', payload=pods_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_credentials_verified()
            assert pods is False

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_pods_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pods_response = {
            "pods": [
                json.load(f)
            ]
        }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=5&page=1&timestamp=1640995200.0', payload=pods_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_get_pods()
            assert 1 == len(pods)
            assert list == type(pods)
            assert Pod == type(pods[0])

@pytest.mark.asyncio
async def test_async_get_pods_response_without_timestamp():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pods_response = {
            "pods": [
                json.load(f)
            ]
        }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=5&page=1', payload=pods_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=False)
            pods = await client.async_get_pods()
            assert 1 == len(pods)
            assert list == type(pods)
            assert Pod == type(pods[0])

@pytest.mark.asyncio
async def test_async_get_all_pods_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pod = json.load(f)
    pods_response = {"pods": [dict(pod, id=number) for number in range(1, 6)]}
    pods_response_2 = {"pods": [dict(pod, id=number) for number in range(6, 11)]}
    pods_response_short = {"pods": [dict(pod, id=number) for number in range(11, 14)]}

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=5&page=1', payload=pods_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=5&page=2', payload=pods_response_2)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=5&page=3', payload=pods_response_short)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=False)
            pods = await client.async_get_all_pods()
            assert 13 == len(pods)
            assert list == type(pods)
            assert Pod == type(pods[0])

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_all_pods_response_with_includes_overridden_and_timestamp():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pod_template = json.load(f)
    pods_response = {
        "pods": [dict(pod_template) for _ in range(5)]
    }
    pods_response_short = {
        "pods": [dict(pod_template) for _ in range(3)]
    }

    for number, pod in enumerate(pods_response["pods"] + pods_response_short["pods"], start=1):
        pod["id"] = number

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=foo,bar&perpage=5&page=1&timestamp=1640995200.0', payload=pods_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=foo,bar&perpage=5&page=2&timestamp=1640995200.0', payload=pods_response_short)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_get_all_pods(includes=["foo", "bar"])
            assert 8 == len(pods)
            assert list == type(pods)
            assert Pod == type(pods[0])
            
@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_all_pods_response_with_includes_empty_and_timestamp():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pod_template = json.load(f)
    pods_response = {
        "pods": [dict(pod_template) for _ in range(5)]
    }
    pods_response_short = {
        "pods": [dict(pod_template) for _ in range(3)]
    }

    for number, pod in enumerate(pods_response["pods"] + pods_response_short["pods"], start=1):
        pod["id"] = number

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?perpage=5&page=1&timestamp=1640995200.0', payload=pods_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?perpage=5&page=2&timestamp=1640995200.0', payload=pods_response_short)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            pods = await client.async_get_all_pods(includes=[])
            assert 8 == len(pods)
            assert list == type(pods)
            assert Pod == type(pods[0])

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_schedules_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pod_data = json.load(f)
    pods_response = {
        "pods": [
            pod_data
        ]
    }
    with open('./tests/fixtures/create_schedules.json') as f:
        schedules_response = json.load(f)

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{PODS}?include=statuses,price,model,unit_connectors,charge_schedules,charge_override&perpage=all&timestamp=1640995200.0', payload=pods_response)
        m.put(f'{API_BASE_URL}{UNITS}/198765{CHARGE_SCHEDULES}?timestamp=1640995200.0', status=201, payload=schedules_response)
        m.put(f'{API_BASE_URL}{UNITS}/198765{CHARGE_SCHEDULES}?timestamp=1640995200.0', status=200, payload=schedules_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            resp = await client.async_set_schedule(True, Pod(data=pod_data))
            assert True == resp

            resp = await client.async_set_schedule(True, Pod(data=pod_data))
            assert False == resp

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_charges_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_charges.json') as f:
        charges_reponse = json.load(f)
    with open('./tests/fixtures/small_charges.json') as f:
        charges_reponse_small = json.load(f)
    with open('./tests/fixtures/small_charges_page_2.json') as f:
        charges_reponse_small_page_2 = json.load(f)
    with open('./tests/fixtures/med_charges.json') as f:
        charges_reponse_med = json.load(f)
    with open('./tests/fixtures/charges_empty.json') as f:
        charges_reponse_empty = json.load(f)

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=all&page=1&timestamp=1640995200.0', payload=charges_reponse)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=5&page=1&timestamp=1640995200.0', payload=charges_reponse_small)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=5&page=2&timestamp=1640995200.0', payload=charges_reponse_small_page_2)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=5&page=42&timestamp=1640995200.0', payload=charges_reponse_empty)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=10&page=1&timestamp=1640995200.0', payload=charges_reponse_med)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            
            # Test that by default we request 5 Charge items
            resp: List[Charge] = await client.async_get_charges()
            assert 5 == len(resp)
            assert Charge == type(resp[0])

            # Test that a request for 10 will result in 10
            resp: List[Charge] = await client.async_get_charges(perpage=10)
            assert 10 == len(resp)

            # Test that a request for all will result in all
            resp: List[Charge] = await client.async_get_charges(perpage="all")
            assert 10 == len(resp)

            # Test that pages work as expected
            resp: List[Charge] = await client.async_get_charges(perpage=5, page=2)
            assert 5 == len(resp)
            assert 6 == resp[0].id

            # Test that requesting a page that is out of bounds returns an empty list
            resp: List[Charge] = await client.async_get_charges(perpage=5, page=42)
            assert 0 == len(resp)

async def test__schedule_data():
    async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            true_data = {
                'data': [
                    {
                        'end_day': 1,
                        'end_time': '00:00:01',
                        'start_day': 1,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 2,
                        'end_time': '00:00:01',
                        'start_day': 2,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 3,
                        'end_time': '00:00:01',
                        'start_day': 3,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 4,
                        'end_time': '00:00:01',
                        'start_day': 4,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 5,
                        'end_time': '00:00:01',
                        'start_day': 5,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 6,
                        'end_time': '00:00:01',
                        'start_day': 6,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                    {
                        'end_day': 7,
                        'end_time': '00:00:01',
                        'start_day': 7,
                        'start_time': '00:00:00',
                        'status': {'is_active': True}
                    },
                ]
            }
            false_data = {
                'data': [
                    {
                        'end_day': 1,
                        'end_time': '00:00:01',
                        'start_day': 1,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 2,
                        'end_time': '00:00:01',
                        'start_day': 2,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 3,
                        'end_time': '00:00:01',
                        'start_day': 3,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 4,
                        'end_time': '00:00:01',
                        'start_day': 4,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 5,
                        'end_time': '00:00:01',
                        'start_day': 5,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 6,
                        'end_time': '00:00:01',
                        'start_day': 6,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                    {
                        'end_day': 7,
                        'end_time': '00:00:01',
                        'start_day': 7,
                        'start_time': '00:00:00',
                        'status': {'is_active': False}
                    },
                ]
            }
            assert client._schedule_data(True) == true_data
            assert client._schedule_data(False) == false_data

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_firmware():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_pod.json') as f:
        pod_data = json.load(f)
    with open('./tests/fixtures/complete_firmware.json') as f:
        firmware_response = json.load(f)

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{UNITS}/198765{FIRMWARE}?timestamp=1640995200.0', payload=firmware_response)
        m.get(f'{API_BASE_URL}{UNITS}/198765{FIRMWARE}', payload=firmware_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            resp = await client.async_get_firmware(pod=Pod(data=pod_data))
            assert 1 == len(resp)
            assert isinstance(resp[0], Firmware) is True

            firmware = resp[0]
            assert firmware.serial_number == '123456789'
            assert firmware.version_info.manifest_id == 'A30P-3.1.22-00001'
            assert firmware.update_status.is_update_available == False

            assert firmware.firmware_version == 'A30P-3.1.22-00001'
            assert firmware.update_available == False

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_user():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/complete_user.json') as f:
        user_data = json.load(f)
    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{AUTH}?include=account,vehicle,vehicle.make,unit.pod.unit_connectors,unit.pod.statuses,unit.pod.model,unit.pod.charge_schedules,unit.pod.charge_override&timestamp=1640995200.0', payload=user_data)
        m.get(f'{API_BASE_URL}{AUTH}?include=account,vehicle,vehicle.make,unit.pod.unit_connectors,unit.pod.statuses,unit.pod.model,unit.pod.charge_schedules,unit.pod.charge_override', payload=user_data)
        m.get(f'{API_BASE_URL}{AUTH}?include=account', payload=user_data)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            user = await client.async_get_user()
            assert isinstance(user, User) is True

            assert user.id == 123456


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_all_charges_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    with open('./tests/fixtures/large_charges.json') as f:
        charges_reponse_large = json.load(f)
    with open('./tests/fixtures/small_charges_page_2.json') as f:
        charges_reponse_small_page_2 = json.load(f)
    charges_reponse_small_page_2['meta'] = dict(charges_reponse_large['meta'])

    for number, charge in enumerate(
        charges_reponse_large["charges"] + charges_reponse_small_page_2["charges"], start=1
    ):
        charge["id"] = number

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=50&page=1&timestamp=1640995200.0', payload=charges_reponse_large)
        m.get(f'{API_BASE_URL}{USERS}/1234{CHARGES}?perpage=50&page=2&timestamp=1640995200.0', payload=charges_reponse_small_page_2)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True, http_debug=True)
            
            # Test that by default we request 5 Charge items
            resp: List[Charge] = await client.async_get_all_charges()
            assert 55 == len(resp)
            assert Charge == type(resp[0])

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_charge_override_with_an_empty_response_meaning_smart_mode():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', body="", status=204)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_get_charge_override(pod=Pod(data={"unit_id": 1234}))
            assert override is None

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_charge_override_with_a_manual_mode_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {
        "ppid": "PSL-123456",
        "requested_at": "2021-12-31T16:22:34.000Z",
        "received_at": "2021-12-31T16:22:43.000Z",
        "ends_at": None
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_get_charge_override(pod=Pod(data={"unit_id": 1234}))
            assert override is not None
            assert ChargeOverride == type(override)
            assert override.active is False
            assert override.remaining_time is None

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_charge_override_with_a_charge_override_time_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {
        "ppid": "PSL-123456",
        "requested_at": "2021-12-31T16:22:34.000Z",
        "received_at": "2021-12-31T16:22:43.000Z",
        "ends_at": "2022-01-01T03:00:00.000Z"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_get_charge_override(pod=Pod(data={"unit_id": 1234}))
            assert override is not None
            assert ChargeOverride == type(override)
            assert override.active is True
            assert override.remaining_time == timedelta(hours=3)

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_override_with_a_time_set():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {
        "ppid": "PSL-123456",
        "requested_at": "2022-01-01T00:00:00.000Z",
        "received_at": "2022-01-01T00:00:00.000Z",
        "ends_at": "2022-01-01T03:02:01.000Z"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.put(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=201, payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_override(pod=Pod(data={"unit_id": 1234}), hours=3, minutes=2, seconds=1)
            assert override is not None
            assert ChargeOverride == type(override)
            assert override.active is True
            assert override.remaining_time == timedelta(hours=3, minutes=2, seconds=1)

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_override_with_an_invalid_time_set():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {
        "ppid": "PSL-123456",
        "requested_at": "2022-01-01T00:00:00.000Z",
        "received_at": "2022-01-01T00:00:00.000Z",
        "ends_at": "2022-01-01T03:02:01.000Z"
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.put(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=201, payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)

            with pytest.raises(ChargeOverrideValidationError):
                await client.async_set_charge_override(pod=Pod(data={"unit_id": 1234}), hours=-3, minutes=0, seconds="a")


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_delete_charge_override_with_a_204_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.delete(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=204)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)

            response = await client.async_delete_charge_override(pod=Pod(data={"unit_id": 1234}))
            assert response is True


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_delete_charge_override_with_non_204_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.delete(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=201)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)

            response = await client.async_delete_charge_override(pod=Pod(data={"unit_id": 1234}))
            assert response is False


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_get_connectivity_status():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    connectivity_status_response = {
        "ppid": "PSL-123456",
        "evses": [
            {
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
            }
        ],
        "connectedComponents": ["evse"]
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.get(f'{MOBILE_API_BASE_URL}{CHARGERS}/PSL-123456{CONNECTIVITY_STATUS}?timestamp=1640995200.0', payload=connectivity_status_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)

            connectivity_status_response = await client.async_get_connectivity_status(pod=Pod(data={"ppid": "PSL-123456"}))

            assert connectivity_status_response is not None
            assert ConnectivityStatus == type(connectivity_status_response)
            assert connectivity_status_response.ppid == "PSL-123456"
            assert connectivity_status_response.connected_components == ["evse"]
            assert len(connectivity_status_response.evses) == 1
            assert Evse == type(connectivity_status_response.evses[0])
            assert connectivity_status_response.evses[0].id == 1
            assert connectivity_status_response.evses[0].connectivity_state.protocol == "POW"
            assert connectivity_status_response.evses[0].connectivity_state.connectivity_status == "ONLINE"
            assert connectivity_status_response.evses[0].connectivity_state.signal_strength == -68
            assert connectivity_status_response.evses[0].connectivity_state.last_message_at == datetime(
                year=2024,
                month=4,
                day=5,
                hour=18,
                minute=36,
                second=29,
                tzinfo=timezone.utc
            )
            assert connectivity_status_response.evses[0].connectivity_state.connection_started_at == datetime(
                year=2024,
                month=4,
                day=5,
                hour=18,
                minute=26,
                second=26,
                microsecond=819000,
                tzinfo=timezone.utc
            )
            assert connectivity_status_response.evses[0].connectivity_state.connection_quality == 3
            assert connectivity_status_response.evses[0].connectors[0].id == 1
            assert connectivity_status_response.evses[0].connectors[0].door == "A"
            assert connectivity_status_response.evses[0].connectors[0].charging_state == "SUSPENDED_EV"
            assert connectivity_status_response.evses[0].architecture == "arch3"
            assert connectivity_status_response.evses[0].energy_offer_status.is_offering_energy is True
            assert connectivity_status_response.evses[0].energy_offer_status.reason == "CHARGE_SCHEDULE"
            assert connectivity_status_response.evses[0].energy_offer_status.until is None
            assert connectivity_status_response.evses[0].energy_offer_status.random_delay is None
            assert connectivity_status_response.evses[0].energy_offer_status.do_not_cache == False


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_mode_manual_with_expected_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {
        "ppid": "PSL-123456",
        "requested_at": "2022-01-01T00:00:00.000Z",
        "received_at": "2022-01-01T00:00:00.000Z",
        "ends_at": None
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.put(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=201, payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_mode_manual(pod=Pod(data={"ppid": "PSL-123456", "unit_id": 1234}))
            assert override == True

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_mode_manual_with_unexpected_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }
    override_response = {}

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.put(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=201, payload=override_response)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_mode_manual(pod=Pod(data={"ppid": "PSL-123456", "unit_id": 1234}))
            assert override == False


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_mode_manual_with_null_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.put(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=200, body="null", content_type="application/json")

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_mode_manual(pod=Pod(data={"ppid": "PSL-123456", "unit_id": 1234}))
            assert override is False


@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_mode_smart_with_204_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.delete(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=204)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_mode_smart(pod=Pod(data={"unit_id": 1234}))
            assert override is True

@pytest.mark.asyncio
@freeze_time("Jan 1st, 2022")
async def test_async_set_charge_mode_smart_with_unexpected_response():
    auth_response = {
        "idToken": "1234",
        "expiresIn": "1234",
        "refreshToken": "1234"
    }
    session_response = {
        "sessions": {
            "id": "1234",
            "user_id": "1234"
        }
    }

    with aioresponses() as m:
        m.post(f'{GOOGLE_BASE_URL}{PASSWORD_VERIFY}', payload=auth_response)
        m.post(f'{API_BASE_URL}{SESSIONS}', payload=session_response)
        m.delete(f'{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}?timestamp=1640995200.0', status=200)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session, include_timestamp=True)
            override = await client.async_set_charge_mode_smart(pod=Pod(data={"unit_id": 1234}))
            assert override is False


@pytest.mark.parametrize("schedules,expected", [
    ([{"start_time": "01:00:00", "end_time": "05:00:00"}], ("01:00:00", "05:00:00")),
    ([{"start_time": None, "end_time": None}], ("00:00:00", "00:00:01")),
    ([], ("00:00:00", "00:00:01")),
])
async def test_schedule_data_keeps_existing_times(schedules, expected):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        data = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": schedules}))["data"]

    assert len(data) == 7
    assert {(d["start_time"], d["end_time"]) for d in data} == {expected}


async def test_client_creates_a_session_when_none_is_given():
    client = PodPointClient(username="1233", password="1234")
    assert client._session is None
    async with client:
        session = client._session
        assert isinstance(session, aiohttp.ClientSession)
        assert session.closed is False
    assert session.closed is True
    assert client._session is None


def test_client_can_be_instantiated_without_running_event_loop():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from podpointclient.client import PodPointClient; "
            "c = PodPointClient('a@b.com', 'pw'); "
            "assert c._session is None",
        ],
        check=True,
    )


def test_client_module_imports_without_an_event_loop():
    subprocess.run([sys.executable, "-c", "import podpointclient.client"], check=True)


async def test_schedule_data_keeps_overnight_windows():
    schedule = {"start_day": 1, "end_day": 2, "start_time": "23:30:00", "end_time": "05:30:00"}
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        data = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": [schedule]}))["data"]

    assert [d["end_day"] for d in data] == [2, 3, 4, 5, 6, 7, 1]


@pytest.mark.parametrize("perpage", ["all", "5"])
@pytest.mark.parametrize("method", ["pods", "charges"])
async def test_get_all_accepts_a_string_perpage(method, perpage):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)

        item = Mock(id=1)
        page = AsyncMock(return_value=([item], 1, None, False))
        with patch.object(client, f"_async_get_{method}_page", page) as get:
            assert await getattr(client, f"async_get_all_{method}")(perpage=perpage) == [item]
            assert get.await_count == 1


@pytest.mark.parametrize("kwargs, error", [
    ({"body": "<html>", "content_type": "text/html"}, APIError),
    ({"body": "{", "content_type": "application/json"}, APIError),
    ({"body": "[1]", "content_type": "application/json"}, APIError),
])
async def test_unreadable_response_raises_api_error(kwargs, error):
    with aioresponses() as m:
        m.get("https://example.com", **kwargs)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="1233", password="1234", session=session)
            response = await session.get("https://example.com")

            with pytest.raises(error) as exc_info:
                await client._handle_json_response(response=response)

            assert exc_info.value.status == 200


@pytest.mark.parametrize("perpage", [0, -1, True, False])
async def test_page_size_rejects_non_positive_and_bool(perpage):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with pytest.raises(ValueError):
            client._page_size(perpage)


@pytest.mark.parametrize("method_name,kwargs,expected", [
    ("async_get_charge_override", {"pod": Pod(data={"unit_id": 1})}, None),
    ("async_get_charger_charge_overrides", {"pod": Pod(data={"ppid": "PSL-1"})}, None),
    ("async_get_manual_schedules", {"pod": Pod(data={"ppid": "PSL-1"})}, []),
])
async def test_204_responses_are_released(method_name, kwargs, expected):
    response = Mock(status=204)
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client.auth, "async_update_access_token", AsyncMock()), \
                patch.object(client, "_request", AsyncMock(return_value=response)):
            result = await getattr(client, method_name)(**kwargs)

    assert result == expected
    response.release.assert_called_once_with()


async def test_manual_schedules_string_false_and_none_camel_case_fallback():
    pod = Pod(data={"ppid": "PSL-123456"})
    payload = {
        "data": [
            {
                "uid": "s1",
                "startDay": None,
                "start_day": 1,
                "startTime": None,
                "start_time": "00:00:00",
                "endDay": None,
                "end_day": 1,
                "endTime": None,
                "end_time": "05:00:00",
                "status": {"isActive": "false"},
            },
            {
                "uid": "s2",
                "startDay": 2,
                "startTime": "01:00:00",
                "endDay": 2,
                "endTime": "02:00:00",
                "status": {"isActive": None, "is_active": True},
            },
        ]
    }
    with aioresponses() as m:
        m.get(
            f"{MOBILE_API_BASE_URL}{CHARGERS}/PSL-123456/manual-schedules",
            payload=payload,
        )
        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                schedules = await client.async_get_manual_schedules(pod)

    assert len(schedules) == 2
    assert (schedules[0].start_day, schedules[0].start_time, schedules[0].end_day, schedules[0].end_time) == (
        1, "00:00:00", 1, "05:00:00"
    )
    assert schedules[0].status.is_active is False
    assert schedules[1].status.is_active is True


async def test_response_connection_lost_raises_connection_error():
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        response = AsyncMock()
        response.close = Mock()
        response.release = Mock()
        response.json.side_effect = aiohttp.ClientPayloadError()

        with pytest.raises(ApiConnectionError):
            await client._handle_json_response(response=response)


async def test_closing_the_client_closes_its_own_session():
    async with PodPointClient(username="1233", password="1234") as client:
        session = client._session
        assert session is not None
        assert session.closed is False

    assert session.closed is True
    assert client._session is None
    assert client.auth._session is None
    assert client.api_wrapper._session is None


async def test_closing_the_client_leaves_a_given_session_open():
    async with aiohttp.ClientSession() as session:
        async with PodPointClient(username="1233", password="1234", session=session):
            pass

        assert session.closed is False


async def test_set_charge_mode_manual_with_an_empty_response_is_false():
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)

        with patch.object(client.auth, "async_update_access_token", AsyncMock()):
            with patch.object(client, "_async_set_charge_mode", AsyncMock(return_value=None)):
                assert await client.async_set_charge_mode_manual(pod=Pod(data={})) is False


@pytest.mark.parametrize("failure", [aiohttp.ClientPayloadError(), asyncio.TimeoutError()])
async def test_set_schedule_with_an_unreadable_non_201_body_returns_false(failure):
    response = AsyncMock(status=200)
    response.close = Mock()
    response.release = Mock()
    response.text.side_effect = failure

    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client.auth, "async_update_access_token"), \
                patch.object(client.api_wrapper, "put", return_value=response), \
                patch.object(client, "_schedule_data", return_value={}):
            assert await client.async_set_schedule(True, Mock(unit_id=1)) is False


async def test_set_charge_mode_manual_falls_back_to_pod_home_charge_overrides_on_403():
    pod = Pod(data={"unit_id": 198765, "ppid": "PSL-123456"})
    with aioresponses() as m:
        m.put(
            "https://mobile-api.pod-point.com/api3/v5/units/198765/charge-override",
            status=403,
            payload={},
        )
        m.post(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
            payload=[
                {
                    "id": "ovr-1",
                    "requestedAt": "2026-12-23T00:35:00Z",
                    "receivedAt": "2026-12-23T00:35:01Z",
                    "endAt": None,
                    "chargingStation": {"ppid": "PSL-123456"},
                }
            ],
        )

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                assert await client.async_set_charge_mode_manual(pod=pod) is True


async def test_set_charge_mode_manual_falls_back_to_delegated_controls_when_override_rejected():
    pod = Pod(data={"unit_id": 198765, "ppid": "PSL-123456"})
    with aioresponses() as m:
        m.put(
            "https://mobile-api.pod-point.com/api3/v5/units/198765/charge-override",
            status=403,
            payload={},
        )
        m.post(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=403,
            payload={},
        )
        m.patch(
            "https://mobile-api.pod-point.com/smart-charging/delegated-controls/PSL-123456",
            status=204,
        )

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                assert await client.async_set_charge_mode_manual(pod=pod) is True


async def test_set_charge_mode_smart_falls_back_to_pod_home_on_403():
    pod = Pod(data={"unit_id": 198765, "ppid": "PSL-123456"})
    with aioresponses() as m:
        m.delete(
            "https://mobile-api.pod-point.com/api3/v5/units/198765/charge-override",
            status=403,
            payload={},
        )
        m.delete(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=404,
            payload={},
        )
        m.patch(
            "https://mobile-api.pod-point.com/smart-charging/delegated-controls/PSL-123456",
            status=204,
        )

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                assert await client.async_set_charge_mode_smart(pod=pod) is True


async def test_set_and_delete_charge_override_fall_back_to_pod_home_on_403():
    pod = Pod(data={"unit_id": 198765, "ppid": "PSL-123456"})
    with aioresponses() as m:
        m.put(
            "https://mobile-api.pod-point.com/api3/v5/units/198765/charge-override",
            status=403,
            payload={},
        )
        m.post(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
            payload=[
                {
                    "id": "ovr-2",
                    "requestedAt": "2026-12-23T00:35:00Z",
                    "receivedAt": "2026-12-23T00:35:01Z",
                    "endAt": "2026-12-23T01:35:00Z",
                    "chargingStation": {"ppid": "PSL-123456"},
                }
            ],
        )
        m.delete(
            "https://mobile-api.pod-point.com/api3/v5/units/198765/charge-override",
            status=403,
            payload={},
        )
        m.delete(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
        )

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                override = await client.async_set_charge_override(pod=pod, hours=1)
                assert override is not None
                assert override.ppid == "PSL-123456"
                assert override.ends_at is not None
                assert await client.async_delete_charge_override(pod=pod) is True


async def test_pod_home_smart_charging_overrides_and_manual_schedules():
    pod = Pod(data={"unit_id": 198765, "ppid": "PSL-123456"})
    with aioresponses() as m:
        m.get(
            "https://mobile-api.pod-point.com/smart-charging/delegated-controls/PSL-123456",
            status=200,
            payload={"status": "INACTIVE"},
        )
        m.get(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
            payload=[
                {
                    "id": "ovr-old",
                    "requestedAt": "2026-12-22T10:00:00Z",
                    "receivedAt": "2026-12-22T10:00:01Z",
                    "endAt": None,
                    "deletedAt": "2026-12-22T11:00:00Z",
                    "chargingStation": {"ppid": "PSL-123456"},
                },
                {
                    "id": "ovr-active",
                    "requestedAt": "2026-12-23T00:55:00Z",
                    "receivedAt": "2026-12-23T00:55:01Z",
                    "endAt": None,
                    "chargingStation": {"ppid": "PSL-123456"},
                },
            ],
        )
        m.get(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/manual-schedules",
            status=200,
            payload={
                "data": [
                    {
                        "uid": "sched-1",
                        "startDay": 1,
                        "startTime": "00:30:00",
                        "endDay": 1,
                        "endTime": "04:30:00",
                        "status": {"isActive": True},
                    }
                ]
            },
        )
        m.post(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
            payload=[
                {
                    "id": "ovr-new",
                    "requestedAt": "2026-12-23T00:56:00Z",
                    "receivedAt": "2026-12-23T00:56:01Z",
                    "endAt": None,
                    "chargingStation": {"ppid": "PSL-123456"},
                }
            ],
        )
        m.delete(
            "https://mobile-api.pod-point.com/chargers/PSL-123456/charge-overrides",
            status=200,
        )

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                assert await client.async_get_smart_charging_status(pod) == "INACTIVE"
                override = await client.async_get_charger_charge_overrides(pod)
                assert override is not None
                assert override.ends_at is None
                schedules = await client.async_get_manual_schedules(pod)
                assert len(schedules) == 1
                assert schedules[0].start_time == "00:30:00"
                assert schedules[0].is_active is True
                assert await client.async_set_basic_charge_mode_always_on(pod) is True
                assert await client.async_set_basic_charge_mode_scheduled(pod) is True


def week():
    return [
        {"start_day": day, "end_day": day % 7 + 1 if day > 5 else day,
         "start_time": f"0{day}:00:00", "end_time": f"1{day}:00:00",
         "uid": str(day), "status": {"is_active": day % 2 == 0}}
        for day in range(1, 8)
    ]


@pytest.mark.parametrize("enabled", [True, False])
async def test_schedule_data_keeps_each_days_times(enabled):
    expected = [
        {key: value for key, value in day.items() if key != "uid"}
        | {"status": {"is_active": enabled}}
        for day in week()
    ]
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        pod = Pod(data={"charge_schedules": week()[::-1]})
        assert client._schedule_data(enabled=enabled, pod=pod) == {"data": expected}


@pytest.mark.parametrize("schedules", [
    week()[:6],
    week() + week()[:1],
    week()[:6] + week()[:1],
    week()[:6] + [dict(week()[6], end_time=None)],
])
async def test_schedule_data_copies_the_first_day_of_an_incomplete_week(schedules):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        data = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": schedules}))

    assert {(d["start_time"], d["end_time"]) for d in data["data"]} == {("01:00:00", "11:00:00")}
    assert [d["end_day"] for d in data["data"]] == [1, 2, 3, 4, 5, 6, 7]


async def test_schedule_data_coerces_string_days():
    schedule = {"start_day": "1", "end_day": "2", "start_time": "23:30:00", "end_time": "05:30:00"}
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        data = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": [schedule]}))["data"]

    assert [d["end_day"] for d in data] == [2, 3, 4, 5, 6, 7, 1]

    full_week = [
        {
            "start_day": str(day),
            "end_day": str(day),
            "start_time": f"0{day}:00:00",
            "end_time": f"1{day}:00:00",
            "status": {"is_active": False},
        }
        for day in range(1, 8)
    ]
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        weekly = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": full_week}))["data"]

    assert [d["start_day"] for d in weekly] == [1, 2, 3, 4, 5, 6, 7]
    assert [d["end_day"] for d in weekly] == [1, 2, 3, 4, 5, 6, 7]

    bad_schedule = {"start_day": "invalid", "end_day": "9", "start_time": "01:00:00", "end_time": "02:00:00"}
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="1233", password="1234", session=session)
        bad_data = client._schedule_data(enabled=True, pod=Pod(data={"charge_schedules": [bad_schedule]}))["data"]

    assert [d["end_day"] for d in bad_data] == [1, 2, 3, 4, 5, 6, 7]


async def test_200_write_response_with_unexpected_list_raises_api_error_with_status():
    pod = Pod(data={"ppid": "PSL-123456", "unit_id": 1234})
    with aioresponses() as m:
        m.put(
            f"{API_BASE_URL}{UNITS}/1234{CHARGE_OVERRIDE}",
            status=200,
            payload=[{"unexpected": "list"}],
        )
        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                with pytest.raises(APIError) as exc_info:
                    await client._async_set_charge_mode(pod, {"requested_at": "2026-01-01T00:00:00Z"})

    assert exc_info.value.status == 200


@pytest.mark.parametrize("perpage", [0, -1, True, False])
async def test_page_size_rejects_non_positive_and_bool(perpage):
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with pytest.raises(ValueError):
            client._page_size(perpage)


@pytest.mark.parametrize("method_name,kwargs,expected", [
    ("async_get_charge_override", {"pod": Pod(data={"unit_id": 1})}, None),
    ("async_get_charger_charge_overrides", {"pod": Pod(data={"ppid": "PSL-1"})}, None),
    ("async_get_manual_schedules", {"pod": Pod(data={"ppid": "PSL-1"})}, []),
])
async def test_204_responses_are_released(method_name, kwargs, expected):
    response = Mock(status=204)
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client.auth, "async_update_access_token", AsyncMock()), \
                patch.object(client, "_request", AsyncMock(return_value=response)):
            result = await getattr(client, method_name)(**kwargs)

    assert result == expected
    response.release.assert_called_once_with()


async def test_manual_schedules_string_false_and_none_camel_case_fallback():
    pod = Pod(data={"ppid": "PSL-123456"})
    payload = {
        "data": [
            {
                "uid": "s1",
                "startDay": None,
                "start_day": 1,
                "startTime": None,
                "start_time": "00:00:00",
                "endDay": None,
                "end_day": 1,
                "endTime": None,
                "end_time": "05:00:00",
                "status": {"isActive": "false"},
            },
            {
                "uid": "s2",
                "startDay": 2,
                "startTime": "01:00:00",
                "endDay": 2,
                "endTime": "02:00:00",
                "status": {"isActive": None, "is_active": True},
            },
        ]
    }
    with aioresponses() as m:
        m.get(
            f"{MOBILE_API_BASE_URL}{CHARGERS}/PSL-123456/manual-schedules",
            payload=payload,
        )
        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                schedules = await client.async_get_manual_schedules(pod)

    assert len(schedules) == 2
    assert (schedules[0].start_day, schedules[0].start_time, schedules[0].end_day, schedules[0].end_time) == (
        1, "00:00:00", 1, "05:00:00"
    )
    assert schedules[0].status.is_active is False
    assert schedules[1].status.is_active is True


async def test_async_set_schedules_sends_explicit_body_and_returns_true_on_201():
    pod = Pod(data={"unit_id": 198765})
    schedules = [
        Schedule(
            start_day=1,
            start_time="23:30:00",
            end_day=2,
            end_time="05:30:00",
            status=ScheduleStatus(is_active=True),
            uid="existing-uid-1",
        ),
        Schedule(
            start_day="3",  # type: ignore[arg-type]
            start_time="08:00:00",
            end_day=None,
            end_time="10:00:00",
            status=ScheduleStatus(is_active=False),
            uid="existing-uid-2",
        ),
    ]
    captured: list[tuple[str, dict[str, object]]] = []
    expected_url = f"{API_BASE_URL}{UNITS}/198765{CHARGE_SCHEDULES}"

    def _capture_put(url, **kwargs):
        captured.append((str(url), kwargs["json"]))
        return CallbackResult(status=201, payload={"data": []})

    with aioresponses() as m:
        m.put(expected_url, callback=_capture_put)

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                result = await client.async_set_schedules(pod=pod, schedules=schedules)

    assert result is True
    assert len(captured) == 1
    assert captured[0][0] == expected_url
    assert captured[0][1] == {
        "data": [
            {
                "start_day": 1,
                "start_time": "23:30:00",
                "end_day": 2,
                "end_time": "05:30:00",
                "status": {"is_active": True},
            },
            {
                "start_day": 3,
                "start_time": "08:00:00",
                "end_day": 3,
                "end_time": "10:00:00",
                "status": {"is_active": False},
            },
        ]
    }


async def test_async_set_schedules_returns_false_on_non_201():
    pod = Pod(data={"unit_id": 198765})
    schedules = [
        Schedule(
            start_day=1,
            start_time="00:00:00",
            end_day=1,
            end_time="05:00:00",
            status=ScheduleStatus(is_active=True),
        )
    ]

    with aioresponses() as m:
        m.put(f"{API_BASE_URL}{UNITS}/198765{CHARGE_SCHEDULES}", status=200, payload={})

        async with aiohttp.ClientSession() as session:
            client = PodPointClient(username="user", password="password", session=session)
            with patch.object(client.auth, "async_update_access_token", AsyncMock()):
                assert await client.async_set_schedules(pod=pod, schedules=schedules) is False

    response_400 = AsyncMock(status=400)
    response_400.text = AsyncMock(return_value="bad request")
    response_400.close = Mock()
    response_400.release = Mock()
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client.auth, "async_update_access_token", AsyncMock()), \
                patch.object(client, "_request", AsyncMock(return_value=response_400)):
            assert await client.async_set_schedules(pod=pod, schedules=schedules) is False


@pytest.mark.parametrize(
    "schedules",
    [
        [],
        [
            Schedule(
                start_day=0,
                start_time="00:00:00",
                end_day=1,
                end_time="05:00:00",
                status=ScheduleStatus(is_active=True),
            )
        ],
        [
            Schedule(
                start_day="invalid",  # type: ignore[arg-type]
                start_time="00:00:00",
                end_day=1,
                end_time="05:00:00",
                status=ScheduleStatus(is_active=True),
            )
        ],
        [
            Schedule(
                start_day=1,
                start_time="00:00:00",
                end_day=8,
                end_time="05:00:00",
                status=ScheduleStatus(is_active=True),
            )
        ],
        [
            Schedule(
                start_day=1,
                start_time=None,
                end_day=1,
                end_time="05:00:00",
                status=ScheduleStatus(is_active=True),
            )
        ],
        [
            Schedule(
                start_day=1,
                start_time="   ",
                end_day=1,
                end_time="05:00:00",
                status=ScheduleStatus(is_active=True),
            )
        ],
        [
            Schedule(
                start_day=1,
                start_time="00:00:00",
                end_day=1,
                end_time="",
                status=ScheduleStatus(is_active=True),
            )
        ],
    ],
)
async def test_async_set_schedules_rejects_invalid_schedules_without_network(schedules):
    pod = Pod(data={"unit_id": 198765})
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client, "_signing_in", AsyncMock()) as signing_in, \
                patch.object(client, "_request", AsyncMock()) as request:
            with pytest.raises(ValueError):
                await client.async_set_schedules(pod=pod, schedules=schedules)

    signing_in.assert_not_called()
    request.assert_not_called()
