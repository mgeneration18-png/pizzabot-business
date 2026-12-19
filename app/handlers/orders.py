import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, Message, ReplyKeyboardMarkup,
)

from app.config import CONTACT_PHONE
from app.database.queries import (
    get_order_items, get_user_language, get_user_orders, save_order,
)
from app.handlers.manager import send_order_to_manager
from app.i18n import t
from app.keyboards.main_menu import get_main_menu
from app.states.order_states import OrderStates

router = Router()


def delivery_keyboard(language):
    labels = ("🚚 Доставка", "🏃 Самовывоз") if language == "ru" else ("🚚 Yetkazib berish", "🏃 Olib ketish")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=labels[0], callback_data="order_type:delivery")],
        [InlineKeyboardButton(text=labels[1], callback_data="order_type:pickup")],
    ])


def contact_keyboard(language):
    label = "📱 Поделиться номером" if language == "ru" else "📱 Raqamni yuborish"
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=label, request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    )


def location_keyboard(language):
    label = "📍 Отправить геолокацию" if language == "ru" else "📍 Joylashuvni yuborish"
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=label, request_location=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    )


def payment_keyboard(language):
    cash, card = (("💵 Наличными курьеру", "💳 Картой курьеру") if language == "ru"
                  else ("💵 Naqd pul", "💳 Karta orqali"))
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=cash, callback_data="payment:cash")],
        [InlineKeyboardButton(text=card, callback_data="payment:card")],
    ])


async def finalize_order(message: Message, bot, telegram_id: int, data: dict, state: FSMContext):
    """Save and confirm an order submitted from the bot flow or Mini App."""
    language = data.get("language", "ru")
    try:
        order_id, total_price = await save_order(
            telegram_id=telegram_id, full_name=data["full_name"], phone=data["phone"],
            address=data["address"], payment_method=data["payment_method"],
            cart=data.get("cart", {}), delivery_type=data.get("delivery_type", "delivery"),
        )
    except ValueError as error:
        await message.answer(str(error))
        await state.clear()
        return
    except Exception:
        logging.exception("Не удалось сохранить заказ")
        await message.answer("Не удалось сохранить заказ. Попробуйте ещё раз." if language == "ru" else "Buyurtma saqlanmadi. Qayta urinib ko'ring.")
        return

    manager_notified = False
    try:
        items = await get_order_items(order_id)
        manager_notified = await send_order_to_manager(
            bot=bot, order_id=order_id, telegram_id=telegram_id,
            full_name=data["full_name"], phone=data["phone"], address=data["address"],
            payment_method=data["payment_method"], total_price=total_price, items=items,
            delivery_type=data.get("delivery_type", "delivery"),
        )
    except Exception:
        logging.exception("Заказ №%s сохранён, но не передан менеджеру", order_id)

    await state.clear()
    delivery_label = (("Доставка" if language == "ru" else "Yetkazib berish")
                      if data.get("delivery_type") == "delivery"
                      else ("Самовывоз" if language == "ru" else "Olib ketish"))
    receipt = (f"✅ Заказ №{order_id} принят!\nПолучение: {delivery_label}\nАдрес: {data['address']}\nСумма: {total_price:,.0f} сум\nОплата: {data['payment_method']}"
               if language == "ru" else f"✅ {order_id}-buyurtma qabul qilindi!\nOlish: {delivery_label}\nManzil: {data['address']}\nJami: {total_price:,.0f} so'm\nTo'lov: {data['payment_method']}")
    if manager_notified:
        receipt += "\n📨 Менеджер получил заказ." if language == "ru" else "\n📨 Menejer buyurtmani oldi."
    else:
        phone_text = f" {CONTACT_PHONE}" if CONTACT_PHONE else (" в разделе «Контакты»" if language == "ru" else " aloqa bo'limida")
        receipt += f"\n⚠️ Уведомить менеджера не удалось. Свяжитесь с нами{phone_text}." if language == "ru" else f"\n⚠️ Menejerga xabar yuborilmadi. Biz bilan bog'laning{phone_text}."
    await message.answer(receipt, reply_markup=get_main_menu(language, telegram_id))


