from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./support.db"
    app_name: str = "AI Customer Support System Backend"
    debug: bool = False
    api_key: str = ""  # Fail closed if not configured

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
