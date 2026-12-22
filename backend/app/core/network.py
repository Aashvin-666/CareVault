import socket

from app.core.config import settings

_lan = {"enabled": False}
test_hosts: set[str] = set()   # populated by tests only

def lan_enabled() -> bool:
    return _lan["enabled"]

def set_lan(v: bool) -> None:
    _lan["enabled"] = v

def cert_paths():
    d = settings.storage_dir / "certs"
    return d / "medplain.pem", d / "medplain-key.pem"

def tls_ready() -> bool:
    c, k = cert_paths()
    return c.is_file() and k.is_file()

def lan_ip() -> str | None:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]; s.close()
        return ip
    except OSError:
        return None
