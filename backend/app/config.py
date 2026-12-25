import ipaddress
from typing import List, Union
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_VALID_APP_ENVS = {"development", "test", "production"}
_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_VALID_LOG_FORMATS = {"text", "json"}
_REDIS_STORAGE_SCHEMES = {
    "redis",
    "rediss",
    "redis+unix",
    "valkey",
    "valkeys",
    "valkey+unix",
}


class Settings(BaseSettings):
    database_url: str = "sqlite:///./support.db"
    app_name: str = "AI Customer Support System Backend"
    app_env: str = "development"
    debug: bool = False
    # Development/test convenience table creation. Production always uses
    # Alembic and never creates tables implicitly; PostgreSQL tests disable
    # this too so their schema comes exclusively from Alembic migrations.
    schema_auto_create: bool = True
    # Observability
    log_level: str = "INFO"
    log_format: str = "text"  # text (readable dev) | json (structured production)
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
    # Secure, single-use access invitations (registration/company onboarding).
    invitation_ttl_hours: int = 168

    # --- Customer platform (separate identity from company staff) ---
    # Email verification for self-service customer registration.
    customer_otp_ttl_minutes: int = 15
    customer_otp_resend_cooldown_seconds: int = 60
    customer_otp_max_sends_per_hour: int = 5
    customer_otp_max_attempts: int = 5
    customer_refresh_cookie_name: str = "supportpilot_customer_refresh"
    # SMTP delivery for verification codes. Empty host means email delivery is
    # unavailable and registration fails honestly instead of pretending.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = 10.0
    # Limit for authenticated token-processing endpoints such as /api/auth/me
    authenticated_rate_limit_per_minute: int = 120
    # Optional shared storage for multi-worker deployments (e.g. redis://...).
    # Empty means the in-memory per-process store (development/single worker).
    rate_limit_storage_uri: str = ""
    # When true, production refuses to start unless a shared Redis/Valkey store
    # is configured, and runtime in-memory fallback is disabled.
    rate_limit_require_shared_storage: bool = False
    # In-memory fallback for development/test when a shared store is
    # unreachable. Never used when shared storage is required, nor in
    # production when a shared store URI is configured.
    rate_limit_in_memory_fallback: bool = True
    # Only enable when the API runs behind a trusted reverse proxy that
    # overwrites X-Forwarded-For. Never trust arbitrary client headers.
    trust_proxy_headers: bool = False
    # Comma-separated proxy IPs/CIDRs allowed to supply X-Forwarded-For.
    # When empty, forwarded headers are ignored even if trust_proxy_headers is
    # enabled (fail closed against header spoofing).
    trusted_proxy_ips: str = ""
    # Refresh token cookie settings
    refresh_token_cookie_name: str = "refresh_token"
    cookie_secure: bool = False
    cookie_same_site: str = "Lax"
    # AI Agent Platform execution bounds (Phase 6)
    agent_timeout_seconds: float = 15.0
    agent_tool_timeout_seconds: float = 5.0
    agent_max_handoffs: int = 2
    # Real server-side LLM provider for conversational responses. The browser
    # never receives the provider URL, API key or credentials. Supported:
    # - ollama: local/self-hosted Ollama; models resolved from installed tags.
    # - gemini: Google Gemini API using backend-only GEMINI_API_KEY (free tier).
    llm_provider: str = "ollama"
    llm_model: str = ""
    llm_model_preferences: str = (
        "llama3.2:3b,llama3.2:latest,llama3.2:1b-instruct-q4_K_M"
    )
    # Public production AI via Google Generative Language API (backend-only key).
    # Leave GEMINI_API_KEY empty to fail honestly instead of fabricating AI.
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_model_preferences: str = (
        "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.5-flash,gemini-flash-latest"
    )
    llm_temperature: float = 0.3
    llm_max_output_tokens: int = 512
    llm_timeout_seconds: float = 90.0
    llm_health_timeout_seconds: float = 5.0
    llm_context_messages: int = 20
    llm_max_context_chars: int = 12000
    llm_max_parameters_b: float = 8.0
    # How long Ollama keeps the selected chat model resident between requests.
    # A cold load on CPU-only hardware costs ~10s; keeping it warm trades RAM
    # for much lower first-response latency. Ollama duration syntax ("30m").
    llm_keep_alive: str = "30m"
    # Shorter bounds for the customer-facing support and discovery assistants.
    # Local CPU inference is slow; concise prompts and answers with a clear
    # timeout avoid the browser waiting indefinitely on long generations.
    # The output token limit stays at 180 (unchanged generation limit); the
    # timeout bounds match the portal's documented 70-second support default.
    # The model generation settings (temperature, max_output_tokens,
    # keep_alive and model preferences above) are unchanged.
    llm_support_max_output_tokens: int = 180
    llm_support_timeout_seconds: float = 70.0
    llm_stream_timeout_seconds: float = 70.0
    # Optional web search (free/self-hosted SearXNG). Empty provider disables
    # the capability; the browser never receives the search URL.
    web_search_provider: str = ""
    searxng_base_url: str = ""
    web_search_timeout_seconds: float = 8.0
    web_search_max_results: int = 5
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

    @field_validator("app_env")
    @classmethod
    def _validate_app_env(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in _VALID_APP_ENVS:
            raise ValueError(
                "APP_ENV must be one of development, test or production"
            )
        return normalized

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = (value or "").strip().upper()
        if normalized not in _VALID_LOG_LEVELS:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return normalized

    @field_validator("log_format")
    @classmethod
    def _validate_log_format(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in _VALID_LOG_FORMATS:
            raise ValueError("LOG_FORMAT must be text or json")
        return normalized

    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    def trusted_proxy_networks(self) -> List[Union[ipaddress.IPv4Network, ipaddress.IPv6Network]]:
        """Parses TRUSTED_PROXY_IPS; invalid entries are ignored (fail closed)."""
        networks: List[Union[ipaddress.IPv4Network, ipaddress.IPv6Network]] = []
        for entry in (self.trusted_proxy_ips or "").split(","):
            cleaned = entry.strip()
            if not cleaned:
                continue
            try:
                networks.append(ipaddress.ip_network(cleaned, strict=False))
            except ValueError:
                continue
        return networks

    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def allowed_webhook_hosts(self) -> list[str]:
        return [
            host.strip().lower()
            for host in self.integration_webhook_allowed_hosts.split(",")
            if host.strip()
        ]

    def rate_limit_storage_problems(self) -> list[str]:
        """Validates rate-limit storage configuration without leaking the URI."""
        problems: list[str] = []
        uri = (self.rate_limit_storage_uri or "").strip()
        scheme = ""
        if uri:
            try:
                parsed = urlparse(uri)
                _ = parsed.port
            except ValueError:
                parsed = None
                problems.append("RATE_LIMIT_STORAGE_URI is malformed")
            if parsed is not None:
                scheme = (parsed.scheme or "").lower()
                if scheme not in _REDIS_STORAGE_SCHEMES and scheme != "memory":
                    problems.append(
                        "RATE_LIMIT_STORAGE_URI must use redis://, rediss:// or a supported shared backend"
                    )
                elif scheme in {"redis", "rediss", "valkey", "valkeys"} and not parsed.hostname:
                    problems.append("RATE_LIMIT_STORAGE_URI is missing a host")
        if self.rate_limit_require_shared_storage:
            if not uri:
                problems.append(
                    "RATE_LIMIT_STORAGE_URI is required when RATE_LIMIT_REQUIRE_SHARED_STORAGE is enabled"
                )
            elif scheme not in _REDIS_STORAGE_SCHEMES:
                problems.append(
                    "RATE_LIMIT_REQUIRE_SHARED_STORAGE requires a Redis/Valkey storage URI"
                )
        return problems

    def security_configuration_problems(self) -> list[str]:
        """Returns a list of unsafe configuration problems (no secret values)."""
        problems: list[str] = []
        problems.extend(self.rate_limit_storage_problems())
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
        if self.trust_proxy_headers and not self.trusted_proxy_ips.strip():
            problems.append(
                "TRUSTED_PROXY_IPS must be set when TRUST_PROXY_HEADERS is enabled"
            )
        for entry in (self.trusted_proxy_ips or "").split(","):
            cleaned = entry.strip()
            if not cleaned:
                continue
            try:
                ipaddress.ip_network(cleaned, strict=False)
            except ValueError:
                problems.append("TRUSTED_PROXY_IPS contains an invalid IP or CIDR entry")
                break
        return problems

    def production_warnings(self) -> list[str]:
        """Non-fatal production readiness warnings (never contain secret values)."""
        warnings: list[str] = []
        if not self.is_production():
            return warnings
        if not self.rate_limit_storage_uri.strip():
            warnings.append(
                "RATE_LIMIT_STORAGE_URI is not set: in-memory rate limits are "
                "per-process and do not protect multi-worker deployments"
            )
        elif self.rate_limit_storage_uri.strip():
            try:
                storage_scheme = (
                    urlparse(self.rate_limit_storage_uri.strip()).scheme or ""
                ).lower()
            except ValueError:
                storage_scheme = ""
            if storage_scheme == "memory":
                warnings.append(
                    "RATE_LIMIT_STORAGE_URI uses in-memory storage: rate limits are "
                    "per-process and do not protect multi-worker deployments"
                )
        if self.database_url.strip().lower().startswith("sqlite"):
            warnings.append(
                "DATABASE_URL uses SQLite: use PostgreSQL for multi-worker "
                "production deployments (SQLite remains supported for single-process)"
            )
        if not self.api_key.strip():
            warnings.append(
                "API_KEY is not set: the internal /api/support/context endpoint "
                "will fail closed"
            )
        if not self.smtp_host.strip() or not self.smtp_from_email.strip():
            warnings.append(
                "SMTP is not configured: customer email verification and "
                "self-service signup will return a configuration error"
            )
        elif self.smtp_use_ssl and self.smtp_use_tls:
            warnings.append(
                "SMTP_USE_SSL takes precedence over SMTP_USE_TLS: set only the "
                "one your provider requires"
            )
        n8n_url = self.n8n_webhook_url.strip().lower()
        if "localhost" in n8n_url or "127.0.0.1" in n8n_url:
            warnings.append(
                "N8N_WEBHOOK_URL points at localhost: confirm n8n is reachable "
                "from the backend process/container"
            )
        return warnings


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
