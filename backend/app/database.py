from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.settings import Settings


class DatabaseUnavailable(Exception):
    """Safe boundary for infrastructure errors."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    try:
        return create_engine(
            Settings().database_url(),
            pool_size=2,
            max_overflow=0,
            pool_timeout=5,
            pool_pre_ping=True,
            pool_recycle=600,
            hide_parameters=True,
            connect_args={"connect_timeout": 8, "prepare_threshold": None},
        )
    except SettingsError, ValidationError, SQLAlchemyError, OSError, ValueError:
        raise DatabaseUnavailable("Database configuration unavailable") from None


def get_session() -> Iterator[Session]:
    """One read-only transaction per API request. Imports use a separate session."""
    try:
        with Session(get_engine()) as session:
            session.connection(execution_options={"postgresql_readonly": True})
            yield session
    except DatabaseUnavailable, SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None


class ErrorResponse(BaseModel):
    detail: str


DatabaseSession = Annotated[Session, Depends(get_session)]
unavailable = {503: {"model": ErrorResponse, "description": "Database unavailable"}}
