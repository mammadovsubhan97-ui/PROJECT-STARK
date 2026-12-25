"""Local P2S connection details. The access code never leaves this Mac."""

import ipaddress
import json
import os
import re
from pathlib import Path

from path_guard import confine, open_nofollow

CREDENTIALS_NAME = "printer_credentials.json"
_SERIAL = re.compile(r"^[A-Za-z0-9]{8,32}$")
_ACCESS = re.compile(r"^[A-Za-z0-9]{6,16}$")


class CredentialError(ValueError):
    """Printer connection details are missing or unsafe."""


def credentials_path(backend_dir=None) -> Path:
    root = Path(backend_dir) if backend_dir else Path(__file__).resolve().parent
    return confine(root, CREDENTIALS_NAME)


def validate_host(host: str) -> str:
    text = str(host or "").strip()
    try:
        address = ipaddress.ip_address(text)
    except ValueError as exc:
        raise CredentialError("Use the printer IPv4 address from the P2S LAN Only screen.") from exc
    if address.version != 4 or not address.is_private or address.is_loopback or address.is_multicast:
        raise CredentialError("The printer address must be a private local IPv4 address.")
    return str(address)


def validate_serial(serial: str) -> str:
    text = str(serial or "").strip()
    if not _SERIAL.match(text):
        raise CredentialError("Use the printer serial number from the P2S device screen.")
    return text


def validate_access_code(code: str) -> str:
    text = str(code or "").strip()
    if not _ACCESS.match(text):
        raise CredentialError("Use the LAN access code from the P2S LAN Only screen.")
    return text


def public_credentials(data: dict | None) -> dict:
    if not data:
        return {"saved": False, "host": None, "serial": None}
    return {
        "saved": True,
        "host": data.get("host"),
        "serial": data.get("serial"),
    }


def load_credentials(backend_dir=None) -> dict | None:
    path = credentials_path(backend_dir)
    if not path.is_file() or path.is_symlink():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return {
            "host": validate_host(payload.get("host")),
            "serial": validate_serial(payload.get("serial")),
            "access_code": validate_access_code(payload.get("access_code")),
        }
    except CredentialError:
        return None


def save_credentials(host: str, serial: str, access_code: str, backend_dir=None) -> dict:
    root = Path(backend_dir) if backend_dir else Path(__file__).resolve().parent
    path = credentials_path(root)
    payload = {
        "host": validate_host(host),
        "serial": validate_serial(serial),
        "access_code": validate_access_code(access_code),
    }
    tmp = confine(root, CREDENTIALS_NAME + ".tmp")
    fd = open_nofollow(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
        handle.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    return public_credentials(payload)


def clear_credentials(backend_dir=None) -> None:
    path = credentials_path(backend_dir)
    if path.is_file() and not path.is_symlink():
        path.unlink()
