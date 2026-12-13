from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./support.db"
    app_name: str = "AI Customer Support System Backend"
    debug: bool = False
    api_key: str = ""  # Fail closed if not configured
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    rate_limit_per_minute: int = 60
    n8n_webhook_url: str = "http://localhost:5678/webhook/support"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
