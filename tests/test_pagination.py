"""Tests for reading every page of pods and charges"""
from unittest.mock import AsyncMock, patch

import aiohttp
from aioresponses import aioresponses
import pytest

from podpointclient.client import PodPointClient
from podpointclient.errors import APIError

BASE = "https://mobile-api.pod-point.com/api3/v5/users/1234"


@pytest.fixture(name="client")
async def client_fixture():
    async with aiohttp.ClientSession() as session:
        client = PodPointClient(username="user", password="password", session=session)
        with patch.object(client.auth, "async_update_access_token", AsyncMock()), \
                patch.object(type(client.auth), "user_id", "1234"):
            yield client


def url(kind, page):
    include = ""
    if kind == "pods":
        include = "include=statuses,price,model,unit_connectors,charge_schedules,charge_override&"
    return f"{BASE}/{kind}?{include}perpage=2&page={page}"


def body(kind, ids, page_count=None):
    payload = {kind: [None if number is None else {"id": number} for number in ids]}
    if page_count is not None:
        payload["meta"] = {"pagination": {"page_count": page_count}}
    return payload


async def get_all(client, kind, pages):
    """Read every page, checking that exactly the given pages are requested"""
    with aioresponses() as m:
        for number, payload in enumerate(pages, start=1):
            m.get(url(kind, number), payload=payload)
        items = await getattr(client, f"async_get_all_{kind}")(perpage=2)
        assert sum(len(calls) for calls in m.requests.values()) == len(pages)
    return [item.id for item in items]


@pytest.mark.parametrize("kind", ["pods", "charges"])
@pytest.mark.parametrize("pages,expected", [
    # page_count decides, even if a page is short or full
    ([([1], 2), ([2, 3], 2)], [1, 2, 3]),
    ([([1, 2], 1)], [1, 2]),
    # Without it, null entries still count towards a full page
    ([([1, None], None), ([2], None)], [1, 2]),
    ([([None, None], 2), ([1], 2)], [1]),
    # Repeats are dropped, keeping the first and the order
    ([([3, 1], None), ([1, 2], None), ([], None)], [3, 1, 2]),
    # A server which ignores `page`
    ([([1, 2], None), ([1, 2], None)], [1, 2]),
    ([([1, 2], 3), ([1, 2], 3), ([1, 2], 3)], [1, 2]),
    # With page_count, a page of repeats does not end the list
    ([([3], 4), ([3], 4), ([2], 4), ([1], 4)], [3, 2, 1]),
    # An empty page ends the list, whatever page_count says
    ([([1, 2], 50), ([], 50)], [1, 2]),
])
async def test_get_all_pages(client, kind, pages, expected):
    payloads = [body(kind, ids, page_count) for ids, page_count in pages]
    assert await get_all(client, kind, payloads) == expected


async def test_items_without_an_id_are_kept(client):
    pages = [{"charges": [{}, {}], "meta": {"pagination": {"page_count": 2}}},
             {"charges": [{}]}]
    assert await get_all(client, "charges", pages) == [None, None, None]


async def test_items_without_an_id_cannot_loop_forever(client):
    assert await get_all(client, "charges", [{"charges": [{}, {}]}]) == [None, None]


@pytest.mark.parametrize("kind", ["pods", "charges"])
@pytest.mark.parametrize("second_page", [
    {"status": 500}, {"status": 404}, {"payload": {}}, {"payload": None, "body": "null"}
])
async def test_a_failed_later_page_is_not_a_partial_list(client, kind, second_page):
    with aioresponses() as m:
        m.get(url(kind, 1), payload=body(kind, [1, 2], 2))
        m.get(url(kind, 2), **second_page)
        with pytest.raises(APIError):
            await getattr(client, f"async_get_all_{kind}")(perpage=2)


@pytest.mark.parametrize("kind", ["pods", "charges"])
async def test_single_page_methods_return_lists(client, kind):
    with aioresponses() as m:
        m.get(url(kind, 1), payload=body(kind, [1, None], 3))
        items = await getattr(client, f"async_get_{kind}")(perpage=2)
    assert [item.id for item in items] == [1]


