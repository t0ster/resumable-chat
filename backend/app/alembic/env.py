"""Alembic environment: migrates the app's SQLModel tables.

The URL is settings.SQLALCHEMY_DATABASE_URI unless the caller passes one in
`config.attributes["url"]` (the tests do, for their own database).
LangGraph's checkpoint tables are created by AsyncPostgresSaver.setup(), not
here: autogenerate ignores tables that aren't in SQLModel.metadata.
"""

from alembic import context
from alembic.runtime.environment import NameFilterParentNames, NameFilterType
from sqlalchemy import create_engine
from sqlmodel import SQLModel

import app.models  # noqa: F401 # pyright: ignore[reportUnusedImport]
from app.core.config import settings

config = context.config
target_metadata = SQLModel.metadata


def include_name(
    name: str | None,
    type_: NameFilterType,
    parent_names: NameFilterParentNames,  # noqa: ARG001
) -> bool:
    if type_ == "table":
        return name in target_metadata.tables
    return True


def get_url() -> str:
    url = config.attributes.get("url")
    return str(url) if url else str(settings.SQLALCHEMY_DATABASE_URI)


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        include_name=include_name,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(get_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_name=include_name,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
