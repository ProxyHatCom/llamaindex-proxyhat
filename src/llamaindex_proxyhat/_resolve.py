"""Credential resolution for llamaindex-proxyhat.

Mirrors the other ProxyHat integrations: explicit options win over environment
variables. Either an API key (which auto-selects an active residential sub-user
via the official ``proxyhat`` SDK) or an explicit gateway ``username`` +
``password`` pair. Everything except the sub-user lookup is offline.
"""

from __future__ import annotations

import os

from proxyhat import ProxyHat

# Targeting knobs shared across ProxyHat integrations.
TARGETING_KEYS = ("country", "region", "city", "sticky", "filter")


def _is_usable(user: object) -> bool:
    """True if a sub-user can authenticate and still has traffic.

    Only ``lifecycle_status == "active"`` sub-users authenticate (an empty/missing
    status is treated as active), a ``provisioning`` one 401s until the proxy is
    registered, and a suspended one is refused. A traffic cap only applies when
    ``is_traffic_limited`` is set; then ``traffic_limit == 0`` means *no* traffic
    (never "unlimited") and the sub-user is spent once ``used_traffic >= traffic_limit``.
    """
    if getattr(user, "suspended_at", None) or getattr(user, "provisioning", False):
        return False
    if getattr(user, "lifecycle_status", None) not in (None, "", "active"):
        return False
    if getattr(user, "is_traffic_limited", False):
        return getattr(user, "used_traffic", 0) < getattr(user, "traffic_limit", 0)
    return True


def require_region_for_city(region: str | None, city: str | None) -> None:
    """Raise ``ValueError`` if a city is requested without a region.

    The gateway cannot resolve ``-city-`` without a ``-region-`` token, so the
    request would fail (or silently widen) upstream. Fail early with a clear message.
    """
    if city and not region:
        raise ValueError(
            "city targeting needs a region: pass region=... together with city=... "
            '(e.g. region="california", city="los_angeles").'
        )


def resolve_credentials(
    *,
    api_key: str | None = None,
    username: str | None = None,
    password: str | None = None,
    sub_user: str | None = None,
) -> tuple[str, str]:
    """Resolve a gateway ``(proxy_username, proxy_password)`` pair.

    Options win over environment variables (``PROXYHAT_API_KEY``,
    ``PROXYHAT_USERNAME``, ``PROXYHAT_PASSWORD``, ``PROXYHAT_SUBUSER``). Explicit
    ``username`` + ``password`` skip the API entirely; otherwise an ``api_key``
    auto-selects an active sub-user with remaining traffic.
    """
    api_key = api_key or os.environ.get("PROXYHAT_API_KEY")
    username = username or os.environ.get("PROXYHAT_USERNAME")
    password = password or os.environ.get("PROXYHAT_PASSWORD")
    sub_user = sub_user or os.environ.get("PROXYHAT_SUBUSER")

    if username and password:
        return username, password
    if api_key:
        return _resolve_sub_user(api_key, sub_user)
    raise ValueError("llamaindex-proxyhat: set PROXYHAT_API_KEY, or PROXYHAT_USERNAME + PROXYHAT_PASSWORD.")


def _resolve_sub_user(api_key: str, want: str | None) -> tuple[str, str]:
    users = ProxyHat(api_key=api_key).sub_users.list()
    usable = [u for u in users if _is_usable(u)]
    if want:
        chosen = next((u for u in users if u.uuid == want or u.name == want), None)
    else:
        chosen = usable[0] if usable else None
    if chosen is None or not chosen.proxy_username or not chosen.proxy_password:
        raise ValueError("llamaindex-proxyhat: no usable ProxyHat sub-user found (suspended or out of traffic).")
    return chosen.proxy_username, chosen.proxy_password
