from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str | None = None
    mongodb_database: str = "attha"
    jwt_secret: str | None = None
    jwt_issuer: str = "attha.ai"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    bcrypt_rounds: int = 12
    login_rate_limit: str = "5/minute"
    web_origin: str = "http://localhost:5173"
    cookie_secure: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True


settings = Settings()
