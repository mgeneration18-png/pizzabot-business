import unittest
from datetime import date, datetime
from unittest.mock import patch

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from app.database import db, queries
from app.database.reports import sales_report
from app.database.tenant_context import set_tenant_id, reset_tenant_id
from app.domain.order_status import NEW, IN_PROGRESS, COMPLETED, CANCELLED, OrderTransitionError, can_transition


class SalesReportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.patches = [patch.object(db, "engine", self.engine), patch.object(queries, "engine", self.engine),
                        patch.object(db, "tenant_schema_ready", True)]
        for p in self.patches:
            p.start()
        self.token = set_tenant_id(1)
        async with self.engine.begin() as c:
            await c.run_sync(db.metadata.create_all)
            await c.execute(insert(db.tenants), [{"id": 1, "slug": "one", "display_name": "One"},
                                                  {"id": 2, "slug": "two", "display_name": "Two"}])
            await c.execute(insert(db.users), {"id": 1, "telegram_id": 123})
            await c.execute(insert(db.menu), [{"id": 1, "tenant_id": 1, "name": "Pizza", "price": 100},
                                               {"id": 2, "tenant_id": 2, "name": "Salad", "price": 200}])
            await c.execute(insert(db.orders), [
                {"id": 1, "tenant_id": 1, "user_id": 1, "total_price": 200, "status": COMPLETED, "created_at": datetime(2026, 1, 1, 23, 59)},
                {"id": 2, "tenant_id": 1, "user_id": 1, "total_price": 100, "status": NEW, "created_at": datetime(2026, 1, 2)},
                {"id": 3, "tenant_id": 2, "user_id": 1, "total_price": 200, "status": COMPLETED, "created_at": datetime(2026, 1, 1)},
            ])
            await c.execute(insert(db.order_items), [
                {"tenant_id": 1, "order_id": 1, "menu_id": 1, "quantity": 2, "price": 100},
                {"tenant_id": 2, "order_id": 3, "menu_id": 2, "quantity": 1, "price": 200},
            ])

    async def asyncTearDown(self):
        reset_tenant_id(self.token)
        for p in reversed(self.patches):
            p.stop()
        await self.engine.dispose()

    async def test_report_dates_totals_and_restaurant(self):
        report = await sales_report(date(2026, 1, 1), date(2026, 1, 2))
        self.assertEqual((report["orders"], report["completed"], report["revenue"]), (2, 1, 200))
        self.assertEqual(report["average_completed"], 200)
        self.assertEqual([r["date"] for r in report["daily"]], ["2026-01-01", "2026-01-02"])
        self.assertEqual(report["top_items"][0]["quantity"], 2)
        empty = await sales_report(date(2026, 1, 3), date(2026, 1, 3))
        self.assertEqual((empty["orders"], empty["revenue"], empty["top_items"]), (0, 0, []))

    async def test_order_transitions(self):
        self.assertTrue(await queries.set_tenant_order_status(2, IN_PROGRESS))
        self.assertTrue(await queries.set_tenant_order_status(2, COMPLETED))
        self.assertTrue(await queries.set_tenant_order_status(2, COMPLETED))
        with self.assertRaises(OrderTransitionError):
            await queries.set_tenant_order_status(2, CANCELLED)
        self.assertFalse(await queries.set_tenant_order_status(3, IN_PROGRESS))

    def test_transition_rules(self):
        self.assertTrue(can_transition(NEW, CANCELLED))
        self.assertFalse(can_transition(NEW, COMPLETED))
        self.assertFalse(can_transition(COMPLETED, NEW))
        self.assertFalse(can_transition(None, NEW))
