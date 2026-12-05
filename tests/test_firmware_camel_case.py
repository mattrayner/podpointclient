import pytest

from podpointclient.pod import Firmware


@pytest.mark.parametrize("available", [True, False])
def test_camel_case_firmware(available):
    firmware = Firmware(data={
        "serialNumber": "123",
        "versionInfo": {"architecture": "a", "details": {}, "manifestId": "A30P-1"},
        "updateStatus": {"isUpdateAvailable": available},
    })

    assert firmware.serial_number == "123"
    assert firmware.firmware_version == "A30P-1"
    assert firmware.update_available is available
