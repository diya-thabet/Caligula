"""Live web fetching (`WebFetcher` adapter).

Every fetched response is hashed and stored before an agent reads it, so the
evidence cited in a verdict is the exact bytes we saw, whatever the site shows
later.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urljoin, urlparse

import httpx

from caligula.application.ports.sources import Fetched

DEFAULT_MAX_BYTES = 20 * 1024 * 1024  # 20 MB cap per fetched page
MAX_REDIRECTS = 5


def _is_forbidden_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str, resolver: Callable = socket.getaddrinfo) -> str:
    """Allow only http(s) URLs whose resolved addresses are all public."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"refused url scheme {parsed.scheme!r}: only http and https are allowed")
    host = parsed.hostname
    if not host:
        raise ValueError("refused url: missing hostname")
    try:
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = resolver(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"could not resolve host {host!r}: {exc}") from exc
        ips = [ipaddress.ip_address(info[4][0]) for info in infos]
        if not ips:
            raise ValueError(f"no addresses resolved for host {host!r}") from None
    for ip in ips:
        if _is_forbidden_ip(ip):
            raise ValueError(f"refused url pointing to non-public address {ip}")
    return url


class LiveFetcher:
    def __init__(
        self,
        client: httpx.Client | None = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        resolver: Callable = socket.getaddrinfo,
    ):
        self.http = client or httpx.Client(timeout=30.0, follow_redirects=False)
        self.max_bytes = max_bytes
        self.resolver = resolver

    def fetch(self, url: str) -> Fetched:
        current = validate_public_url(url, self.resolver)
        for _ in range(MAX_REDIRECTS + 1):
            with self.http.stream("GET", current, follow_redirects=False) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    current = validate_public_url(urljoin(current, resp.headers["location"]), self.resolver)
                    continue
                resp.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise ValueError(f"response from {current} exceeds {self.max_bytes} bytes")
                    chunks.append(chunk)
                return Fetched(str(resp.url), b"".join(chunks), resp.headers.get("content-type", ""))
        raise ValueError(f"too many redirects fetching {url}")