@router.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("cart"):
        await callback.answer("Корзина пуста." if data.get("language", "ru") == "ru" else "Savat bo'sh.", show_alert=True)
        return
    language = data.get("language") or await get_user_language(callback.from_user.id)
    await state.update_data(language=language)
    await state.set_state(OrderStates.waiting_for_delivery_type)
    prompt = "Как получить заказ?" if language == "ru" else "Buyurtmani qanday olasiz?"
    await callback.message.answer(prompt, reply_markup=delivery_keyboard(language))
    await callback.answer()


@router.callback_query(OrderStates.waiting_for_delivery_type, F.data.in_({"order_type:delivery", "order_type:pickup"}))
async def choose_order_type(callback: CallbackQuery, state: FSMContext):
    delivery_type = callback.data.split(":", 1)[1]
    data = await state.get_data()
    language = data.get("language", "ru")
    await state.update_data(delivery_type=delivery_type)
    await state.set_state(OrderStates.waiting_for_contact)
    if language == "ru":
        prompt = ("Для заказа поделитесь своим номером кнопкой ниже.\n\nТелефон и геолокация будут переданы менеджеру вместе с заказом."
                  if delivery_type == "delivery" else "Для заказа поделитесь своим номером кнопкой ниже.\n\nНомер телефона будет передан менеджеру вместе с заказом.")
    else:
        prompt = ("Buyurtma uchun pastdagi tugma orqali telefon raqamingizni yuboring.\n\nTelefon va joylashuvingiz buyurtma bilan menejerga yuboriladi."
                  if delivery_type == "delivery" else "Buyurtma uchun pastdagi tugma orqali telefon raqamingizni yuboring.\n\nTelefon raqamingiz buyurtma bilan menejerga yuboriladi.")
    await callback.message.answer(prompt, reply_markup=contact_keyboard(language))
    await callback.answer()

@router.message(OrderStates.waiting_for_contact, F.contact)
async def get_customer_contact(message: Message, state: FSMContext):
    contact = message.contact
    if contact.user_id and contact.user_id != message.from_user.id:
        await message.answer("Отправьте, пожалуйста, свой номер кнопкой ниже." if (await state.get_data()).get("language", "ru") == "ru" else "Iltimos, o'z raqamingizni tugma orqali yuboring.")
        return
    data = await state.get_data()
    language = data.get("language", "ru")
    full_name = " ".join(filter(None, [contact.first_name, contact.last_name])) or message.from_user.full_name
    await state.update_data(phone=contact.phone_number, full_name=full_name)
    if data.get("order_from_mini_app"):
        updated = {**data, "phone": contact.phone_number, "full_name": full_name}
        if data.get("delivery_type") == "delivery" and not data.get("address"):
            await state.set_state(OrderStates.waiting_for_location)
            prompt = "📍 Местоположение не получено из приложения. Отправьте его кнопкой ниже." if language == "ru" else "📍 Ilovadan joylashuv olinmadi. Pastdagi tugma orqali yuboring."
            await message.answer(prompt, reply_markup=location_keyboard(language))
            return
        await finalize_order(message, message.bot, message.from_user.id, updated, state)
        return
    if data.get("delivery_type") == "delivery":
        await state.set_state(OrderStates.waiting_for_location)
        prompt = "Теперь отправьте местоположение доставки кнопкой ниже." if language == "ru" else "Endi pastdagi tugma orqali yetkazib berish joylashuvini yuboring."
        await message.answer(prompt, reply_markup=location_keyboard(language))
    else:
        await state.update_data(address="Самовывоз" if language == "ru" else "Olib ketish")
        await state.set_state(OrderStates.waiting_for_payment)
        prompt = "Выберите способ оплаты:" if language == "ru" else "To'lov turini tanlang:"
        await message.answer(prompt, reply_markup=payment_keyboard(language))


@router.message(OrderStates.waiting_for_contact)
async def contact_required(message: Message, state: FSMContext):
    language = (await state.get_data()).get("language", "ru")
    await message.answer("Нажмите кнопку, чтобы поделиться номером." if language == "ru" else "Raqamni yuborish tugmasini bosing.")


