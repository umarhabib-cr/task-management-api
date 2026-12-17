from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Task Management API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite+pysqlite:///:memory:"
    jwt_secret_key: str = "local-development-secret-change-before-deploy-123456789"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    cors_origins: str = "http://localhost:3000"
    rate_limit_per_minute: int = Field(default=120, ge=1, le=10000)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.environment.lower() == "production":
            if (
                len(self.jwt_secret_key) < 32
                or self.jwt_secret_key.startswith("replace-this")
                or self.jwt_secret_key in {
                    "development-only-change-me",
                    "local-development-secret-change-before-deploy-123456789",
                }
            ):
                raise ValueError("Production requires a unique JWT_SECRET_KEY of at least 32 characters")
            if not self.database_url.startswith("postgresql"):
                raise ValueError("Production requires a PostgreSQL DATABASE_URL")
            origins = self.cors_origin_list
            if not origins:
                raise ValueError("Production requires at least one explicit CORS_ORIGINS entry")
            for origin in origins:
                parsed = urlsplit(origin)
                if parsed.scheme != "https" or not parsed.netloc or parsed.path:
                    raise ValueError("Production CORS_ORIGINS must contain explicit HTTPS origins without paths")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
