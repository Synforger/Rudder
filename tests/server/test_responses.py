"""What the server's responses carry, and what its routes take."""

from __future__ import annotations

import asyncio

import pytest

from reaper_remote.body_limit import BodyLimit


@pytest.mark.parametrize("path", ["/", "/app.js", "/version"])
def test_responses_name_their_type_and_who_may_frame_them(client, path) -> None:
    headers = client.get(path).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["content-security-policy"] == "frame-ancestors 'self'"


def test_a_refusal_carries_the_same_headers(client) -> None:
    refused = client.get("/version", headers={"Origin": "https://example.com"})
    assert refused.status_code == 403
    assert refused.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("name", ["%2E%2E/other", "a/%2E%2E/%2E%2E/other", "%2E/x.m3u8"])
def test_hls_names_stay_in_the_stream(client, media, name) -> None:
    assert client.get(f"/llhls/{name}").status_code == 404
    assert media.requests == []


def test_a_session_name_is_one_segment(client, media) -> None:
    assert client.delete("/whep/%2E%2E").status_code == 404
    assert media.requests == []


def test_a_body_larger_than_the_page_sends_is_refused(client, media) -> None:
    big = b"v" * (1024 * 1024 + 1)
    assert client.post("/whep", content=big).status_code == 413
    assert media.requests == []


def test_a_body_without_a_length_is_counted(client, media) -> None:
    chunks = (b"v" * 65536 for _ in range(17))
    assert client.post("/whep", content=chunks).status_code == 413
    assert media.requests == []


@pytest.mark.parametrize("path", ["/llhls/index.m3u8", "/version"])
def test_a_body_on_a_read_is_bounded_too(client, media, path) -> None:
    big = b"v" * (1024 * 1024 + 1)
    assert client.request("GET", path, content=big).status_code == 413
    assert media.requests == []


def test_a_read_still_hears_the_listener_leave() -> None:
    sent = iter([{"type": "http.request", "body": b""}, {"type": "http.disconnect"}])
    heard = []

    async def receive() -> dict:
        return next(sent)

    async def send(message: dict) -> None:
        raise AssertionError(message)

    async def stream(scope, receive, send) -> None:
        heard.extend([(await receive())["type"], (await receive())["type"]])

    limited = BodyLimit(stream, max_bytes=10)
    asyncio.run(limited({"type": "http", "method": "GET"}, receive, send))
    assert heard == ["http.request", "http.disconnect"]


def test_a_body_the_page_sends_still_arrives(client, media) -> None:
    offer = b"v" * 20000
    assert client.post("/whep", content=offer).status_code == 201
    assert media.requests[-1].content == offer


@pytest.mark.parametrize(
    ("name", "status"),
    [("take.wav", 200), ("take.FLAC", 200), ("take.mp3", 200), ("note.html", 404), ("note", 404)],
)
def test_renders_serve_audio_files(client, tools, name, status) -> None:
    tools["render_dir"].mkdir()
    (tools["render_dir"] / name).write_bytes(b"data")
    assert client.get(f"/renders/{name}").status_code == status
