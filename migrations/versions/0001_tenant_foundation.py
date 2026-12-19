"""Add tenant registry and move customer profiles to tenant-scoped storage.

Revision ID: 0001_tenant_foundation
Revises:
"""
from alembic import op
import sqlalchemy as sa


revision = "0001_tenant_foundation"
down_revision = None
branch_labels = None
depends_on = None


def _ensure_legacy_tables():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("telegram_id", sa.BigInteger(), nullable=False, unique=True),
            sa.Column("full_name", sa.Text()),
            sa.Column("phone", sa.Text()),
            sa.Column("address", sa.Text()),
            sa.Column("language", sa.String(2), server_default=sa.text("'ru'")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
        )
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("menu"):
        op.create_table(
            "menu",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("description", sa.Text()),
            sa.Column("price", sa.Numeric(12, 2), nullable=False),
            sa.Column("category", sa.String(40), server_default=sa.text("'pizza'")),
            sa.Column("is_available", sa.Boolean(), server_default=sa.text("TRUE")),
            sa.Column("photo_path", sa.Text()),
        )
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("orders"):
        op.create_table(
            "orders",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("total_price", sa.Numeric(12, 2), nullable=False),
            sa.Column("address", sa.Text()),
            sa.Column("payment_method", sa.String(80)),
            sa.Column("status", sa.String(40), server_default=sa.text("'Новый'")),
            sa.Column("delivery_type", sa.String(20), server_default=sa.text("'delivery'")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
        )
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("order_items"):
        op.create_table(
            "order_items",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False),
            sa.Column("menu_id", sa.Integer(), sa.ForeignKey("menu.id"), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("price", sa.Numeric(12, 2), nullable=False),
        )

    legacy_columns = {
        "users": {"language": sa.Column("language", sa.String(2), server_default=sa.text("'ru'"))},
        "menu": {"photo_path": sa.Column("photo_path", sa.Text())},
        "orders": {"delivery_type": sa.Column("delivery_type", sa.String(20), server_default=sa.text("'delivery'"))},
    }
    for table_name, columns in legacy_columns.items():
        inspector = sa.inspect(op.get_bind())
        existing = {column["name"] for column in inspector.get_columns(table_name)}
        missing = [(name, column) for name, column in columns.items() if name not in existing]
        if missing:
            with op.batch_alter_table(table_name, recreate="always") as batch:
                for _name, column in missing:
                    batch.add_column(column)


def upgrade():
    _ensure_legacy_tables()
    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'active'")),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.bulk_insert(
        sa.table(
            "tenants",
            sa.column("id", sa.Integer()),
            sa.column("slug", sa.String()),
            sa.column("display_name", sa.String()),
            sa.column("status", sa.String()),
            sa.column("is_test", sa.Boolean()),
        ),
        [{"id": 1, "slug": "pizzabot", "display_name": "PizzaBot", "status": "active", "is_test": True}],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text(
            "SELECT setval(pg_get_serial_sequence('tenants', 'id'), "
            "(SELECT MAX(id) FROM tenants), true)"
        ))

    op.create_table(
        "tenant_settings",
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default=sa.text("'UZS'")),
        sa.Column("default_language", sa.String(2), nullable=False, server_default=sa.text("'ru'")),
        sa.Column("contact_name", sa.String(255)),
        sa.Column("contact_phone", sa.String(80)),
        sa.Column("contact_address", sa.Text()),
        sa.Column("manager_chat_id", sa.String(80)),
        sa.Column("mini_app_url", sa.Text()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.bulk_insert(
        sa.table("tenant_settings", sa.column("tenant_id", sa.Integer()), sa.column("currency", sa.String()), sa.column("default_language", sa.String())),
        [{"tenant_id": 1, "currency": "UZS", "default_language": "ru"}],
    )

    op.create_table(
        "tenant_bot_bindings",
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("telegram_bot_id", sa.BigInteger(), unique=True),
        sa.Column("username", sa.String(64)),
        sa.Column("token_secret_ref", sa.String(500), nullable=False),
        sa.Column("webhook_secret_ref", sa.String(500)),
        sa.Column("update_mode", sa.String(16), nullable=False, server_default=sa.text("'polling'")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("connected_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.bulk_insert(
        sa.table(
            "tenant_bot_bindings",
            sa.column("tenant_id", sa.Integer()),
            sa.column("token_secret_ref", sa.String()),
            sa.column("update_mode", sa.String()),
            sa.column("is_active", sa.Boolean()),
        ),
        [{"tenant_id": 1, "token_secret_ref": "env:BOT_TOKEN", "update_mode": "polling", "is_active": True}],
    )

    op.create_table(
        "tenant_members",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("tenant_id", "telegram_user_id", name="uq_tenant_member_user"),
        sa.CheckConstraint("role IN ('owner','admin','manager','support')", name="ck_tenant_member_role"),
    )

    op.create_table(
        "tenant_user_profiles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("full_name", sa.Text()),
        sa.Column("phone", sa.Text()),
        sa.Column("address", sa.Text()),
        sa.Column("language", sa.String(2), nullable=False, server_default=sa.text("'ru'")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_user_profile"),
    )
    op.execute(sa.text(
        "INSERT INTO tenant_user_profiles (tenant_id, user_id, full_name, phone, address, language) "
        "SELECT 1, id, full_name, phone, address, COALESCE(language, 'ru') FROM users"
    ))

    op.create_table(
        "tenant_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_telegram_id", sa.BigInteger()),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("object_type", sa.String(80), nullable=False),
        sa.Column("object_id", sa.String(100)),
        sa.Column("details_json", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_tenant_audit_tenant_created", "tenant_audit_log", ["tenant_id", "created_at"])

    op.create_table(
        "api_idempotency",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("tenant_id", "telegram_user_id", "idempotency_key", name="uq_api_idempotency_scope"),
    )
    op.create_index("ix_api_idempotency_expiry", "api_idempotency", ["expires_at"])

    for table_name in ("menu", "orders", "order_items"):
        with op.batch_alter_table(table_name, recreate="always") as batch:
            batch.add_column(sa.Column("tenant_id", sa.Integer(), nullable=False, server_default=sa.text("1")))
            batch.create_foreign_key(
                f"fk_{table_name}_tenant_id",
                "tenants",
                ["tenant_id"],
                ["id"],
                ondelete="CASCADE",
            )
            if table_name in {"menu", "orders"}:
                batch.create_unique_constraint(f"uq_{table_name}_tenant_id", ["tenant_id", "id"])
    op.create_index("ix_menu_tenant_available", "menu", ["tenant_id", "is_available", "id"])
    op.create_index("ix_orders_tenant_user_created", "orders", ["tenant_id", "user_id", "created_at"])
    op.create_index("ix_order_items_tenant_order", "order_items", ["tenant_id", "order_id"])

    op.execute(sa.text("UPDATE users SET full_name = NULL, phone = NULL, address = NULL, language = NULL"))


def downgrade():
    op.execute(sa.text(
        "UPDATE users SET "
        "full_name = (SELECT p.full_name FROM tenant_user_profiles p WHERE p.tenant_id = 1 AND p.user_id = users.id), "
        "phone = (SELECT p.phone FROM tenant_user_profiles p WHERE p.tenant_id = 1 AND p.user_id = users.id), "
        "address = (SELECT p.address FROM tenant_user_profiles p WHERE p.tenant_id = 1 AND p.user_id = users.id), "
        "language = (SELECT p.language FROM tenant_user_profiles p WHERE p.tenant_id = 1 AND p.user_id = users.id)"
    ))
    op.drop_index("ix_order_items_tenant_order", table_name="order_items")
    op.drop_index("ix_orders_tenant_user_created", table_name="orders")
    op.drop_index("ix_menu_tenant_available", table_name="menu")
    for table_name in ("order_items", "orders", "menu"):
        with op.batch_alter_table(table_name, recreate="always") as batch:
            batch.drop_column("tenant_id")

    op.drop_index("ix_api_idempotency_expiry", table_name="api_idempotency")
    op.drop_table("api_idempotency")
    op.drop_index("ix_tenant_audit_tenant_created", table_name="tenant_audit_log")
    op.drop_table("tenant_audit_log")
    op.drop_table("tenant_user_profiles")
    op.drop_table("tenant_members")
    op.drop_table("tenant_bot_bindings")
    op.drop_table("tenant_settings")
    op.drop_table("tenants")
