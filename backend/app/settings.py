from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
        hide_input_in_errors=True,
    )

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
