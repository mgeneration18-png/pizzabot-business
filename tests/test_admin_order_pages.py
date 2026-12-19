import unittest
from unittest.mock import patch

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from app.database import db, queries


class AdminOrderPagesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.engine_patch = patch.object(queries, "engine", self.engine)
        self.schema_patch = patch.object(db, "tenant_schema_ready", False)
        self.engine_patch.start()
        self.schema_patch.start()
        async with self.engine.begin() as connection:
            await connection.run_sync(lambda sync: db.metadata.create_all(
                sync, tables=[db.users, db.menu, db.orders, db.order_items]
            ))
            await connection.execute(insert(db.users), {"id": 1, "telegram_id": 123, "full_name": "Test"})
            await connection.execute(insert(db.menu), {"id": 1, "name": "Pizza", "price": 100})
            for order_id in (1, 2, 3):
                await connection.execute(insert(db.orders), {
                    "id": order_id, "user_id": 1, "total_price": 200,
                })
                await connection.execute(insert(db.order_items), {
                    "order_id": order_id, "menu_id": 1, "quantity": 2, "price": 100,
                })

    async def asyncTearDown(self):
        self.schema_patch.stop()
        self.engine_patch.stop()
        await self.engine.dispose()

    async def test_page_and_line_items(self):
        page = await queries.get_tenant_orders(limit=2, offset=1)
        self.assertEqual(len(page), 2)
        items = await queries.get_tenant_order_items([row.id for row in page])
        self.assertEqual({item.order_id for item in items}, {row.id for row in page})
        self.assertTrue(all(item.quantity == 2 for item in items))
        self.assertEqual(await queries.get_tenant_order_items([]), [])
