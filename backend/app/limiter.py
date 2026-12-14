from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings


def client_ip_key(request) -> str:
    """Rate-limit key.

    Forwarded headers are only trusted when explicitly enabled for a trusted
    reverse proxy. Otherwise a client could spoof X-Forwarded-For to reset its
    bucket. When enabled, the proxy must overwrite (not append to) the header.
    """
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
    return get_remote_address(request)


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
