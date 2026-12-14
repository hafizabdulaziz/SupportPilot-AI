from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./support.db"
    app_name: str = "AI Customer Support System Backend"
    debug: bool = False
    api_key: str = ""  # Fail closed if not configured
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    rate_limit_per_minute: int = 60
    n8n_webhook_url: str = "http://localhost:5678/webhook/support"
    # JWT signing (fail closed: must be provided via env, never hardcoded)
    jwt_secret: str = ""
    # Access token lifetime in seconds
    jwt_access_token_expiry: int = 900
    # Refresh token lifetime in seconds (used for refresh token expiry)
    jwt_refresh_token_expiry: int = 604800
    # Stricter rate limit for sensitive auth endpoints (login/refresh/logout)
    auth_rate_limit_per_minute: int = 5
    # Refresh token cookie settings
    refresh_token_cookie_name: str = "refresh_token"
    cookie_secure: bool = False
    cookie_same_site: str = "Lax"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
