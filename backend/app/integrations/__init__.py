"""Phase 8 integration registry, secure credentials and provider adapters."""

from app.integrations.providers import get_provider, list_providers, provider_registry

__all__ = ["get_provider", "list_providers", "provider_registry"]
