from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.config import MINI_APP_URL
from app.database.queries import get_user_checkout_details, get_user_language, set_user_language
from app.i18n import t
from app.keyboards.main_menu import get_main_menu
from app.handlers.orders import contact_keyboard, finalize_order, location_keyboard, payment_keyboard
from app.states.order_states import OrderStates

router = Router()

def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="language:ru"),
         InlineKeyboardButton(text="🇺🇿 O‘zbekcha", callback_data="language:uz")],
    ])

def welcome_keyboard(language: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(language, "start"), callback_data="open_menu")],
    ])

@router.message(CommandStart())
async def start_command(message: Message, state: FSMContext):
    await state.clear()
    language = await get_user_language(message.from_user.id, fallback=None)
    if language not in {"ru", "uz"}:
        language = "uz" if (message.from_user.language_code or "").lower().startswith("uz") else "ru"
        await set_user_language(message.from_user.id, language)
    if MINI_APP_URL.startswith("https://"):
        prompt = "🍕 Откройте приложение кнопкой ниже — там можно выбрать пиццу и оформить заказ." if language == "ru" else "🍕 Pastdagi tugmani bosib ilovani oching — pitsani tanlab, buyurtma berishingiz mumkin."
        await message.answer(prompt, reply_markup=get_main_menu(language, message.from_user.id))
        return
    await message.answer("🌐 Выберите язык / Tilni tanlang:", reply_markup=language_keyboard())

@router.callback_query(F.data.startswith("language:"))
async def choose_language(callback: CallbackQuery, state: FSMContext):
    language = callback.data.split(":", 1)[1]
    if language not in {"ru", "uz"}:
        await callback.answer("Неизвестный язык.", show_alert=True)
        return
    await set_user_language(callback.from_user.id, language)
    await state.update_data(language=language)
    await callback.message.answer(
        t(language, "welcome"),
        reply_markup=welcome_keyboard(language),
    )
    await callback.answer()

@router.callback_query(F.data == "open_menu")
async def open_menu(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    language = data.get("language") or await get_user_language(callback.from_user.id)
    await callback.message.answer(
        t(language, "choose_action"),
        reply_markup=get_main_menu(language, callback.from_user.id),
    )
    await callback.answer()


@router.message(F.web_app_data)
async def receive_mini_app_order(message: Message, state: FSMContext):
    """Bring the Mini App cart into the existing, contact/location based checkout."""
    import json

    language = await get_user_language(message.from_user.id)
    try:
        payload = json.loads(message.web_app_data.data)
        if (not isinstance(payload, dict) or payload.get("action") != "checkout"
                or payload.get("payment_method") not in {"cash", "card"}):
            raise ValueError
        cart = payload.get("cart")
        delivery_type = payload.get("delivery_type")
        if delivery_type not in {"delivery", "pickup"} or not isinstance(cart, dict) or not cart:
            raise ValueError
        cart = {str(int(item_id)): min(20, max(1, int(quantity))) for item_id, quantity in cart.items()}
        if len(cart) > 30:
            raise ValueError
    except (ValueError, TypeError, json.JSONDecodeError):
        await message.answer("Не удалось прочитать заказ. Откройте меню и попробуйте снова." if language == "ru" else "Buyurtmani o'qib bo'lmadi. Menyuni qayta ochib urinib ko'ring.")
        return

    data = await state.get_data()
    saved_phone, saved_address = await get_user_checkout_details(message.from_user.id)
    order_data = {"cart": cart, "delivery_type": delivery_type, "language": language, "order_from_mini_app": True}
    order_data["payment_method"] = ({"cash": "Наличными курьеру", "card": "Картой курьеру"} if language == "ru"
                                    else {"cash": "Naqd pul", "card": "Karta orqali"})[payload.get("payment_method", "cash")]

    phone = payload.get("phone") or data.get("phone") or saved_phone
    if isinstance(phone, str) and phone.strip():
        order_data["phone"] = phone.strip()[:40]
        order_data["full_name"] = data.get("full_name") or message.from_user.full_name
    location = payload.get("location")
    if delivery_type == "delivery" and isinstance(location, dict):
        try:
            latitude, longitude = float(location["latitude"]), float(location["longitude"])
            if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
                raise ValueError
            order_data.update(latitude=latitude, longitude=longitude,
                              address=f"Геолокация: https://maps.google.com/?q={latitude},{longitude}")
        except (KeyError, TypeError, ValueError):
            pass
    else:
        if delivery_type == "delivery":
            if saved_address and saved_address.lower() not in {"самовывоз", "olib ketish"}:
                order_data["address"] = saved_address
            # Without a saved address, keep it missing so the chat flow requests
            # the customer's location instead of treating delivery as pickup.
        else:
            order_data["address"] = "Самовывоз" if language == "ru" else "Olib ketish"

    await state.update_data(**order_data)
    if not order_data.get("phone"):
        await state.set_state(OrderStates.waiting_for_contact)
        prompt = "📱 Поделитесь номером кнопкой ниже, чтобы завершить заказ." if language == "ru" else "📱 Buyurtmani yakunlash uchun pastdagi tugma orqali telefon raqamingizni yuboring."
        await message.answer(prompt, reply_markup=contact_keyboard(language))
        return
    if delivery_type == "delivery" and not order_data.get("address"):
        await state.set_state(OrderStates.waiting_for_location)
        prompt = "📍 Отправьте геолокацию кнопкой ниже, чтобы завершить заказ." if language == "ru" else "📍 Buyurtmani yakunlash uchun pastdagi tugma orqali joylashuvingizni yuboring."
        await message.answer(prompt, reply_markup=location_keyboard(language))
        return
    await finalize_order(message, message.bot, message.from_user.id, order_data, state)
