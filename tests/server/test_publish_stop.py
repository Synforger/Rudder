"""`publish` stops on a signal while CoreAudio has not answered yet."""

from __future__ import annotations

import signal
import subprocess
import sys

import pytest

# A default mutex locked twice waits in C, where Python's signal handlers cannot run,
# as PortAudio does while macOS holds back the capture device. No device is opened.
HANGING_PUBLISH = """
import ctypes
import sys

from reaper_remote import publish
from reaper_remote.config import parse


def hang() -> None:
    libc = ctypes.CDLL(None)
    mutex = ctypes.create_string_buffer(128)
    libc.pthread_mutex_init(mutex, None)
    libc.pthread_mutex_lock(mutex)
    print("waiting", flush=True)
    libc.pthread_mutex_lock(mutex)


class Stream:
    def start(self) -> None:
        hang()


def open_stream(device, on_block):
    if sys.argv[1] == "open":
        hang()
    return Stream(), 48000


config = parse(
    {
        "reaper_url": "http://127.0.0.1:1",
        "stream": {"input": "none", "ffmpeg": sys.argv[2]},
        "devices": {},
    }
)
publish.publish(config, "rtmp://127.0.0.1:1/none", open_stream=open_stream)
"""


@pytest.mark.parametrize("step", ["open", "start"])
@pytest.mark.parametrize("stop", [signal.SIGINT, signal.SIGTERM])
def test_publish_ends_on_a_signal_while_the_device_is_silent(tools, step, stop) -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", HANGING_PUBLISH, step, str(tools["ffmpeg"])],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        assert child.stdout.readline() == "waiting\n"
        child.send_signal(stop)
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
