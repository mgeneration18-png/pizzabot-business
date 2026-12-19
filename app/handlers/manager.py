import html
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.config import MANAGER_CHAT_ID
from app.domain.order_status import NEW, IN_PROGRESS, COMPLETED
from app.database.queries import get_user_language, has_tenant_role, set_order_status

router = Router()
_DEFAULT_MANAGER_TARGET = object()


class ManagerReplyStates(StatesGroup):
    waiting_for_reply = State()


def get_manager_reply_keyboard(telegram_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="💬 Ответить клиенту",
                callback_data=f"manager_reply:{telegram_id}",
            )]
        ]
    )


def get_manager_order_keyboard(order_id: int, telegram_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="🛠 Взять в работу",
                callback_data=f"manager_start:{order_id}:{telegram_id}",
            )],
            [InlineKeyboardButton(
                text="✅ Завершить заказ",
                callback_data=f"manager_done:{order_id}:{telegram_id}",
            )],
            [InlineKeyboardButton(
                text="💬 Ответить клиенту",
                callback_data=f"manager_reply:{telegram_id}",
            )],
        ]
    )


async def send_order_to_manager(
    bot,
    order_id: int,
    telegram_id: int,
    full_name: str,
    phone: str,
    address: str,
    payment_method: str,
    total_price: float,
    items: list,
    delivery_type: str = "delivery",
    manager_chat_id=_DEFAULT_MANAGER_TARGET,
) -> bool:
    target_chat_id = MANAGER_CHAT_ID if manager_chat_id is _DEFAULT_MANAGER_TARGET else manager_chat_id
    if not target_chat_id:
        return False

    lines = [
        f"🍕 <b>Новый заказ №{order_id}</b>",
        f"👤 Клиент: {html.escape(full_name)}",
        f"📞 Телефон: {html.escape(phone)}",
        f"🚚 Получение: {'Доставка' if delivery_type == 'delivery' else 'Самовывоз'}",
        f"📍 Адрес / геолокация: {html.escape(address)}",
        "",
        "<b>Состав заказа:</b>",
    ]
    for name, quantity, price in items:
        lines.append(
            f"• {html.escape(name)} × {quantity} — {price * quantity:,.0f} сум"
        )
    lines.extend(
        [
            "",
            f"💰 <b>Итого: {total_price:,.0f} сум</b>",
            f"💳 Оплата: {html.escape(payment_method)}",
        ]
    )

    try:
        await bot.send_message(
            chat_id=target_chat_id,
            text="\n".join(lines),
            parse_mode="HTML",
            reply_markup=get_manager_order_keyboard(order_id, telegram_id),
        )
    except TelegramAPIError:
        logging.exception("Не удалось передать заказ №%s менеджеру", order_id)
        return False

    return True


async def _send_manager_request(bot, user) -> bool:
    if not MANAGER_CHAT_ID:
        return False

    username = f"@{user.username}" if user.username else "не указан"
    text = (
        "☎️ <b>Клиент просит связаться</b>\n"
        f"Имя: {html.escape(user.full_name)}\n"
        f"Telegram: {html.escape(username)}\n"
        f"ID клиента: <code>{user.id}</code>"
    )
    try:
        await bot.send_message(
            chat_id=MANAGER_CHAT_ID,
            text=text,
            parse_mode="HTML",
            reply_markup=get_manager_reply_keyboard(user.id),
        )
    except TelegramAPIError:
        logging.exception("Не удалось передать запрос менеджеру")
        return False

    return True


async def _set_status_and_notify(
    callback: CallbackQuery,
    order_id: int,
    telegram_id: int,
    expected_status: str,
    new_status: str,
    customer_message: str,
):
    if not await has_tenant_role(callback.from_user.id, {"owner", "admin", "manager"}):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        changed = await set_order_status(order_id, expected_status, new_status)
    except Exception:
        logging.exception("Не удалось изменить статус заказа №%s", order_id)
        await callback.answer("Не удалось обновить заказ.", show_alert=True)
        return

    if not changed:
        await callback.answer(
            "Заказ уже изменён или находится в другом статусе.",
            show_alert=True,
        )
        return

    try:
        await callback.bot.send_message(telegram_id, customer_message)
    except TelegramAPIError:
        logging.exception("Не удалось уведомить клиента о статусе заказа №%s", order_id)
        await callback.message.answer(
            f"Статус заказа №{order_id} обновлён, но клиент не получил уведомление."
        )
        await callback.answer("Статус обновлён.")
        return

    await callback.message.answer(
        f"Заказ №{order_id}: статус изменён на «{new_status}»."
    )
    await callback.answer("Статус обновлён.")


