import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TenantIsolationTests(unittest.TestCase):
    def test_catalog_profiles_orders_and_roles_are_isolated(self):
        with tempfile.TemporaryDirectory(prefix="pizzabot-tenant-test-") as temp_dir:
            env = os.environ.copy()
            env.update({
                "DATABASE_URL": "",
                "DATABASE_PATH": str(Path(temp_dir) / "tenants.sqlite3"),
                "BOT_TOKEN": "123456:tenant-test-token",
                "ADMIN_ID": "999000111",
            })
            script = """
import asyncio
from sqlalchemy import insert
from app.database import db
from app.database.db import (
    engine, create_tables, tenants, tenant_settings, tenant_members, menu,
)
from app.database.queries import (
    add_initial_menu, get_catalog_items, get_tenant_orders,
    get_user_checkout_details, get_user_orders, get_order_for_user,
    get_order_items, has_tenant_role, save_order, set_order_status,
)
from app.database.tenant_context import set_tenant_id, reset_tenant_id

async def run():
    await create_tables()
    assert db.tenant_schema_ready is True
    async with engine.begin() as connection:
        await connection.execute(insert(tenants).values(
            id=2, slug='tenant-two', display_name='Tenant Two', is_test=True
        ))
        await connection.execute(insert(tenant_settings).values(tenant_id=2))
        await connection.execute(insert(tenant_members), [
            {'tenant_id': 1, 'telegram_user_id': 101, 'role': 'owner'},
            {'tenant_id': 2, 'telegram_user_id': 202, 'role': 'manager'},
        ])

    t1 = set_tenant_id(1)
    await add_initial_menu()
    order1, _ = await save_order(555, 'Customer A', '+998900000001', 'Address A',
                                 'Cash', {'1': 1})
    reset_tenant_id(t1)

    t2 = set_tenant_id(2)
    await add_initial_menu()
    catalog2 = await get_catalog_items()
    tenant_two_product_id = catalog2[0].id
    async with engine.begin() as connection:
        await connection.execute(insert(menu).values(
            tenant_id=2, name='Tenant Two Special', description='Only tenant two',
            price=99000, category='pizza', is_available=True,
        ))
    order2, _ = await save_order(555, 'Customer B', '+998900000002', 'Address B',
                                 'Cash', {str(tenant_two_product_id): 2})

    catalog2 = await get_catalog_items()
    assert any(row.name == 'Tenant Two Special' for row in catalog2)
    assert await get_user_checkout_details(555) == ('+998900000002', 'Address B')
    assert len(await get_user_orders(555)) == 1
    assert len(await get_tenant_orders()) == 1
    assert await has_tenant_role(202, {'manager'})
    assert not await has_tenant_role(101, {'owner', 'admin', 'manager'})
    assert await get_order_for_user(555, order1) is None
    assert await set_order_status(order1, 'Новый', 'В работе') is False
    assert await get_order_items(order1) == []
    reset_tenant_id(t2)

    t1 = set_tenant_id(1)
    catalog1 = await get_catalog_items()
    assert not any(row.name == 'Tenant Two Special' for row in catalog1)
    assert await get_user_checkout_details(555) == ('+998900000001', 'Address A')
    assert len(await get_user_orders(555)) == 1
    assert len(await get_tenant_orders()) == 1
    assert await has_tenant_role(101, {'owner'})
    assert not await has_tenant_role(202, {'owner', 'admin', 'manager'})
    assert await get_order_for_user(555, order2) is None
    assert await set_order_status(order2, 'Новый', 'В работе') is False
    assert await get_order_items(order2) == []
    reset_tenant_id(t1)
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
