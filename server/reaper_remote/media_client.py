"""Open the HTTP clients that reach mediamtx, over a Unix socket or TCP.

Called by app.py once per configured address.
"""

from __future__ import annotations

import httpx

from .config import SOCKET_SCHEME

# httpx needs a host in the URL even when the connection is a socket.
SOCKET_BASE_URL = "http://localhost"


def open_media_client(
    address: str, timeout: float, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[httpx.AsyncClient, str]:
    """A client for one mediamtx server, and the base URL to use with it."""
    base = address
    if address.startswith(SOCKET_SCHEME):
        base = SOCKET_BASE_URL
        transport = transport or httpx.AsyncHTTPTransport(uds=address.removeprefix(SOCKET_SCHEME))
    return httpx.AsyncClient(timeout=timeout, transport=transport), base
