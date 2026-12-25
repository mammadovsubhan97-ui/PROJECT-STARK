"""Per-launch authentication for the local backend.

The secret is read from a mode-0600 file created by the Electron main process.
The path may be in the environment. The secret itself is not.
It is never returned to the renderer.
"""

import hmac
import os

ALLOWED_ORIGINS = frozenset({
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "null",
    "file://",
})

COOKIE_NAME = "jarvis_auth"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})

_cached_token = None


def reset_token_cache() -> None:
    global _cached_token
    _cached_token = None


def expected_token() -> str:
    global _cached_token
    if _cached_token is not None:
        return _cached_token
    path = os.environ.get("JARVIS_AUTH_FILE", "")
    if not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            _cached_token = handle.read().strip()
    except OSError:
        _cached_token = ""
    return _cached_token


def token_matches(presented) -> bool:
    expected = expected_token()
    if not expected or not isinstance(presented, str):
        return False
    if len(presented) != len(expected):
        return False
    return hmac.compare_digest(presented, expected)


def parse_cookie(header: str) -> dict:
    jar = {}
    if not header:
        return jar
    for part in header.split(";"):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        jar[name.strip()] = value.strip()
    return jar


def bearer_token(authorization: str) -> str:
    if not authorization:
        return ""
    prefix = "bearer "
    if authorization.lower().startswith(prefix):
        return authorization[len(prefix):].strip()
    return ""


def origin_allowed(origin: str) -> bool:
    if origin in ALLOWED_ORIGINS:
        return True
    return isinstance(origin, str) and origin.startswith("file://")


def browser_authorized(origin: str, cookie_header: str, authorization: str) -> bool:
    """Browser calls must come from the Vite origin and present the launch secret."""
    if not origin_allowed(origin):
        return False
    cookie = parse_cookie(cookie_header).get(COOKIE_NAME, "")
    return token_matches(cookie) or token_matches(bearer_token(authorization))


def loopback_authorized(host_header: str, authorization: str) -> bool:
    """Main-process health checks have no Origin. They must still present the secret."""
    host = (host_header or "").split(":")[0].strip("[]")
    if host not in LOOPBACK_HOSTS:
        return False
    return token_matches(bearer_token(authorization))


def http_authorized(headers) -> bool:
    origin = headers.get("origin", "")
    cookie = headers.get("cookie", "")
    authorization = headers.get("authorization", "")
    if origin:
        return browser_authorized(origin, cookie, authorization)
    return loopback_authorized(headers.get("host", ""), authorization)


def socket_authorized(environ) -> bool:
    origin = environ.get("HTTP_ORIGIN", "")
    cookie = environ.get("HTTP_COOKIE", "")
    authorization = environ.get("HTTP_AUTHORIZATION", "")
    if origin:
        return browser_authorized(origin, cookie, authorization)
    # Packaged file:// pages omit Origin. Keep the same loopback Bearer rule as HTTP.
    return loopback_authorized(environ.get("HTTP_HOST", ""), authorization)
