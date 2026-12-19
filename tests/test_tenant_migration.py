import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TenantMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="pizzabot-tenant-migration-")
        self.database_path = Path(self.temp_dir.name) / "legacy.db"
        self.migration_url = URL.create(
            "sqlite+aiosqlite",
            database=str(self.database_path),
        )
        self.previous_url = os.environ.get("PIZZABOT_MIGRATION_DATABASE_URL")
        os.environ["PIZZABOT_MIGRATION_DATABASE_URL"] = self.migration_url.render_as_string(hide_password=False)
        self._create_legacy_database()

    def tearDown(self):
        if self.previous_url is None:
            os.environ.pop("PIZZABOT_MIGRATION_DATABASE_URL", None)
        else:
            os.environ["PIZZABOT_MIGRATION_DATABASE_URL"] = self.previous_url
        self.temp_dir.cleanup()

    def _config(self):
        config = Config(str(PROJECT_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
        return config

    def _create_legacy_database(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.executescript(
                """
                PRAGMA foreign_keys=ON;
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_id BIGINT NOT NULL UNIQUE,
                    full_name TEXT,
                    phone TEXT,
                    address TEXT,
                    language VARCHAR(2) DEFAULT 'ru',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE menu (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name VARCHAR(255) NOT NULL,
                    description TEXT,
                    price NUMERIC(12,2) NOT NULL,
                    category VARCHAR(40) DEFAULT 'pizza',
                    is_available BOOLEAN DEFAULT TRUE,
                    photo_path TEXT
                );
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    total_price NUMERIC(12,2) NOT NULL,
                    address TEXT,
                    payment_method VARCHAR(80),
                    status VARCHAR(40) DEFAULT 'Новый',
                    delivery_type VARCHAR(20) DEFAULT 'delivery',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE order_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL REFERENCES orders(id),
                    menu_id INTEGER NOT NULL REFERENCES menu(id),
                    quantity INTEGER NOT NULL,
                    price NUMERIC(12,2) NOT NULL
                );
                INSERT INTO users (telegram_id, full_name, phone, address, language)
                VALUES (123456789, 'Legacy Customer', '+998900000000', 'Old address', 'uz');
                INSERT INTO menu (name, description, price) VALUES ('Pizza', 'Legacy item', 45000);
                INSERT INTO orders (user_id, total_price, address, payment_method)
                VALUES (1, 45000, 'Old address', 'cash');
                INSERT INTO order_items (order_id, menu_id, quantity, price)
                VALUES (1, 1, 1, 45000);
                """
            )
            connection.commit()
        finally:
            connection.close()

    def test_upgrade_preserves_orders_scopes_legacy_data_and_downgrade_restores_profile(self):
        command.upgrade(self._config(), "head")
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            tenant = connection.execute("SELECT id, slug, is_test FROM tenants WHERE id=1").fetchone()
            self.assertEqual((tenant["id"], tenant["slug"], tenant["is_test"]), (1, "pizzabot", 1))
            menu_row = connection.execute("SELECT tenant_id, name FROM menu WHERE id=1").fetchone()
            order_row = connection.execute("SELECT tenant_id, user_id FROM orders WHERE id=1").fetchone()
            item_row = connection.execute("SELECT tenant_id, order_id FROM order_items WHERE id=1").fetchone()
            profile = connection.execute(
                "SELECT full_name, phone, address, language FROM tenant_user_profiles WHERE tenant_id=1 AND user_id=1"
            ).fetchone()
            legacy_user = connection.execute("SELECT full_name, phone, address, language FROM users WHERE id=1").fetchone()

            self.assertEqual((menu_row["tenant_id"], menu_row["name"]), (1, "Pizza"))
            self.assertEqual((order_row["tenant_id"], order_row["user_id"]), (1, 1))
            self.assertEqual((item_row["tenant_id"], item_row["order_id"]), (1, 1))
            self.assertEqual(tuple(profile), ("Legacy Customer", "+998900000000", "Old address", "uz"))
            self.assertEqual(tuple(legacy_user), (None, None, None, None))
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            connection.close()

        command.downgrade(self._config(), "base")
        connection = sqlite3.connect(self.database_path)
        try:
            legacy_user = connection.execute(
                "SELECT full_name, phone, address, language FROM users WHERE id=1"
            ).fetchone()
            self.assertEqual(tuple(legacy_user), ("Legacy Customer", "+998900000000", "Old address", "uz"))
            self.assertFalse(any(row[0] == "tenant_id" for row in connection.execute("PRAGMA table_info(menu)")))
            self.assertFalse(any(row[0] == "tenants" for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")))
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
