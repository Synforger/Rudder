"""The relay signs in to REAPER's web interface when the configuration says how."""

from __future__ import annotations

import asyncio
import base64
import logging
import traceback
from pathlib import Path

import httpx
import pytest

from reaper_remote.app import create_app
from reaper_remote.config import ConfigError, parse

SECRET = "example-value"
SIGN_IN = f"remote:{SECRET}"
ENCODED = base64.b64encode(SIGN_IN.encode()).decode()


def ask_transport(raw: dict, status: int = 200) -> tuple[str | None, httpx.Response]:
    """One TRANSPORT through the relay: what REAPER was sent, and what came back."""
    seen: list[str | None] = []

    def reaper(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return httpx.Response(status, text="TRANSPORT\t0\t0\t0\t0:00\t1.1.00\n")

    async def ask() -> httpx.Response:
        app = create_app(parse(raw), reaper_transport=httpx.MockTransport(reaper))
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
                return await http.get("/reaper/_/TRANSPORT")

    reply = asyncio.run(ask())
    return seen[0], reply


def auth_file(folder: Path, content: bytes, mode: int = 0o600) -> str:
    path = folder / "reaper-web-auth"
    path.write_bytes(content)
    path.chmod(mode)
    return str(path)


def refused_start(raw: dict, says: str) -> str:
    """Start the app, which must refuse; the whole traceback it would print."""
    with pytest.raises(ConfigError, match=says) as error:
        create_app(parse(raw))
    return "".join(traceback.format_exception(error.value))


def test_without_the_key_nothing_is_added(raw_config: dict) -> None:
    sent, reply = ask_transport(raw_config)
    assert (sent, reply.status_code) == (None, 200)


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"])
def test_the_relay_signs_in_with_the_file(raw_config: dict, tmp_path: Path, ending: str) -> None:
    raw_config["reaper_auth_file"] = auth_file(tmp_path, f"{SIGN_IN}{ending}".encode())
    sent, reply = ask_transport(raw_config)
    assert (sent, reply.status_code) == (f"Basic {ENCODED}", 200)


def test_a_refused_sign_in_shows_no_value(
    raw_config: dict, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    raw_config["reaper_auth_file"] = auth_file(tmp_path, f"{SIGN_IN}\n".encode())
    with caplog.at_level(logging.DEBUG):
        _, reply = ask_transport(raw_config, status=401)
    assert reply.status_code == 502
    assert "401" in caplog.text
    for shown in (reply.text, caplog.text):
        assert SECRET not in shown
        assert ENCODED not in shown


@pytest.mark.parametrize(
    ("content", "mode", "says"),
    [
        (SIGN_IN.encode(), 0o644, "only its owner"),
        (SIGN_IN.encode(), 0o640, "only its owner"),
        (SECRET.encode(), 0o600, "user:password"),
        (f":{SECRET}".encode(), 0o600, "user:password"),
        (b"remote:", 0o600, "user:password"),
        (f"{SIGN_IN}\nsecond line".encode(), 0o600, "user:password"),
        (SIGN_IN.encode() + b"\xff", 0o600, "user:password"),
    ],
)
def test_a_bad_file_stops_the_start_without_showing_it(
    raw_config: dict, tmp_path: Path, content: bytes, mode: int, says: str
) -> None:
    raw_config["reaper_auth_file"] = auth_file(tmp_path, content, mode)
    shown = refused_start(raw_config, says)
    assert SECRET not in shown
    assert "0xff" not in shown


def test_a_missing_file_stops_the_start(raw_config: dict, tmp_path: Path) -> None:
    raw_config["reaper_auth_file"] = str(tmp_path / "absent")
    refused_start(raw_config, "reaper_auth_file: cannot read")


def test_a_sign_in_put_in_place_of_the_path_is_not_shown(raw_config: dict) -> None:
    raw_config["reaper_auth_file"] = SIGN_IN
    assert SECRET not in refused_start(raw_config, "reaper_auth_file: cannot read")
