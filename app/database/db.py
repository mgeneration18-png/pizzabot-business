from pathlib import Path

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, MetaData,
    Numeric, String, Table, Text, UniqueConstraint, CheckConstraint, event, inspect, text,
)
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import ADMIN_ID, DATABASE_PATH, DATABASE_URL


metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("telegram_id", BigInteger, unique=True, nullable=False),
    # Legacy PII columns remain nullable for downgrade compatibility. New PII
    # is written to tenant_user_profiles.
    Column("full_name", Text),
    Column("phone", Text),
    Column("address", Text),
    Column("language", String(2), server_default=text("'ru'")),
    Column("created_at", DateTime, server_default=text("CURRENT_TIMESTAMP")),
)

tenants = Table(
    "tenants", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("slug", String(80), nullable=False, unique=True),
    Column("display_name", String(255), nullable=False),
    Column("status", String(20), nullable=False, server_default=text("'active'")),
    Column("is_test", Boolean, nullable=False, server_default=text("FALSE")),
    Column("created_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)

tenant_settings = Table(
    "tenant_settings", metadata,
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
    Column("currency", String(3), nullable=False, server_default=text("'UZS'")),
    Column("default_language", String(2), nullable=False, server_default=text("'ru'")),
    Column("contact_name", String(255)), Column("contact_phone", String(80)),
    Column("contact_address", Text), Column("manager_chat_id", String(80)),
    Column("mini_app_url", Text),
    Column("updated_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)

tenant_bot_bindings = Table(
    "tenant_bot_bindings", metadata,
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
    Column("telegram_bot_id", BigInteger, unique=True), Column("username", String(64)),
    Column("token_secret_ref", String(500), nullable=False), Column("webhook_secret_ref", String(500)),
    Column("update_mode", String(16), nullable=False, server_default=text("'polling'")),
    Column("is_active", Boolean, nullable=False, server_default=text("TRUE")),
    Column("connected_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)

tenant_members = Table(
    "tenant_members", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
    Column("telegram_user_id", BigInteger, nullable=False), Column("role", String(20), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("TRUE")),
    Column("created_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
    UniqueConstraint("tenant_id", "telegram_user_id", name="uq_tenant_member_user"),
    CheckConstraint("role IN ('owner','admin','manager','support')", name="ck_tenant_member_role"),
)

tenant_user_profiles = Table(
    "tenant_user_profiles", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("full_name", Text), Column("phone", Text), Column("address", Text),
    Column("language", String(2), nullable=False, server_default=text("'ru'")),
    Column("created_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
    UniqueConstraint("tenant_id", "user_id", name="uq_tenant_user_profile"),
)

menu = Table(
    "menu", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, server_default=text("1")),
    Column("name", String(255), nullable=False),
    Column("description", Text),
    Column("price", Numeric(12, 2), nullable=False),
    Column("category", String(40), server_default=text("'pizza'")),
    Column("is_available", Boolean, server_default=text("TRUE")),
    Column("photo_path", Text),
    UniqueConstraint("tenant_id", "id", name="uq_menu_tenant_id"),
)

orders = Table(
    "orders", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, server_default=text("1")),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("total_price", Numeric(12, 2), nullable=False),
    Column("address", Text),
    Column("payment_method", String(80)),
    Column("status", String(40), server_default=text("'Новый'")),
    Column("delivery_type", String(20), server_default=text("'delivery'")),
    Column("created_at", DateTime, server_default=text("CURRENT_TIMESTAMP")),
    UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
)

order_items = Table(
    "order_items", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, server_default=text("1")),
    Column("order_id", Integer, ForeignKey("orders.id"), nullable=False),
    Column("menu_id", Integer, ForeignKey("menu.id"), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("price", Numeric(12, 2), nullable=False),
)

tenant_audit_log = Table(
    "tenant_audit_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
    Column("actor_telegram_id", BigInteger), Column("action", String(100), nullable=False),
    Column("object_type", String(80), nullable=False), Column("object_id", String(100)),
    Column("details_json", Text), Column("created_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)

api_idempotency = Table(
    "api_idempotency", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
    Column("telegram_user_id", BigInteger, nullable=False), Column("idempotency_key", String(128), nullable=False),
    Column("request_hash", String(64), nullable=False), Column("response_json", Text, nullable=False),
    Column("expires_at", DateTime, nullable=False), Column("created_at", DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
    UniqueConstraint("tenant_id", "telegram_user_id", "idempotency_key", name="uq_api_idempotency_scope"),
)

TABLES = (users, tenants, tenant_settings, tenant_bot_bindings, tenant_members, tenant_user_profiles,
          menu, orders, order_items, tenant_audit_log, api_idempotency)


def _database_url():
    if DATABASE_URL:
        url = make_url(DATABASE_URL)
        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+asyncpg")
        elif url.drivername == "sqlite":
            url = url.set(drivername="sqlite+aiosqlite")
        connect_args = {}
        sslmode = url.query.get("sslmode")
        if url.get_backend_name() == "postgresql":
            query = dict(url.query)
            query.pop("sslmode", None)
            # Neon also includes channel_binding=require, which asyncpg does not accept.
            query.pop("channel_binding", None)
            url = url.set(query=query)
            if sslmode and sslmode not in {"disable", "allow", "prefer"}:
                connect_args["ssl"] = "require"
        return url, connect_args

    sqlite_path = Path(DATABASE_PATH).expanduser().resolve()
    return make_url(f"sqlite+aiosqlite:///{sqlite_path.as_posix()}"), {"timeout": 30}


_url, _connect_args = _database_url()
engine = create_async_engine(
    _url,
    pool_pre_ping=True,
    connect_args=_connect_args,
)
tenant_schema_ready = None

if engine.dialect.name == "sqlite":
    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _migrate_legacy_columns(sync_connection):
    inspector = inspect(sync_connection)
    migrations = {
        "users": {"language": "VARCHAR(2) DEFAULT 'ru'"},
        "menu": {"photo_path": "TEXT"},
        "orders": {"delivery_type": "VARCHAR(20) DEFAULT 'delivery'"},
    }
    for table_name, columns in migrations.items():
        if not inspector.has_table(table_name):
            continue
        existing = {column["name"] for column in inspector.get_columns(table_name)}
        for column_name, definition in columns.items():
            if column_name not in existing:
                sync_connection.execute(text(
                    f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
                ))


async def create_tables():
    global tenant_schema_ready
    async with engine.begin() as connection:
        business_tables = {"users", "menu", "orders", "order_items"}
        table_names = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
        present = business_tables.intersection(table_names)
        if present:
            missing_scope = []
            for name in ("menu", "orders", "order_items"):
                if name in present:
                    columns = await connection.run_sync(lambda conn, n=name: inspect(conn).get_columns(n))
                    if "tenant_id" not in {col["name"] for col in columns}:
                        missing_scope.append(name)
            if missing_scope or "tenants" not in table_names:
                # Keep the existing single-tenant bot usable until the owner
                # schedules and applies the reviewed migration on a backup.
                await connection.run_sync(_migrate_legacy_columns)
                tenant_schema_ready = False
                print("Legacy single-tenant database detected; tenant migration is pending.")
                return
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(_migrate_legacy_columns)
        await connection.execute(text(
            "INSERT INTO tenants (id, slug, display_name, status, is_test) "
            "VALUES (1, 'pizzabot', 'PizzaBot', 'active', TRUE) "
            "ON CONFLICT (id) DO NOTHING"
        ))
        if ADMIN_ID:
            await connection.execute(text(
                "INSERT INTO tenant_members (tenant_id, telegram_user_id, role, is_active) "
                "VALUES (1, :admin_id, 'owner', TRUE) "
                "ON CONFLICT (tenant_id, telegram_user_id) DO UPDATE SET role = 'owner', is_active = TRUE"
            ), {"admin_id": ADMIN_ID})
        tenant_schema_ready = True
        await connection.execute(text(
            "INSERT INTO tenant_settings (tenant_id, currency, default_language) "
            "VALUES (1, 'UZS', 'ru') ON CONFLICT (tenant_id) DO NOTHING"
        ))
    print("База данных успешно создана!")


async def detect_tenant_schema():
    """Read-only schema check for API processes; never applies a migration."""
    global tenant_schema_ready
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
        required = {"tenants", "tenant_user_profiles", "tenant_members"}
        if not required.issubset(names):
            tenant_schema_ready = False
            return False
        for name in ("menu", "orders", "order_items"):
            columns = await connection.run_sync(lambda conn, n=name: inspect(conn).get_columns(n))
            if "tenant_id" not in {column["name"] for column in columns}:
                tenant_schema_ready = False
                return False
    tenant_schema_ready = True
    return True