@router.callback_query(F.data.startswith("manager_start:"))
async def manager_start_order(callback: CallbackQuery):
    try:
        _, order_id, telegram_id = callback.data.split(":", 2)
        order_id = int(order_id)
        telegram_id = int(telegram_id)
    except (ValueError, AttributeError):
        await callback.answer("Не удалось определить заказ.", show_alert=True)
        return

    await _set_status_and_notify(
        callback,
        order_id,
        telegram_id,
        NEW,
        IN_PROGRESS,
        f"🛠 Заказ №{order_id} взят менеджером в работу.",
    )


@router.callback_query(F.data.startswith("manager_done:"))
async def manager_complete_order(callback: CallbackQuery):
    try:
        _, order_id, telegram_id = callback.data.split(":", 2)
        order_id = int(order_id)
        telegram_id = int(telegram_id)
    except (ValueError, AttributeError):
        await callback.answer("Не удалось определить заказ.", show_alert=True)
        return

    await _set_status_and_notify(
        callback,
        order_id,
        telegram_id,
        IN_PROGRESS,
        COMPLETED,
        f"✅ Заказ №{order_id} выполнен. Спасибо за заказ!",
    )


@router.message(F.text.in_({"👨‍💼 Позвать менеджера", "👨‍💼 Menejerni chaqirish"}))
async def call_manager_from_menu(message: Message):
    sent = await _send_manager_request(message.bot, message.from_user)
    language = await get_user_language(message.from_user.id)
    if sent:
        await message.answer("✅ So'rovingiz menejerga yuborildi. U shu yerda javob beradi." if language == "uz" else "✅ Запрос передан менеджеру. Он ответит вам здесь.")
    else:
        await message.answer("Menejer hozircha mavjud emas. Aloqa bo'limiga murojaat qiling." if language == "uz" else "Менеджер сейчас недоступен. Позвоните по номеру из раздела «Контакты».")


@router.callback_query(F.data == "call_manager")
async def call_manager_from_contacts(callback: CallbackQuery):
    sent = await _send_manager_request(callback.bot, callback.from_user)
    language = await get_user_language(callback.from_user.id)
    if sent:
        await callback.message.answer("✅ So'rovingiz menejerga yuborildi. U shu yerda javob beradi." if language == "uz" else "✅ Запрос передан менеджеру. Он ответит вам здесь.")
        await callback.answer("Menejerga xabar berildi." if language == "uz" else "Менеджер уведомлён.")
    else:
        await callback.answer(
            "Менеджер сейчас недоступен.",
            show_alert=True,
        )


@router.callback_query(F.data.startswith("manager_reply:"))
async def start_manager_reply(callback: CallbackQuery, state: FSMContext):
    if not await has_tenant_role(callback.from_user.id, {"owner", "admin", "manager"}):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        telegram_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Не удалось определить клиента.", show_alert=True)
        return

    await state.update_data(reply_to_telegram_id=telegram_id)
    await state.set_state(ManagerReplyStates.waiting_for_reply)
    await callback.message.answer("Напишите ответ клиенту одним сообщением:")
    await callback.answer()


@router.message(ManagerReplyStates.waiting_for_reply)
async def send_manager_reply(message: Message, state: FSMContext):
    if not await has_tenant_role(message.from_user.id, {"owner", "admin", "manager"}):
        await state.clear()
        return

    reply_text = (message.text or "").strip()
    if not reply_text:
        await message.answer("Введите текст ответа сообщением.")
        return

    data = await state.get_data()
    telegram_id = data.get("reply_to_telegram_id")
    if not telegram_id:
        await state.clear()
        await message.answer("Не удалось определить клиента для ответа.")
        return

    try:
        await message.bot.send_message(
            chat_id=telegram_id,
            text=f"💬 Ответ менеджера:\n\n{reply_text}",
        )
    except TelegramAPIError:
        logging.exception("Не удалось отправить ответ клиенту %s", telegram_id)
        await message.answer(
            "Не удалось доставить сообщение клиенту. Возможно, он заблокировал бота."
        )
        await state.clear()
        return

    await state.clear()
    await message.answer("✅ Ответ отправлен клиенту.")
