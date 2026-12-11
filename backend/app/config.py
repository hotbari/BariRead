from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경변수(또는 backend/.env)에서 읽는 앱 설정."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bariread"
    # Supabase JWT Secret은 32자 이상이다. 비어 있거나 짧으면 기동 시점에 실패시킨다.
    supabase_jwt_secret: SecretStr = Field(min_length=32)
    # 쉼표로 구분한 origin 목록. 예: "http://localhost:3000,https://app.example.com"
    cors_origins: str = "http://localhost:3000"

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Supabase 대시보드가 주는 postgres:// 또는 postgresql:// URL을 psycopg 3 드라이버로 맞춘다.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
