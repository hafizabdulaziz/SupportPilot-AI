import ipaddress

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings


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


# Shared limiter instance. Kept in its own module so endpoint modules
# (e.g. auth routes) can use the same limiter without circular imports.
#
# storage_uri defaults to the in-memory per-process store. For multi-worker
# deployments configure RATE_LIMIT_STORAGE_URI (for example redis://...) so
# limits are shared; in-memory storage is deliberately not presented as
# distributed.
limiter = Limiter(
    key_func=client_ip_key,
    storage_uri=settings.rate_limit_storage_uri or None,
    in_memory_fallback_enabled=True,
    headers_enabled=False,
)
