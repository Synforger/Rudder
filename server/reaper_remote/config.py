"""Load and validate `config.json`.

The file is the single source of truth for every machine-specific value
(bind address, REAPER URL, audio device names, render directory, the REAPER
actions it triggers). The code only reads it; nothing here guesses a device
name or a path.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.json"
CONFIG_ENV = "REAPER_REMOTE_CONFIG"
SOCKET_SCHEME = "unix://"

# The three output targets the UI offers. The keys are part of the HTTP
# contract (`POST /device`); the device names behind them come from config.
DEVICE_KEYS = ("headphones", "multi", "blackhole")

# An origin as a browser writes one, and nothing that could add to the header it is put in.
_ORIGIN = re.compile(r"https?://(?:\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::[0-9]{1,5})?")


class ConfigError(ValueError):
    """Raised when config.json is missing a value or carries an unknown one."""


@dataclass(frozen=True)
class StreamConfig:
    input: str
    bitrate: str = "128k"
    ffmpeg: str = "ffmpeg"


@dataclass(frozen=True)
class MediaConfig:
    """Where mediamtx serves the stream (Unix sockets; this app relays to it)."""

    webrtc: str = f"{SOCKET_SCHEME}{REPO_ROOT / 'mediamtx' / 'webrtc.sock'}"
    hls: str = f"{SOCKET_SCHEME}{REPO_ROOT / 'mediamtx' / 'hls.sock'}"
    path: str = "reaper"


@dataclass(frozen=True)
class DeviceConfig:
    names: dict[str, str]
    switch_audio_source: str = "SwitchAudioSource"


@dataclass(frozen=True)
class RenderConfig:
    action: str
    dir: Path
    timeout_s: float = 600.0


@dataclass(frozen=True)
class TimelineConfig:
    action: str


@dataclass(frozen=True)
class LoopConfig:
    action: str


@dataclass(frozen=True)
class ProjectsConfig:
    list_action: str
    select_action: str


@dataclass(frozen=True)
class Config:
    reaper_url: str
    stream: StreamConfig
    devices: DeviceConfig
    render: RenderConfig | None
    timeline: TimelineConfig | None = None
    loop: LoopConfig | None = None
    projects: ProjectsConfig | None = None
    media: MediaConfig = field(default_factory=MediaConfig)
    reaper_auth_file: Path | None = None
    frame_ancestors: tuple[str, ...] = ()
    host: str = "127.0.0.1"
    port: int = 8090
    web_dir: Path = field(default=REPO_ROOT / "web")


def _take(section: dict, name: str, allowed: set[str], required: set[str]) -> dict:
    if not isinstance(section, dict):
        raise ConfigError(f"{name}: expected an object")
    unknown = set(section) - allowed
    if unknown:
        raise ConfigError(f"{name}: unknown key(s) {sorted(unknown)}")
    missing = required - set(section)
    if missing:
        raise ConfigError(f"{name}: missing key(s) {sorted(missing)}")
    return section


def parse(raw: dict) -> Config:
    top = _take(
        raw,
        "config",
        {
            "host",
            "port",
            "reaper_url",
            "reaper_auth_file",
            "stream",
            "devices",
            "render",
            "timeline",
            "loop",
            "projects",
            "media",
            "frame_ancestors",
        },
        {"reaper_url", "stream", "devices"},
    )

    stream = _take(top["stream"], "stream", {"input", "bitrate", "ffmpeg"}, {"input"})

    devices = _take(
        top["devices"],
        "devices",
        {*DEVICE_KEYS, "switch_audio_source"},
        set(),
    )
    names = {k: v for k, v in devices.items() if k in DEVICE_KEYS}
    for key, value in names.items():
        if not isinstance(value, str) or not value:
            raise ConfigError(f"devices.{key}: expected a non-empty device name")

    render = None
    if top.get("render") is not None:
        r = _take(top["render"], "render", {"action", "dir", "timeout_s"}, {"action", "dir"})
        render = RenderConfig(
            action=str(r["action"]),
            dir=Path(os.path.expanduser(r["dir"])).resolve(),
            timeout_s=float(r.get("timeout_s", 600.0)),
        )

    timeline = None
    if top.get("timeline") is not None:
        t = _take(top["timeline"], "timeline", {"action"}, {"action"})
        timeline = TimelineConfig(action=str(t["action"]))

    loop = None
    if top.get("loop") is not None:
        lp = _take(top["loop"], "loop", {"action"}, {"action"})
        loop = LoopConfig(action=str(lp["action"]))

    projects = None
    if top.get("projects") is not None:
        keys = {"list_action", "select_action"}
        pj = _take(top["projects"], "projects", keys, keys)
        projects = ProjectsConfig(
            list_action=str(pj["list_action"]), select_action=str(pj["select_action"])
        )

    m = _take(top.get("media", {}), "media", {"webrtc", "hls", "path"}, set())
    for key in ("webrtc", "hls"):
        value = str(m.get(key, ""))
        if value.startswith(SOCKET_SCHEME) and not value.removeprefix(SOCKET_SCHEME).startswith(
            "/"
        ):
            raise ConfigError(f"media.{key}: a socket needs an absolute path")
    media = MediaConfig(
        **{k: str(v).rstrip("/") if k != "path" else str(v).strip("/") for k, v in m.items()}
    )

    auth_file = top.get("reaper_auth_file")
    if auth_file is not None and not (isinstance(auth_file, str) and auth_file):
        raise ConfigError("reaper_auth_file: expected a path")

    ancestors = top.get("frame_ancestors", [])
    if not isinstance(ancestors, list):
        raise ConfigError("frame_ancestors: expected a list of origins")
    for origin in ancestors:
        if not (isinstance(origin, str) and _ORIGIN.fullmatch(origin)):
            raise ConfigError(
                f"frame_ancestors: {origin!r} is not an origin like https://host.example:8443"
            )

    return Config(
        media=media,
        frame_ancestors=tuple(ancestors),
        reaper_auth_file=None if auth_file is None else Path(os.path.expanduser(auth_file)),
        host=str(top.get("host", "127.0.0.1")),
        port=int(top.get("port", 8090)),
        reaper_url=str(top["reaper_url"]).rstrip("/"),
        stream=StreamConfig(**stream),
        devices=DeviceConfig(
            names=names,
            switch_audio_source=devices.get("switch_audio_source", "SwitchAudioSource"),
        ),
        render=render,
        timeline=timeline,
        loop=loop,
        projects=projects,
    )


def load(path: Path | None = None) -> Config:
    path = path or Path(os.environ.get(CONFIG_ENV, DEFAULT_CONFIG_PATH))
    if not path.is_file():
        raise ConfigError(f"{path} not found (copy config.example.json to config.json)")
    return parse(json.loads(path.read_text(encoding="utf-8")))
