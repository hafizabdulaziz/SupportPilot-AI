from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./support.db"
    app_name: str = "AI Customer Support System Backend"
    app_env: str = "development"
    debug: bool = False
    api_key: str = ""  # Fail closed if not configured
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    rate_limit_per_minute: int = 60
    # Backend-only n8n integration. The browser never receives these values.
    n8n_webhook_url: str = "http://localhost:5678/webhook/support"
    # Shared secret sent to n8n in the webhook auth header. Must match the
    # n8n header-auth credential; empty means the gateway fails closed (503).
    n8n_webhook_secret: str = ""
    n8n_webhook_header_name: str = "X-SupportPilot-Webhook-Secret"
    n8n_timeout_seconds: int = 45
    # JWT signing (fail closed: must be provided via env, never hardcoded)
    jwt_secret: str = ""
    jwt_secret_min_length: int = 32
    # Access token lifetime in seconds
    jwt_access_token_expiry: int = 900
    # Refresh token lifetime in seconds (used for refresh token expiry)
    jwt_refresh_token_expiry: int = 604800
    # Token trust boundary claims (validated on every decode)
    jwt_issuer: str = "supportpilot-api"
    jwt_audience: str = "supportpilot-web"
    # Stricter rate limit for sensitive auth endpoints (login/refresh/logout/switch)
    auth_rate_limit_per_minute: int = 5
    # Optional per-account login throttle (in-memory, single process)
    login_account_rate_limit_per_minute: int = 10
    # Limit for authenticated token-processing endpoints such as /api/auth/me
    authenticated_rate_limit_per_minute: int = 120
    # Optional shared storage for multi-worker deployments (e.g. redis://...).
    # Empty means the in-memory per-process store (development/single worker).
    rate_limit_storage_uri: str = ""
    # Only enable when the API runs behind a trusted reverse proxy that
    # overwrites X-Forwarded-For. Never trust arbitrary client headers.
    trust_proxy_headers: bool = False
    # Refresh token cookie settings
    refresh_token_cookie_name: str = "refresh_token"
    cookie_secure: bool = False
    cookie_same_site: str = "Lax"
    # AI Agent Platform execution bounds (Phase 6)
    agent_timeout_seconds: float = 15.0
    agent_tool_timeout_seconds: float = 5.0
    agent_max_handoffs: int = 2
    # Knowledge Base & RAG Platform (Phase 7)
    # "hashing" is a free, fully local deterministic lexical embedding provider.
    # Set EMBEDDING_PROVIDER=ollama and EMBEDDING_MODEL=nomic-embed-text (after
    # `ollama pull nomic-embed-text`) to use a local Ollama embedding model.
    embedding_provider: str = "hashing"
    embedding_model: str = "supportpilot-hash-v1"
    hashing_embedding_dimension: int = 384
    embedding_batch_size: int = 16
    embedding_timeout_seconds: float = 20.0
    ollama_base_url: str = "http://localhost:11434"
    knowledge_rag_enabled: bool = True
    knowledge_storage_dir: str = "./knowledge_storage"
    knowledge_max_upload_bytes: int = 10 * 1024 * 1024
    knowledge_max_extracted_chars: int = 500000
    knowledge_chunk_size_chars: int = 1200
    knowledge_chunk_overlap_chars: int = 200
    knowledge_max_chunks_per_document: int = 500
    knowledge_max_pdf_pages: int = 100
    knowledge_retrieval_default_top_k: int = 5
    knowledge_retrieval_max_top_k: int = 10
    knowledge_retrieval_min_score: float = 0.25
    knowledge_max_candidates: int = 5000
    # Automation, Integrations & Workflow Platform (Phase 8)
    # Fernet key used to encrypt company integration credentials and pending
    # approval payloads at rest. Empty means credential storage/decryption
    # fails closed with a configuration error; there is no plaintext fallback.
    integration_encryption_key: str = ""
    # Comma-separated host[:port] allow-list for the outbound webhook provider.
    # Empty means the provider cannot be configured or called.
    integration_webhook_allowed_hosts: str = ""
    integration_webhook_timeout_seconds: float = 8.0
    automation_default_timeout_seconds: float = 10.0
    automation_max_retries: int = 2
    automation_max_chain_depth: int = 3
    automation_approval_ttl_hours: int = 24
    # Inbound webhook security bounds.
    webhook_max_body_bytes: int = 64 * 1024
    webhook_timestamp_tolerance_seconds: int = 300

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def allowed_webhook_hosts(self) -> list[str]:
        return [
            host.strip().lower()
            for host in self.integration_webhook_allowed_hosts.split(",")
            if host.strip()
        ]

    def security_configuration_problems(self) -> list[str]:
        """Returns a list of unsafe configuration problems (no secret values)."""
        problems: list[str] = []
        if not self.jwt_secret:
            problems.append("JWT_SECRET is not set")
        elif len(self.jwt_secret) < self.jwt_secret_min_length:
            problems.append(
                f"JWT_SECRET is shorter than {self.jwt_secret_min_length} characters"
            )
        if not self.jwt_issuer.strip():
            problems.append("JWT_ISSUER is not set")
        if not self.jwt_audience.strip():
            problems.append("JWT_AUDIENCE is not set")
        if not self.refresh_token_cookie_name.strip():
            problems.append("REFRESH_TOKEN_COOKIE_NAME is not set")
        if self.cookie_same_site.strip().lower() not in ("lax", "strict", "none"):
            problems.append("COOKIE_SAME_SITE must be one of Lax, Strict or None")
        if self.cookie_same_site.strip().lower() == "none" and not self.cookie_secure:
            problems.append("COOKIE_SAME_SITE=None requires COOKIE_SECURE=true")
        if self.is_production() and not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true when APP_ENV=production")
        if self.is_production() and "*" in self.allowed_origins():
            problems.append("CORS_ORIGINS must not contain '*' when APP_ENV=production")
        if (
            self.is_production()
            and self.n8n_webhook_url.strip()
            and not self.n8n_webhook_secret
        ):
            problems.append("N8N_WEBHOOK_SECRET is not set")
        if self.is_production() and not self.integration_encryption_key:
            problems.append("INTEGRATION_ENCRYPTION_KEY is not set")
        return problems


def validate_startup_configuration() -> list[str]:
    """Fail closed in production; warn in development.

    Production refuses to start with an unsafe authentication configuration.
    Development may start (so non-auth work is still possible) but the auth
    endpoints return 503 instead of leaking an internal 500.
    """
    problems = settings.security_configuration_problems()
    if problems and settings.is_production():
        raise RuntimeError(
            "Unsafe security configuration: " + "; ".join(problems)
        )
    return problems


settings = Settings()
