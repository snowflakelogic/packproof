from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
        hide_input_in_errors=True,
    )


class WebSettings(Environment):
    model_config = SettingsConfigDict(env_ignore_empty=True)
    frontend_origin: str | None = None

    @field_validator("frontend_origin")
    @classmethod
    def exact_https_origin(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = HttpUrl(value)
        if (
            parsed.scheme != "https"
            or not parsed.host
            or "*" in parsed.host
            or parsed.username
            or parsed.password
            or parsed.path != "/"
            or parsed.query is not None
            or parsed.fragment is not None
            or str(parsed) != value + "/"
        ):
            raise ValueError("Use one exact HTTPS origin without a trailing slash")
        return value


class AuthSettings(Environment):
    supabase_url: str = Field(
        pattern=r"^https://[a-z0-9-]+\.supabase\.co/?$", repr=False
    )

    @property
    def issuer(self) -> str:
        return self.supabase_url.rstrip("/") + "/auth/v1"


class AdminSettings(AuthSettings):
    supabase_secret_key: SecretStr = Field(min_length=1)


class StorageSettings(AdminSettings):
    supabase_storage_bucket: str = Field(default="artworks", pattern=r"^artworks$")
    model_config = SettingsConfigDict(env_ignore_empty=True)


class ExtractionSettings(Environment):
    model_config = SettingsConfigDict(env_ignore_empty=True)
    gemini_api_key: SecretStr | None = Field(default=None, repr=False)
    gemini_model: str = Field(
        default="gemini-3.1-flash-lite", pattern=r"^gemini-[a-z0-9.-]{1,64}$"
    )
    tesseract_cmd: str | None = None


class Settings(Environment):
    db_host: str = Field(min_length=1, repr=False)
    db_port: int = Field(ge=1, le=65535)
    db_name: str = Field(min_length=1, repr=False)
    db_user: str = Field(min_length=1, repr=False)
    db_password: SecretStr = Field(min_length=1)
    db_sslmode: Literal["require", "verify-ca", "verify-full"]

    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"sslmode": self.db_sslmode},
        )
