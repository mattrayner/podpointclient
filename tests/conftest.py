"""Global fixtures for podpointclient."""
# Fixtures allow you to replace functions with a Mock object. You can perform
# many options via the Mock to reflect a particular behavior from the original
# function that you want to see without going through the function's actual logic.
# Fixtures can either be passed into tests as parameters, or if autouse=True, they
# will automatically be used across all tests.
#
# Fixtures that are defined in conftest.py are available across all tests. You can also
# define fixtures within a particular test file to scope them locally.
#
# pytest_homeassistant_custom_component provides some fixtures that are provided by
# Home Assistant core. You can find those fixture definitions here:
# https://github.com/MatthewFlamm/pytest-homeassistant-custom-component/blob/master/pytest_homeassistant_custom_component/common.py
#
# See here for more info: https://docs.pytest.org/en/latest/fixture.html (note that
# pytest includes fixtures OOB which you can use as defined on this page)
import inspect
from unittest.mock import Mock, patch

import aioresponses.core
import pytest
from aiohttp import ClientResponse


# aiohttp 3.14 added a required ``stream_writer`` argument to ClientResponse, which
# aioresponses (0.7.9) does not pass, so every mocked response raises TypeError.
# aiohttp only reads ``stream_writer.output_size``. Remove this once aioresponses
# ships a fix (https://github.com/pnuckowski/aioresponses/pull/288).
# Not handled here: on aiohttp 3.14 a mocked body over 128 KiB (twice the 64 KiB
# StreamReader limit aioresponses uses) raises a bare AssertionError from
# pause_reading, as aioresponses' protocol has no parser
# (https://github.com/pnuckowski/aioresponses/pull/292).
if 'stream_writer' in inspect.signature(ClientResponse).parameters:
    class _MockedClientResponse(ClientResponse):
        def __init__(self, *args, stream_writer=None, **kwargs):
            if stream_writer is None:
                stream_writer = Mock(output_size=0)
            super().__init__(*args, stream_writer=stream_writer, **kwargs)

    aioresponses.core.ClientResponse = _MockedClientResponse

# import podpointclient.endpoints

# # This fixture, when used, will result in the base API being changed to HTTP not HTTPS
# @pytest.fixture(autouse=True)
# def set_to_http(monkeypatch):
#     """Patch HTTPS api to HTTP."""
#     monkeypatch.setattr(podpointclient.endpoints, 'API_BASE_URL', 'http://api.pod-point.com/v4')


# # In this fixture, we are forcing calls to async_get_data to raise an Exception. This is useful
# # for exception handling.
# @pytest.fixture(name="error_on_get_data")
# def error_get_data_fixture():
#     """Simulate error when retrieving data from API."""
#     with patch(
#         "custom_components.pod_point.PodPointApiClient.async_get_pods",
#         side_effect=Exception,
#     ):
#         yield
