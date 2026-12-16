import ipaddress
from typing import Optional
from urllib.parse import urlparse

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

_SHARED_STORAGE_SCHEMES = {
    "redis",
    "rediss",
    "redis+unix",
    "valkey",
    "valkeys",
    "valkey+unix",
}


def _trusted_forwarded_ip(request):
    """Returns X-Forwarded-For's first hop only from a configured proxy.

    Fails closed: if TRUSTED_PROXY_IPS is empty or the direct peer is not in a
    configured network, forwarded headers are ignored entirely so a client
    cannot spoof its address and reset its rate-limit bucket.
    """
    if not settings.trust_proxy_headers:
        return None
    networks = settings.trusted_proxy_networks()
    if not networks:
        return None
    direct = request.client.host if getattr(request, "client", None) else ""
    try:
        peer = ipaddress.ip_address(str(direct))
    except ValueError:
        return None
    if not any(peer in network for network in networks):
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return None
    # Walk right-to-left and skip trusted proxy hops. The rightmost untrusted
    # address is the one appended by our proxy; attacker-supplied entries on
    # the left cannot spoof the rate-limit key.
    for entry in reversed([part.strip() for part in forwarded.split(",") if part.strip()]):
        try:
            address = ipaddress.ip_address(entry)
        except ValueError:
            return None
        if any(address in network for network in networks):
            continue
        return str(address)
    return None


def client_ip_key(request) -> str:
    """Rate-limit key (trusted proxy aware, spoof resistant)."""
    forwarded = _trusted_forwarded_ip(request)
    if forwarded:
        return forwarded
    return get_remote_address(request) or "unknown"


def _validated_storage_uri(storage_uri: str) -> Optional[str]:
    """Returns a supported storage URI or None for the in-memory default.

    Raises ValueError with a secret-free message for unsupported schemes.
    """
    cleaned = (storage_uri or "").strip()
    if not cleaned:
        return None
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port  # accessing .port validates malformed ports/IPv6 URLs
    except ValueError:
        raise ValueError("Invalid RATE_LIMIT_STORAGE_URI: malformed URI") from None
    scheme = (parsed.scheme or "").lower()
    if scheme == "memory":
        return None
    if scheme not in _SHARED_STORAGE_SCHEMES:
        raise ValueError(
            "Invalid RATE_LIMIT_STORAGE_URI: supported schemes are redis://, rediss://, valkey:// or memory://"
        )
    if scheme in {"redis", "rediss", "valkey", "valkeys"} and not parsed.hostname:
        raise ValueError("Invalid RATE_LIMIT_STORAGE_URI: host is missing")
    return cleaned


def in_memory_fallback_allowed(storage_uri: Optional[str]) -> bool:
    """Only allowed for explicitly configured development/test fallback use.

    Production with a shared store never silently falls back to per-process
    memory, and RATE_LIMIT_REQUIRE_SHARED_STORAGE always disables fallback.
    """
    if not settings.rate_limit_in_memory_fallback:
        return False
    if settings.rate_limit_require_shared_storage:
        return False
    if settings.is_production() and storage_uri:
        return False
    return True


def build_limiter(
    *,
    storage_uri: Optional[str] = None,
    key_func=client_ip_key,
    in_memory_fallback_enabled: Optional[bool] = None,
) -> Limiter:
    """Build a slowapi Limiter using the configured shared storage policy.

    Passing ``storage_uri=None`` uses RATE_LIMIT_STORAGE_URI from settings.
    Pass an explicit string (including "") to override for tests/tools.
    """
    configured = settings.rate_limit_storage_uri if storage_uri is None else storage_uri
    uri = _validated_storage_uri(configured)
    fallback = (
        in_memory_fallback_allowed(uri)
        if in_memory_fallback_enabled is None
        else bool(in_memory_fallback_enabled)
    )
    return Limiter(
        key_func=key_func,
        storage_uri=uri or "memory://",
        storage_options={"wrap_exceptions": True},
        in_memory_fallback_enabled=fallback,
        headers_enabled=False,
        swallow_errors=False,
    )


# Shared limiter instance. Kept in its own module so endpoint modules
# (e.g. auth routes) can use the same limiter without circular imports.
#
# storage_uri defaults to the in-memory per-process store. For multi-worker
# deployments configure RATE_LIMIT_STORAGE_URI (for example redis://...) so
# limits are shared; in-memory storage is deliberately not presented as
# distributed.
limiter = build_limiter()
