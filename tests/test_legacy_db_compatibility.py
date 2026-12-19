import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class LegacyDatabaseCompatibilityTests(unittest.TestCase):
    def test_single_tenant_bot_queries_continue_before_tenant_migration(self):
        with tempfile.TemporaryDirectory(prefix="pizzabot-legacy-test-") as temp_dir:
            database = Path(temp_dir) / "legacy.sqlite3"
            connection = sqlite3.connect(database)
            try:
                connection.executescript("""
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        telegram_id BIGINT NOT NULL UNIQUE,
                        full_name TEXT, phone TEXT, address TEXT,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE menu (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(255) NOT NULL,
                        description TEXT, price NUMERIC(12,2) NOT NULL,
                        category VARCHAR(40) DEFAULT 'pizza', is_available BOOLEAN DEFAULT TRUE
                    );
                    CREATE TABLE orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        total_price NUMERIC(12,2) NOT NULL, address TEXT, payment_method VARCHAR(80),
                        status VARCHAR(40) DEFAULT 'Новый', created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE order_items (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_id INTEGER NOT NULL REFERENCES orders(id),
                        menu_id INTEGER NOT NULL REFERENCES menu(id), quantity INTEGER NOT NULL,
                        price NUMERIC(12,2) NOT NULL
                    );
                """)
                connection.commit()
            finally:
                connection.close()

            env = os.environ.copy()
            env.update({
                "DATABASE_URL": "",
                "DATABASE_PATH": str(database),
                "BOT_TOKEN": "123456:legacy-test-token",
                "ADMIN_ID": "987654321",
            })
            script = """
import asyncio
from app.database import db
from app.database.db import create_tables, engine
from app.database.queries import (
    add_initial_menu, get_menu_items, get_tenant_orders, get_user_checkout_details,
    get_user_orders, has_tenant_role, save_order, set_tenant_order_status, set_user_language,
)
async def run():
    await create_tables()
    assert db.tenant_schema_ready is False
    await add_initial_menu()
    assert len(await get_menu_items()) == 5
    await set_user_language(123, 'uz')
    order_id, total = await save_order(123, 'Test', '+998900000000', 'Tashkent', 'Cash', {'1': 1})
    assert total == 45000
    assert (await get_user_checkout_details(123)) == ('+998900000000', 'Tashkent')
    assert len(await get_user_orders(123)) == 1
    assert await has_tenant_role(987654321, {'owner'})
    assert len(await get_tenant_orders()) == 1
    assert await set_tenant_order_status(order_id, 'В работе')
    await engine.dispose()
asyncio.run(run())
"""
            result = subprocess.run(
                [sys.executable, "-c", script], cwd=PROJECT_ROOT, env=env,
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)


if __name__ == "__main__":
    unittest.main()
