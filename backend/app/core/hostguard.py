"""Host / Origin validation against DNS rebinding and cross-site writes. Pure functions, no I/O."""
import ipaddress
import os
import socket
from urllib.parse import urlsplit

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
extra_allowed: set[str] = set()  # tests only


def split_host(header: str | None) -> str:
    h = (header or "").strip().lower()
    if h.startswith("["):
        return h[1:h.find("]")] if "]" in h else ""
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def _configured() -> set[str]:
    return {x.strip().lower() for x in os.environ.get("MEDPLAIN_ALLOWED_HOSTS", "").split(",") if x.strip()}


def host_allowed(header: str | None, lan_enabled: bool) -> bool:
    name = split_host(header)
    if not name:
        return False
    if name in LOCAL_NAMES or name in extra_allowed or name in _configured():
        return True
    if not lan_enabled:
        return False
    try:
        return ipaddress.ip_address(name).is_private
    except ValueError:
        return name == socket.gethostname().lower()


def same_origin(origin: str | None, host_header: str | None) -> bool:
    if not origin or origin == "null":
        return False
    return urlsplit(origin).netloc.lower() == (host_header or "").strip().lower()


def request_allowed(host: str | None, origin: str | None, fetch_site: str | None, method: str,
                    lan_enabled: bool) -> tuple[bool, str]:
    if not host_allowed(host, lan_enabled):
        return False, "Unrecognised Host header"
    if method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
        if fetch_site and fetch_site.lower() == "cross-site":
            return False, "Cross-site request blocked"
        if origin is not None and not same_origin(origin, host):
            return False, "Origin does not match this server"
    return True, "ok"