@pytest.mark.parametrize("unreadable_page", [1, 2])
async def test_one_unreadable_charge_alone_on_a_page(client, unreadable_page):
    """Stopping there would return part of the history as if it were all of it"""
    pages = [body("charges", [1, 2], 3), body("charges", [3, 4], 3),
             body("charges", [5], 3)]
    pages[unreadable_page - 1]["charges"] = [{"id": 9, "location": "x"}, {"pod": 5}]
    pages[2]["charges"] = [{"pod": 5}]

    expected = [3, 4] if unreadable_page == 1 else [1, 2]
    assert await get_all(client, "charges", pages) == expected


async def test_unreadable_page_without_page_count_stops_immediately(client):
    fetch = AsyncMock(return_value=([], 50, None, True))
    with pytest.raises(APIError, match="Unable to read any"):
        await client._async_get_all(fetch, page_size=50)
    assert fetch.await_count == 1


async def test_unreadable_later_page_without_page_count_raises_api_error(client):
    pages = [body("charges", [1, 2]), {"charges": [{"pod": 5}, {"pod": 6}]}]
    with aioresponses() as m:
        m.get(url("charges", 1), payload=pages[0])
        m.get(url("charges", 2), payload=pages[1])
        with pytest.raises(APIError, match="Unable to read any result on a page"):
            await client.async_get_all_charges(perpage=2)


async def test_null_later_page_without_page_count_raises_api_error(client):
    """Rather than returning only the pages before it"""
    pages = [body("charges", [1, 2]), body("charges", [None, None]), body("charges", [3])]
    with pytest.raises(APIError, match="Unable to read any result on a page"):
        await get_all(client, "charges", pages)


async def test_unreadable_last_page_without_page_count_is_skipped(client):
    """It is not full, so nothing can follow it"""
    pages = [body("charges", [1, 2]), {"charges": [{"pod": 5}]}]
    assert await get_all(client, "charges", pages) == [1, 2]


async def test_all_null_page_without_page_count_is_not_an_empty_list(client):
    with pytest.raises(APIError, match="Unable to read any result on a page"):
        await get_all(client, "charges", [body("charges", [None, None])])


@pytest.mark.parametrize("unread", [None, {"id": 9, "location": "x"}])
async def test_a_repeat_beside_an_unread_result_does_not_end_the_list(client, unread):
    pages = [body("charges", [1, 2]), {"charges": [{"id": 2}, unread]}, body("charges", [3])]
    assert await get_all(client, "charges", pages) == [1, 2, 3]


async def test_ignored_page_with_an_unread_result_stops(client):
    page = body("charges", [1, None])
    assert await get_all(client, "charges", [page, page]) == [1]


async def test_cycling_pages_with_unread_results_stop(client):
    one, two = body("charges", [1, None]), body("charges", [2, None])
    assert await get_all(client, "charges", [one, two, one]) == [1, 2]


async def test_page_count_of_zero_is_not_believed(client):
    pages = [body("charges", [1, 2], 0), body("charges", [3], 0)]
    assert await get_all(client, "charges", pages) == [1, 2, 3]


@pytest.mark.parametrize("bad_id", [{}, [], True])
async def test_unhashable_or_bool_charge_id_is_skipped_and_does_not_crash(client, bad_id):
    pages = [{"charges": [{"id": bad_id}, {"id": 1}]}, {"charges": []}]
    assert await get_all(client, "charges", pages) == [1]


@pytest.mark.parametrize("bad_id", [{}, [], True])
async def test_unhashable_or_bool_pod_id_raises_api_error(client, bad_id):
    with aioresponses() as m:
        m.get(url("pods", 1), payload={"pods": [{"id": bad_id}]})
        with pytest.raises(APIError):
            await client.async_get_all_pods(perpage=2)


async def test_no_readable_charge_on_any_page_is_an_error(client):
    pages = [{"charges": [{"pod": 5}], "meta": {"pagination": {"page_count": 2}}}] * 2
    with pytest.raises(APIError, match="Unable to read any"):
        await get_all(client, "charges", pages)


async def test_a_single_page_with_no_readable_charge_is_an_error(client):
    with aioresponses() as m:
        m.get(url("charges", 1), payload={"charges": [{"pod": 5}]})
        with pytest.raises(APIError, match="Unable to read any charge"):
            await client.async_get_charges(perpage=2)


async def test_too_many_pages_is_an_error(client):
    pages = [body("charges", [1, 2], 10**9)] * 3
    with patch("podpointclient.client.MAX_PAGES", 3), \
            pytest.raises(APIError, match="too many pages"):
        await get_all(client, "charges", pages)
