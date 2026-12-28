"""Read the sign-in for REAPER's web interface from its file.

Called by app.py at start-up, only when `reaper_auth_file` is configured.
An error shows neither the content nor the path: what was configured may be a
sign-in typed in place of the path.
"""

from __future__ import annotations

import stat
from pathlib import Path

import httpx

from .config import ConfigError

# Any permission of the group or of others.
SHARED_MODE_BITS = 0o077


def load_auth(path: Path) -> httpx.BasicAuth:
    """The `user:password` line of the file, as httpx sends it."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"reaper_auth_file: cannot read the file ({e.strerror})") from None
    except UnicodeDecodeError:
        # The decoder's own message quotes bytes of the file.
        raise ConfigError("reaper_auth_file: the file is not UTF-8 user:password text") from None
    if mode & SHARED_MODE_BITS:
        raise ConfigError("reaper_auth_file: only its owner may have access to it (chmod 600)")
    line = text.rstrip("\n")
    user, _, password = line.partition(":")
    if not (user and password) or "\n" in line:
        raise ConfigError("reaper_auth_file: the file must hold one user:password line")
    return httpx.BasicAuth(user, password)
