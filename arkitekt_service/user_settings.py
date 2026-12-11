"""A user's settings for this instance (an API key), resolved by Lok per request and cached.

Lok answers only while the user is calling this instance: the request carries this instance's
signature (``trust.sign``) and the user's token, which must name this instance.

Settings (``settings.INSTANCE``)::

    SETTINGS_URI  Lok's service-settings endpoint (konstruktor writes it)
"""

import base64
import hashlib
import json
import threading
import time
from collections.abc import Sequence
from urllib.parse import urlparse

import httpx
from django.conf import settings

from arkitekt_service import trust

TIMEOUT_SECONDS = 10


class SettingMissing(Exception):
    """The user has no value for a required setting here."""

    def __init__(self, keys: Sequence[str]) -> None:
        super().__init__(
            f"No value for {', '.join(keys)}: set it in Lok, or ask an admin for access."
        )
        self.keys = list(keys)


class SettingsUnavailable(Exception):
    """Lok could not be asked, or refused."""


_lock = threading.Lock()
_cache: dict[tuple[str, str, str], tuple[str | None, float]] = {}


def _who(token: str) -> tuple[str, str]:
    # Only for the cache key: the request's token was verified by authentikate already.
    try:
        payload = token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        return str(claims.get("sub", "")), str(claims.get("org", ""))
    except (IndexError, ValueError):
        # Not a JWT (a static token): keyed by the token itself.
        return hashlib.sha256(token.encode()).hexdigest(), ""


def _cached(who: tuple[str, str], keys: Sequence[str]) -> dict[str, str | None] | None:
    now = time.monotonic()
    with _lock:
        found = {}
        for key in keys:
            entry = _cache.get((*who, key))
            if entry is None or entry[1] < now:
                return None
            found[key] = entry[0]
    return found


def _remember(who: tuple[str, str], values: dict[str, str | None], ttl: float) -> None:
    expires = time.monotonic() + ttl
    with _lock:
        for key, value in values.items():
            _cache[(*who, key)] = (value, expires)


def invalidate(token: str, key: str | None = None) -> None:
    """Forget the user's cached values (all, or one): e.g. after a provider refused a key."""
    who = _who(token)
    with _lock:
        for cached in [c for c in _cache if c[:2] == who and key in (None, c[2])]:
            del _cache[cached]


def _request(token: str, keys: Sequence[str]) -> tuple[str, dict[str, str], bytes]:
    conf = getattr(settings, "INSTANCE", None) or {}
    url = conf.get("SETTINGS_URI")
    if not url:
        raise SettingsUnavailable(
            "No settings endpoint configured (INSTANCE['SETTINGS_URI'])"
        )
    auth = getattr(settings, "AUTHENTIKATE", None) or {}
    issuer = (
        auth.get("audience")
        if isinstance(auth, dict)
        else getattr(auth, "audience", None)
    )
    if not issuer:
        raise SettingsUnavailable(
            "This instance does not know its name (AUTHENTIKATE['audience'])"
        )
    body = json.dumps({"token": token, "keys": list(keys)}).encode()
    authorization = trust.sign(
        "POST", urlparse(url).path, body, issuer=issuer, audience="lok"
    )
    return (
        url,
        {"Authorization": authorization, "Content-Type": "application/json"},
        body,
    )


def _answer(
    response: httpx.Response, keys: Sequence[str]
) -> tuple[dict[str, str | None], float]:
    if response.status_code != 200:
        raise SettingsUnavailable(
            f"Lok refused the settings (HTTP {response.status_code})"
        )
    data = response.json()
    values: dict[str, str | None] = {key: None for key in keys}
    values.update(data.get("values") or {})
    return values, float(data.get("ttl") or 0)


def _checked(
    values: dict[str, str | None], required: Sequence[str]
) -> dict[str, str | None]:
    missing = [key for key in required if values.get(key) is None]
    if missing:
        raise SettingMissing(missing)
    return values


def resolve(
    token: str, keys: Sequence[str], required: Sequence[str] = ()
) -> dict[str, str | None]:
    """The user's values for ``keys`` (None when unset).

    Raises:
        SettingMissing: If a key in ``required`` has no value.
        SettingsUnavailable: If Lok could not be asked.
    """
    who = _who(token)
    values = _cached(who, keys)
    if values is None:
        url, headers, body = _request(token, keys)
        try:
            response = httpx.post(
                url, content=body, headers=headers, timeout=TIMEOUT_SECONDS
            )
        except httpx.HTTPError as error:
            raise SettingsUnavailable(
                f"Could not ask Lok for settings: {error}"
            ) from error
        values, ttl = _answer(response, keys)
        _remember(who, values, ttl)
    return _checked(values, required)


async def aresolve(
    token: str, keys: Sequence[str], required: Sequence[str] = ()
) -> dict[str, str | None]:
    """:func:`resolve`, without blocking the event loop."""
    who = _who(token)
    values = _cached(who, keys)
    if values is None:
        url, headers, body = _request(token, keys)
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                response = await client.post(url, content=body, headers=headers)
        except httpx.HTTPError as error:
            raise SettingsUnavailable(
                f"Could not ask Lok for settings: {error}"
            ) from error
        values, ttl = _answer(response, keys)
        _remember(who, values, ttl)
    return _checked(values, required)
