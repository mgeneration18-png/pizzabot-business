import hashlib
import hmac
import json
import sys
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from app.api import app as api  # noqa: E402


TEST_BOT_TOKEN = "123456:test-token-for-unit-tests"
TEST_USER = {"id": 987654, "first_name": "API", "last_name": "Tester", "language_code": "ru"}


def signed_init_data(user=TEST_USER, auth_date=None):
    values = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAE-api-test",
        "user": json.dumps(user, separators=(",", ":")),
    }
    check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", TEST_BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class ApiRouteTests(unittest.TestCase):
    def setUp(self):
        self.original_token = api.BOT_TOKEN
        api.BOT_TOKEN = TEST_BOT_TOKEN
        self.idempotency_key = uuid.uuid4().hex
        api._checkout_attempts.clear()
        self.client = TestClient(api.app)
        self.patches = [
            patch.object(api, "get_catalog_items", new=AsyncMock(return_value=[])),
            patch.object(api, "get_admin_catalog", new=AsyncMock(return_value=[])),
            patch.object(api, "create_catalog_item", new=AsyncMock(return_value=77)),
            patch.object(api, "update_catalog_item", new=AsyncMock(return_value=True)),
            patch.object(api, "get_tenant_manager_chat_id", new=AsyncMock(return_value=None)),
            patch.object(api, "get_user_checkout_details", new=AsyncMock(return_value=("+998900000000", None))),
            patch.object(api, "save_order", new=AsyncMock(return_value=(42, 55000))),
            patch.object(api, "send_order_to_manager", new=AsyncMock(return_value=True)),
            patch("app.database.queries.get_order_items", new=AsyncMock(return_value=[])),
            patch.object(api, "get_order_for_user", new=AsyncMock(return_value=None)),
        ]
        self.mocks = [item.start() for item in self.patches]
        (
            self.get_catalog_items,
            self.get_admin_catalog,
            self.create_catalog_item,
            self.update_catalog_item,
            self.get_tenant_manager,
            self.get_checkout_details,
            self.save_order,
            self.notify_manager,
            self.get_order_items,
            self.get_order,
        ) = self.mocks

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        api.BOT_TOKEN = self.original_token
        self.client.close()

    def headers(self, init_data=None):
        return {
            "Authorization": f"tma {init_data or signed_init_data()}",
            "Idempotency-Key": self.idempotency_key,
        }

    def test_menu_returns_catalog_from_repository(self):
        self.get_catalog_items.return_value = [SimpleNamespace(
            id=1,
            name="Margarita",
            description="Cheese",
            price=45000,
            category="pizza",
            photo_path="images/margarita.jpg",
        )]

        response = self.client.get("/api/v1/menu")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["price"], 45000.0)

    def test_order_creation_uses_signed_user_and_server_total(self):
        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(),
            json={
                "cart": {"1": 1},
                "delivery_type": "delivery",
                "payment_method": "cash",
                "location": {"latitude": 41.3, "longitude": 69.2},
            },
        )

        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["total"], 55000.0)
        self.assertEqual(response.json()["currency"], "UZS")
        self.save_order.assert_awaited_once()
        self.assertEqual(self.save_order.await_args.kwargs["telegram_id"], TEST_USER["id"])
        self.assertEqual(self.save_order.await_args.kwargs["cart"], {"1": 1})

    def test_order_rejects_invalid_init_data(self):
        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(signed_init_data().replace("Tester", "Intruder")),
            json={"cart": {"1": 1}, "delivery_type": "pickup", "payment_method": "cash"},
        )

        self.assertEqual(response.status_code, 401)
        self.save_order.assert_not_awaited()

    def test_order_rejects_client_supplied_price(self):
        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(),
            json={
                "cart": {"1": 1},
                "delivery_type": "pickup",
                "payment_method": "cash",
                "total_price": 1,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.save_order.assert_not_awaited()

    def test_checkout_retry_returns_original_result_without_duplicate_order(self):
        body = {
            "cart": {"1": 1},
            "delivery_type": "pickup",
            "payment_method": "cash",
        }

        first = self.client.post("/api/v1/orders", headers=self.headers(), json=body)
        second = self.client.post("/api/v1/orders", headers=self.headers(), json=body)

        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(first.json(), second.json())
        self.save_order.assert_awaited_once()

    def test_idempotency_key_cannot_be_reused_for_different_order(self):
        first = self.client.post(
            "/api/v1/orders",
            headers=self.headers(),
            json={"cart": {"1": 1}, "delivery_type": "pickup", "payment_method": "cash"},
        )
        second = self.client.post(
            "/api/v1/orders",
            headers=self.headers(),
            json={"cart": {"2": 1}, "delivery_type": "pickup", "payment_method": "cash"},
        )

        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 409)
        self.save_order.assert_awaited_once()

    def test_checkout_attempts_are_rate_limited(self):
        body = {"cart": {"1": 1}, "delivery_type": "pickup", "payment_method": "cash"}
        responses = [
            self.client.post(
                "/api/v1/orders",
                headers={
                    **self.headers(),
                    "Idempotency-Key": uuid.uuid4().hex,
                },
                json=body,
            )
            for _ in range(api._CHECKOUT_RATE_LIMIT + 1)
        ]

        self.assertTrue(all(response.status_code == 201 for response in responses[:-1]))
        self.assertEqual(responses[-1].status_code, 429)
        self.assertEqual(self.save_order.await_count, api._CHECKOUT_RATE_LIMIT)

    def test_order_details_are_scoped_to_signed_user(self):
        response = self.client.get("/api/v1/orders/42", headers=self.headers())

        self.assertEqual(response.status_code, 404)
        self.get_order.assert_awaited_once_with(TEST_USER["id"], 42)

    def test_admin_api_rejects_unregistered_user(self):
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=False)):
            response = self.client.get(
                "/api/v1/admin/orders",
                headers={"Authorization": f"tma {signed_init_data()}"},
            )

        self.assertEqual(response.status_code, 403)

    def test_admin_api_requires_signed_telegram_init_data(self):
        response = self.client.get("/api/v1/admin/orders")
        self.assertEqual(response.status_code, 401)

    def test_admin_api_returns_order_data_for_authorized_member(self):
        sample = SimpleNamespace(
            id=501, total_price=45000, status="Новый", delivery_type="delivery",
            address="Test address", payment_method="Cash", created_at=None,
            telegram_id=123, full_name="Test Customer", phone="+998900000000",
        )
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=True)), \
                patch.object(api, "get_tenant_orders", new=AsyncMock(return_value=[sample])), \
                patch.object(api, "get_tenant_order_items", new=AsyncMock(return_value=[])):
            response = self.client.get(
                "/api/v1/admin/orders",
                headers={"Authorization": f"tma {signed_init_data()}"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()[0]["address"], "Test address")
        self.assertEqual(response.json()[0]["customer"]["phone"], "+998900000000")

    def test_admin_api_updates_order_status_after_role_check(self):
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=True)), \
                patch.object(api, "set_tenant_order_status", new=AsyncMock(return_value=True)) as update_status:
            response = self.client.patch(
                "/api/v1/admin/orders/501/status",
                headers={"Authorization": f"tma {signed_init_data()}"},
                json={"status": "В работе"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        update_status.assert_awaited_once_with(501, "В работе")

    def test_catalog_admin_can_create_item_with_server_validated_fields(self):
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=True)):
            response = self.client.post(
                "/api/v1/admin/menu",
                headers={"Authorization": f"tma {signed_init_data()}"},
                json={"name": "Four Cheese", "description": "Cheese", "price": 65000,
                      "category": "pizza", "photo": "four_cheese.jpeg"},
            )

        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["id"], 77)
        self.create_catalog_item.assert_awaited_once_with(
            name="Four Cheese", description="Cheese", price=65000,
            category="pizza", photo_path="app/assets/pizzas/four_cheese.jpeg",
        )

    def test_catalog_admin_rejects_outside_photo_path(self):
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=True)):
            response = self.client.post(
                "/api/v1/admin/menu",
                headers={"Authorization": f"tma {signed_init_data()}"},
                json={"name": "Bad", "price": 1000, "category": "pizza", "photo": "..\\.env"},
            )

        self.assertEqual(response.status_code, 422)
        self.create_catalog_item.assert_not_awaited()

    def test_manager_without_catalog_role_cannot_change_price(self):
        with patch.object(api, "has_tenant_role", new=AsyncMock(return_value=False)):
            response = self.client.patch(
                "/api/v1/admin/menu/1",
                headers={"Authorization": f"tma {signed_init_data()}"},
                json={"price": 1},
            )

        self.assertEqual(response.status_code, 403)
        self.update_catalog_item.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
