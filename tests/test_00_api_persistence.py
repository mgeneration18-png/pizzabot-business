"""Integration checks against an isolated SQLite database, never pizza.db."""

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
TEMP_DATABASE = tempfile.TemporaryDirectory(prefix="pizzabot-api-tests-")
os.environ["DATABASE_URL"] = ""
os.environ["DATABASE_PATH"] = str(Path(TEMP_DATABASE.name) / "api-test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app.api import app as api  # noqa: E402
from app.database.db import (  # noqa: E402
    create_tables, engine, menu, orders, tenants, tenant_bot_bindings,
)
from app.database.queries import add_initial_menu  # noqa: E402
from sqlalchemy import insert, select, update  # noqa: E402


TEST_BOT_TOKEN = "123456:test-token-for-integration-tests"
TEST_TENANT_TWO_TOKEN = "654321:second-tenant-test-token"
TEST_USER = {"id": 765432, "first_name": "Integration", "last_name": "Tester", "language_code": "ru"}


def signed_init_data(user=TEST_USER, token=TEST_BOT_TOKEN):
    values = {
        "auth_date": str(int(time.time())),
        "query_id": "AAE-persistence-test",
        "user": json.dumps(user, separators=(",", ":")),
    }
    check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class ApiPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_token = api.BOT_TOKEN
        api.BOT_TOKEN = TEST_BOT_TOKEN
        cls.original_tenant_token = os.environ.get("PIZZABOT_TEST_TENANT_TWO_TOKEN")
        os.environ["PIZZABOT_TEST_TENANT_TWO_TOKEN"] = TEST_TENANT_TWO_TOKEN
        cls.original_notify = api.send_order_to_manager
        from unittest.mock import AsyncMock

        api.send_order_to_manager = AsyncMock(return_value=True)
        cls.client = TestClient(api.app)
        cls.client.__enter__()
        cls.client.portal.call(create_tables)
        cls.client.portal.call(add_initial_menu)

        async def seed_second_tenant():
            async with engine.begin() as connection:
                await connection.execute(insert(tenants).values(
                    id=2, slug="pizzeria-two", display_name="Pizzeria Two", is_test=True,
                ))
                await connection.execute(insert(tenant_bot_bindings).values(
                    tenant_id=2,
                    token_secret_ref="env:PIZZABOT_TEST_TENANT_TWO_TOKEN",
                    update_mode="polling",
                    is_active=True,
                ))
                await connection.execute(insert(menu).values(
                    id=101, tenant_id=2, name="Tenant Two Pizza", description="Second tenant",
                    price=99000, category="pizza", is_available=True,
                ))

        cls.client.portal.call(seed_second_tenant)

    @classmethod
    def tearDownClass(cls):
        api.send_order_to_manager = cls.original_notify
        api.BOT_TOKEN = cls.original_token
        if cls.original_tenant_token is None:
            os.environ.pop("PIZZABOT_TEST_TENANT_TWO_TOKEN", None)
        else:
            os.environ["PIZZABOT_TEST_TENANT_TWO_TOKEN"] = cls.original_tenant_token
        cls.client.portal.call(engine.dispose)
        cls.client.__exit__(None, None, None)
        TEMP_DATABASE.cleanup()

    def headers(self, user=TEST_USER):
        return {
            "Authorization": f"tma {signed_init_data(user)}",
            "Idempotency-Key": os.urandom(16).hex(),
        }

    def test_menu_reads_seeded_rows_from_isolated_database(self):
        response = self.client.get("/api/v1/menu")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 5)
        self.assertEqual(response.json()[0]["id"], 1)
        self.assertTrue(response.json()[0]["image"].startswith("/api/v1/media/"))

    def test_menu_api_reflects_database_price_changes(self):
        async def change_price():
            async with engine.begin() as connection:
                await connection.execute(update(menu).where(menu.c.id == 1).values(price=12345))

        async def restore_price():
            async with engine.begin() as connection:
                await connection.execute(update(menu).where(menu.c.id == 1).values(price=45000))

        self.client.portal.call(change_price)
        try:
            response = self.client.get("/api/v1/menu")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()[0]["price"], 12345.0)
        finally:
            self.client.portal.call(restore_price)

    def test_menu_image_endpoint_serves_only_project_menu_assets(self):
        response = self.client.get("/api/v1/media/margarita.jpeg")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("image/"))

        missing = self.client.get("/api/v1/media/not-a-menu-photo.png")
        self.assertEqual(missing.status_code, 404)

    def test_order_is_saved_and_only_owner_can_read_it(self):
        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(),
            json={
                "cart": {"1": 2},
                "delivery_type": "pickup",
                "payment_method": "cash",
                "phone": "+998900000000",
            },
        )

        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["total"], 90000.0)
        order_id = response.json()["order_id"]
        own_order = self.client.get(f"/api/v1/orders/{order_id}", headers=self.headers())
        other_order = self.client.get(
            f"/api/v1/orders/{order_id}",
            headers=self.headers({"id": TEST_USER["id"] + 1, "first_name": "Other"}),
        )
        self.assertEqual(own_order.status_code, 200)
        self.assertEqual(other_order.status_code, 404)

    def test_unavailable_product_does_not_create_order(self):
        async def disable_first_product():
            async with engine.begin() as connection:
                await connection.execute(update(menu).where(menu.c.id == 1).values(is_available=False))

        async def restore_first_product():
            async with engine.begin() as connection:
                await connection.execute(update(menu).where(menu.c.id == 1).values(is_available=True))

        async def order_count():
            async with engine.connect() as connection:
                result = await connection.execute(select(orders.c.id).where(orders.c.tenant_id == 1))
                return len(result.fetchall())

        self.client.portal.call(disable_first_product)
        try:
            response = self.client.post(
                "/api/v1/orders",
                headers=self.headers(),
                json={
                    "cart": {"1": 1},
                    "delivery_type": "pickup",
                    "payment_method": "cash",
                    "phone": "+998900000000",
                },
            )
            self.assertEqual(response.status_code, 422)
            self.assertEqual(self.client.portal.call(order_count), 1)
        finally:
            self.client.portal.call(restore_first_product)

    def test_tenant_bot_token_routes_catalog_and_orders_to_its_tenant(self):
        user = {"id": 876543, "first_name": "Second", "language_code": "ru"}
        tenant_headers = {
            "Authorization": f"tma {signed_init_data(user, TEST_TENANT_TWO_TOKEN)}",
            "Idempotency-Key": os.urandom(16).hex(),
            "X-Tenant-Slug": "pizzeria-two",
        }
        catalog = self.client.get("/api/v1/menu", headers={"X-Tenant-Slug": "pizzeria-two"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        self.assertEqual([row["name"] for row in catalog.json()], ["Tenant Two Pizza"])

        created = self.client.post(
            "/api/v1/orders",
            headers=tenant_headers,
            json={
                "cart": {"101": 1},
                "delivery_type": "pickup",
                "payment_method": "cash",
                "phone": "+998900000001",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["total"], 99000.0)

        own_order = self.client.get(
            f"/api/v1/orders/{created.json()['order_id']}",
            headers={"Authorization": tenant_headers["Authorization"], "X-Tenant-Slug": "pizzeria-two"},
        )
        mismatched_bot = self.client.get(
            f"/api/v1/orders/{created.json()['order_id']}",
            headers={"Authorization": tenant_headers["Authorization"]},
        )
        self.assertEqual(own_order.status_code, 200)
        self.assertEqual(mismatched_bot.status_code, 401)


if __name__ == "__main__":
    unittest.main()