@router.message(OrderStates.waiting_for_location, F.location)
async def get_customer_location(message: Message, state: FSMContext):
    location = message.location
    address = f"Геолокация: https://maps.google.com/?q={location.latitude},{location.longitude}"
    await state.update_data(address=address, latitude=location.latitude, longitude=location.longitude)
    data = await state.get_data()
    language = data.get("language", "ru")
    if data.get("order_from_mini_app") and data.get("phone"):
        await finalize_order(message, message.bot, message.from_user.id, data, state)
        return
    await state.set_state(OrderStates.waiting_for_payment)
    prompt = "Местоположение получено. Выберите способ оплаты:" if language == "ru" else "Joylashuv qabul qilindi. To'lov turini tanlang:"
    await message.answer(prompt, reply_markup=payment_keyboard(language))


@router.message(OrderStates.waiting_for_location)
async def location_required(message: Message, state: FSMContext):
    language = (await state.get_data()).get("language", "ru")
    await message.answer("Нажмите кнопку, чтобы отправить местоположение." if language == "ru" else "Joylashuvni yuborish tugmasini bosing.")


@router.callback_query(OrderStates.waiting_for_payment, F.data.in_({"payment:cash", "payment:card"}))
async def get_payment_method(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    language = data.get("language", "ru")
    payment_method = ({"payment:cash": "Наличными курьеру", "payment:card": "Картой курьеру"}
                      if language == "ru" else {"payment:cash": "Naqd pul", "payment:card": "Karta orqali"})[callback.data]
    data["payment_method"] = payment_method
    await finalize_order(callback.message, callback.bot, callback.from_user.id, data, state)
    await callback.answer("Заказ оформлен!" if language == "ru" else "Buyurtma rasmiylashtirildi!")


@router.message(F.contact)
async def save_shared_contact(message: Message, state: FSMContext):
    """Store the phone shared from the Mini App before its order payload arrives."""
    contact = message.contact
    if contact.user_id and contact.user_id != message.from_user.id:
        return
    data = await state.get_data()
    current_state = await state.get_state()
    if data.get("order_from_mini_app") or current_state is None:
        full_name = " ".join(filter(None, [contact.first_name, contact.last_name])) or message.from_user.full_name
        await state.update_data(phone=contact.phone_number, full_name=full_name)


@router.message(F.text.in_({"📦 Мои заказы", "📦 Buyurtmalarim"}))
async def show_my_orders(message: Message):
    orders = await get_user_orders(message.from_user.id)
    if not orders:
        language = await get_user_language(message.from_user.id)
        await message.answer("У вас пока нет оформленных заказов." if language == "ru" else "Sizda hali buyurtmalar yo'q.")
        return
    language = await get_user_language(message.from_user.id)
    text = ["📦 Ваши последние заказы:" if language == "ru" else "📦 Oxirgi buyurtmalaringiz:"]
    for order_id, total_price, payment_method, status, created_at, items in orders:
        if text[0].startswith("📦 Ваши"):
            text.append(f"\nЗаказ №{order_id} от {created_at}\nСтатус: {status}\nОплата: {payment_method}\nПозиции:")
        else:
            uz_status = {"Новый": "Yangi", "В работе": "Jarayonda", "Выполнен": "Bajarildi"}.get(status, status)
            text.append(f"\n{order_id}-buyurtma ({created_at})\nHolati: {uz_status}\nTo'lov: {payment_method}\nTarkibi:")
        for name, quantity, price in items:
            shown_name = name if language == "ru" else {"Маргарита": "Margarita", "Пепперони": "Pepperoni", "4 сыра": "4 xil pishloq", "Гавайская": "Gavayi", "Мясная": "Go'shtli"}.get(name, name)
            currency = "сум" if language == "ru" else "so'm"
            text.append(f"\n• {shown_name} × {quantity} — {price * quantity:,.0f} {currency}")
        currency = "сум" if language == "ru" else "so'm"
        text.append(f"\nJami: {total_price:,.0f} {currency}")
    await message.answer("".join(text))
