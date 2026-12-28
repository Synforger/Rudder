"""The relay reaches mediamtx over Unix sockets."""

from __future__ import annotations

import asyncio
import re
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from conftest import FakeReaper
from fastapi import FastAPI, Response

from reaper_remote.app import create_app
from reaper_remote.config import REPO_ROOT, ConfigError, parse

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def media_socket() -> Iterator[str]:
    fake = FastAPI()

    @fake.get("/reaper/index.m3u8")
    async def playlist() -> Response:
        return Response("#EXTM3U\n", media_type="application/vnd.apple.mpegurl")

    @fake.post("/reaper/whep")
    async def offer() -> Response:
        return Response("v=0 answer", 201, {"Location": "/reaper/whep/s1"})

    # A socket path is limited to 104 bytes on macOS, which pytest's tmp_path can exceed.
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        path = f"{folder}/m.sock"
        server = uvicorn.Server(uvicorn.Config(fake, uds=path, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.02)
        assert server.started, "the fake mediamtx did not start"
        try:
            yield path
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def test_both_relays_reach_mediamtx_over_a_socket(media_socket: str, raw_config) -> None:
    asyncio.run(relay_over(media_socket, raw_config))


async def relay_over(media_socket: str, raw_config: dict) -> None:
    address = f"unix://{media_socket}"
    raw_config["media"] = {"webrtc": address, "hls": address}
    app = create_app(parse(raw_config), reaper_transport=httpx.MockTransport(FakeReaper().handler))
    async with app.router.lifespan_context(app):
        page = {"Sec-Fetch-Site": "same-origin"}
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost", headers=page
        ) as http:
            assert (await http.get("/llhls/index.m3u8")).text == "#EXTM3U\n"
            answer = await http.post("/whep", content="v=0 offer")
            assert (answer.status_code, answer.headers["location"]) == (201, "whep/s1")


def test_mediamtx_is_reached_over_sockets_by_default(raw_config) -> None:
    raw_config.pop("media", None)
    media = parse(raw_config).media
    assert media.webrtc == f"unix://{REPO_ROOT / 'mediamtx' / 'webrtc.sock'}"
    assert media.hls == f"unix://{REPO_ROOT / 'mediamtx' / 'hls.sock'}"


@pytest.mark.parametrize("address", ["unix://mediamtx/hls.sock", "unix://"])
def test_a_socket_address_needs_an_absolute_path(raw_config, address: str) -> None:
    raw_config["media"] = {"hls": address}
    with pytest.raises(ConfigError, match="absolute"):
        parse(raw_config)


def test_the_mediamtx_example_matches_the_defaults() -> None:
    text = (ROOT / "mediamtx" / "mediamtx.example.yml").read_text(encoding="utf-8")
    for key, name in (("hlsAddress", "hls"), ("webrtcAddress", "webrtc")):
        assert f"{key}: unix:///path/to/reaper-remote/mediamtx/{name}.sock\n" in text
    # A socket peer has no IP, so only publishing can be limited by one.
    users = text.split("authInternalUsers:")[1].split("\npaths:")[0].split("- user: any")[1:]
    assert len(users) == 2
    for user in users:
        assert ("ips:" in user) == ("action: publish" in user), user
        assert not re.search(r"action: read[\s\S]*action: publish", user)


def test_the_mediamtx_example_takes_the_publisher_over_rtmp_on_loopback() -> None:
    lines = (ROOT / "mediamtx" / "mediamtx.example.yml").read_text(encoding="utf-8").splitlines()
    for setting in ("rtsp: false", "rtmp: true", "rtmpAddress: 127.0.0.1:1935"):
        assert setting in lines
    run = next(line for line in lines if line.strip().startswith("runOnDemand:"))
    # RTSP_PORT names no listener when RTSP is off, so the example passes the URL.
    assert run.endswith(" publish rtmp://127.0.0.1:1935/reaper")
