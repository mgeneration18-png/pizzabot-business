import asyncio
import os

from alembic import context
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlalchemy.pool import NullPool

config = context.config
target_metadata = None  # Revisions are reviewed/manual; autogenerate is intentionally disabled.
migration_url = os.getenv("PIZZABOT_MIGRATION_DATABASE_URL", "").strip()
if not migration_url:
    raise RuntimeError(
        "Set PIZZABOT_MIGRATION_DATABASE_URL explicitly; migrations never choose a database implicitly."
    )
config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))


def run_migrations_offline():
    context.configure(
        url=migration_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=migration_url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online():
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=NullPool,
    )
    if connectable.dialect.name == "sqlite":
        @event.listens_for(connectable.sync_engine, "connect")
        def _allow_batch_rebuilds(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=OFF")
            cursor.close()

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
