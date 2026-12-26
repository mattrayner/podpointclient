"""example.py and the code in the README, against a recorded Pod Home charger"""
import importlib.util
import json
from pathlib import Path
import re

from aioresponses import CallbackResult, aioresponses
import pytest

from podpointclient.endpoints import GOOGLE_BASE_URL, PASSWORD_VERIFY

from helpers import Mocks
from recorded import RecordedPodPoint

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("example", ROOT / "example.py")
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)


@pytest.fixture
def pod_point():
    """Pod Point, answering for a Pod Home charger"""
    recorded = RecordedPodPoint()

    def answer(method):
        def callback(url, **kwargs):
            reply = recorded.handle(method, url.path, kwargs.get("json"))
            return CallbackResult(
                status=reply["status"],
                body="" if reply["body"] is None else json.dumps(reply["body"]),
                content_type=reply["content_type"] or "application/octet-stream",
            )
        return callback

    with aioresponses() as m:
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            m.add(re.compile(".*"), method, callback=answer(method), repeat=True)
        yield recorded


async def run(*arguments):
    return await example.main("jane@example.com", "secret", example.parse(arguments))


async def test_only_reads_without_an_option(pod_point, capsys):
    assert await run() is True
    shown = capsys.readouterr().out
    for text in ("Charger PSL-123456", "Managed by Pod Home: yes", "Charge mode: Manual",
                 "Connection: ONLINE", "Car battery:", "Monday: 00:00:00", "Energy:"):
        assert text in shown
    # The only things sent are to sign in
    assert {path.rsplit("/", 1)[-1] for method, path in pod_point.requests if method != "GET"} == {
        "verifyPassword", "sessions"
    }


@pytest.mark.parametrize("before,arguments,after", [
    ("always on", ["--boost", "90"], "boost"),
    ("boost", ["--stop-boost"], "scheduled"),
    ("always on", ["--smart-charging", "on"], "smart on"),
    ("smart on", ["--smart-charging", "off"], "scheduled"),
    ("scheduled", ["--basic-mode", "always-on"], "always on"),
    ("always on", ["--basic-mode", "scheduled"], "scheduled"),
])
async def test_each_change(pod_point, capsys, before, arguments, after):
    if before == "smart on":
        assert await run("--smart-charging", "on")
    elif before == "boost":
        assert await run("--boost", "10")
    elif before == "scheduled":
        assert await run("--basic-mode", "scheduled")
    assert pod_point.mode == before

    assert await run(*arguments) is True
    assert pod_point.mode == after
    assert "Done." in capsys.readouterr().out


async def test_changes_which_do_not_apply(pod_point, capsys):
    assert await run("--schedule", "on") is False
    assert await run("--charger", "PSL-000000") is False
    assert await run("--smart-charging", "on") is True
    assert await run("--basic-mode", "always-on") is False
    assert pod_point.mode == "smart on"
    assert "Turn smart charging off first" in capsys.readouterr().out


@pytest.mark.parametrize("status,body,text", [
    (400, {"error": {"code": 400, "message": "INVALID_PASSWORD"}}, "did not accept"),
    (429, {}, "Try again in 30 seconds"),
])
async def test_errors_are_explained(capsys, status, body, text):
    with aioresponses() as m:
        m.post(f"{GOOGLE_BASE_URL}{PASSWORD_VERIFY}", status=status, payload=body, headers={"Retry-After": "30"})
        assert await run() is False
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [["--boost", "0"], ["--boost", "1441"], ["--boost", "5", "--stop-boost"]])
def test_refused_options(arguments):
    with pytest.raises(SystemExit):
        example.parse(arguments)


async def test_charger_which_is_not_pod_home(capsys):
    mocks = Mocks()
    with aioresponses() as m:
        m.post(re.compile(".*verifyPassword.*"), payload=mocks.auth_response(), repeat=True)
        m.post(re.compile(".*/sessions.*"), payload=mocks.session_response(), repeat=True)
        m.get(re.compile(".*/pods.*"), payload=mocks.pods_response(), repeat=True)
        m.get(re.compile(".*/delegated-controls/.*"), status=404, payload={}, repeat=True)
        m.get(re.compile(".*/auth.*"), payload=mocks.user_response(), repeat=True)
        m.get(re.compile(".*/firmware.*"), payload=mocks.firmware_response(), repeat=True)
        m.get(re.compile(".*/charges.*"), payload=mocks.charges_response(), repeat=True)
        m.get(re.compile(".*/connectivity-status.*"), payload=mocks.connectivity_status_response(), repeat=True)
        m.put(re.compile(".*/charge-schedules.*"), payload={}, status=201, repeat=True)
        assert await run() is True
        assert "Managed by Pod Home: no" in capsys.readouterr().out
        assert await run("--schedule", "on") is True
        assert await run("--basic-mode", "scheduled") is False


async def test_readme_code(pod_point, capsys):
    """Each block of the README which is a whole program runs as it is written"""
    readme = (ROOT / "README.md").read_text(encoding="utf8")
    programs = [
        block for block in re.findall(r"^```python\n(.*?)^```", readme, re.MULTILINE | re.DOTALL)
        if "asyncio.run(main())" in block
    ]
    assert programs
    for program in programs:
        names = {"__name__": "readme"}
        exec(compile(program.replace("asyncio.run(main())", ""), "README.md", "exec"), names)  # pylint: disable=exec-used
        await names["main"]()
    assert "PSL-123456" in capsys.readouterr().out
