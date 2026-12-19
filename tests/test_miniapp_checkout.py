import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.handlers import start  # noqa: E402
from app.states.order_states import OrderStates  # noqa: E402


class FakeState:
    def __init__(self):
        self.data = {}
        self.set_state = AsyncMock()

    async def get_data(self):
        return self.data.copy()

    async def update_data(self, **kwargs):
        self.data.update(kwargs)


class MiniAppCheckoutTests(unittest.IsolatedAsyncioTestCase):
    async def run_checkout(
        self,
        *,
        delivery_type="delivery",
        location=None,
        saved_address=None,
        saved_phone="+998900000000",
        cart=None,
        action="checkout",
    ):
        state = FakeState()
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=123, full_name="Test Customer"),
            web_app_data=SimpleNamespace(data=json.dumps({
                "action": action,
                "cart": {"1": 1} if cart is None else cart,
                "delivery_type": delivery_type,
                "payment_method": "cash",
                "location": location,
            })),
            answer=AsyncMock(),
            bot=object(),
        )
        finalize = AsyncMock()
        with (
            patch.object(start, "get_user_language", new=AsyncMock(return_value="ru")),
            patch.object(start, "get_user_checkout_details", new=AsyncMock(
                return_value=(saved_phone, saved_address)
            )),
            patch.object(start, "finalize_order", new=finalize),
        ):
            await start.receive_mini_app_order(message, state)
        return state, message, finalize

    async def test_delivery_without_location_requests_location_in_chat(self):
        state, message, finalize = await self.run_checkout()

        state.set_state.assert_awaited_once_with(OrderStates.waiting_for_location)
        message.answer.assert_awaited_once()
        self.assertIn("геолокацию", message.answer.await_args.args[0])
        self.assertNotIn("address", state.data)
        finalize.assert_not_awaited()

    async def test_delivery_reuses_saved_non_pickup_address(self):
        state, _, finalize = await self.run_checkout(saved_address="Tashkent, Main street 1")

        finalize.assert_awaited_once()
        self.assertEqual(finalize.await_args.args[3]["address"], "Tashkent, Main street 1")
        state.set_state.assert_not_awaited()

    async def test_pickup_does_not_require_location(self):
        state, _, finalize = await self.run_checkout(delivery_type="pickup")

        finalize.assert_awaited_once()
        self.assertEqual(finalize.await_args.args[3]["address"], "Самовывоз")
        state.set_state.assert_not_awaited()

    async def test_valid_delivery_location_is_used(self):
        state, _, finalize = await self.run_checkout(
            location={"latitude": 41.3111, "longitude": 69.2797}
        )

        finalize.assert_awaited_once()
        order_data = finalize.await_args.args[3]
        self.assertEqual(order_data["latitude"], 41.3111)
        self.assertEqual(order_data["longitude"], 69.2797)
        self.assertIn("41.3111,69.2797", order_data["address"])
        state.set_state.assert_not_awaited()

    async def test_out_of_range_location_is_not_accepted(self):
        state, _, finalize = await self.run_checkout(
            location={"latitude": 91, "longitude": 0}
        )

        state.set_state.assert_awaited_once_with(OrderStates.waiting_for_location)
        self.assertNotIn("address", state.data)
        finalize.assert_not_awaited()

    async def test_missing_phone_requests_contact_before_location(self):
        state, message, finalize = await self.run_checkout(saved_phone=None)

        state.set_state.assert_awaited_once_with(OrderStates.waiting_for_contact)
        message.answer.assert_awaited_once()
        self.assertIn("Поделитесь номером", message.answer.await_args.args[0])
        finalize.assert_not_awaited()

    async def test_empty_cart_is_rejected(self):
        state, message, finalize = await self.run_checkout(cart={})

        state.set_state.assert_not_awaited()
        message.answer.assert_awaited_once()
        self.assertIn("Не удалось прочитать заказ", message.answer.await_args.args[0])
        finalize.assert_not_awaited()

    async def test_unexpected_action_is_rejected(self):
        state, message, finalize = await self.run_checkout(action="change_price")

        state.set_state.assert_not_awaited()
        message.answer.assert_awaited_once()
        self.assertIn("Не удалось прочитать заказ", message.answer.await_args.args[0])
        finalize.assert_not_awaited()

    async def test_cart_over_item_limit_is_rejected(self):
        oversized_cart = {str(item_id): 1 for item_id in range(1, 32)}
        state, message, finalize = await self.run_checkout(cart=oversized_cart)

        state.set_state.assert_not_awaited()
        message.answer.assert_awaited_once()
        self.assertIn("Не удалось прочитать заказ", message.answer.await_args.args[0])
        finalize.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
