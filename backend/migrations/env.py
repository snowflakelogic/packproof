from alembic import context
from alembic.util import CommandError
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.database import DatabaseUnavailable, get_engine
from app.models import Base


def include_name(name, type_, parent_names):
    return type_ != "schema" or name == "packproof"


def run_migrations():
    # Keep version tracking and DDL in one transaction outside managed schemas.
    with get_engine().begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '5s'"))
        inspector = inspect(connection)
        if not inspector.has_schema("packproof"):
            connection.execute(text("CREATE SCHEMA packproof"))
        elif not inspector.has_table("alembic_version", schema="packproof"):
            raise CommandError("Refusing to adopt an unmanaged packproof schema.")

        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            version_table_schema="packproof",
            include_schemas=True,
            include_name=include_name,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise CommandError("Use a live connection for schema ownership checks.")

try:
    run_migrations()
except (DatabaseUnavailable, SQLAlchemyError) as exc:
    raise CommandError(f"Migration failed ({type(exc).__name__}).") from None
