"""Owner's management menu in Telegram."""
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.database.queries import (
    get_admin_catalog, get_tenant_orders, has_tenant_role, create_catalog_item, update_catalog_item,
)
from app.database.reports import sales_report
from app.handlers.manager import _set_status_and_notify
from app.domain.order_status import NEW, IN_PROGRESS, CANCELLED

router = Router()
ROLES = {"owner", "admin", "manager"}


def panel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Отчёты", callback_data="admin_panel:reports")],
        [InlineKeyboardButton(text="📦 Последние заказы", callback_data="admin_panel:orders")],
        [InlineKeyboardButton(text="🍽 Меню ресторана", callback_data="admin_panel:catalog")],
    ])


def report_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=f"admin_panel:days:{days}")]
        for label, days in (("Сегодня", 1), ("7 дней", 7), ("30 дней", 30))
    ] + [[InlineKeyboardButton(text="← Админка", callback_data="admin_panel:home")]])


async def show_report(message, days):
    end = datetime.now(timezone.utc).date()
    report = await sales_report(end - timedelta(days=days - 1), end)
    lines = [f"📊 Отчёт за {days} дн. (UTC)",
             f"Заказов: {report['orders']}",
             f"Выполнено: {report['completed']}",
             f"Выручка выполненных: {report['revenue']:,.0f} сум",
             f"Средний чек выполненных: {report['average_completed']:,.0f} сум"]
    if report["top_items"]:
        lines.append("\nПопулярные блюда")
        lines.extend(f"• {item['name']} × {item['quantity']}" for item in report["top_items"][:5])
    await message.answer("\n".join(lines), reply_markup=report_keyboard(), parse_mode=None)


@router.message(Command("admin"))
@router.message(F.text.in_({"⚙️ Админка", "⚙️ Boshqaruv paneli"}))
async def open_admin(message: Message):
    if not await has_tenant_role(message.from_user.id, ROLES):
        await message.answer("Нет доступа к админке.")
        return
    await message.answer("⚙️ Админка\nВыберите раздел.", reply_markup=panel_keyboard())


@router.callback_query(F.data.startswith("admin_panel:"))
async def admin_action(callback: CallbackQuery):
    if not await has_tenant_role(callback.from_user.id, ROLES):
        await callback.answer("Нет доступа.", show_alert=True)
        return
    action = callback.data.removeprefix("admin_panel:")
    message = callback.message
    if action == "home":
        await message.answer("⚙️ Админка\nВыберите раздел.", reply_markup=panel_keyboard())
    elif action == "reports":
        await message.answer("Выберите период отчёта.", reply_markup=report_keyboard())
    elif action in {"days:1", "days:7", "days:30"}:
        await show_report(message, int(action.split(":")[1]))
    elif action == "orders":
        rows = await get_tenant_orders(limit=5)
        if not rows:
            await message.answer("Заказов пока нет.", reply_markup=panel_keyboard())
        for row in rows:
            await message.answer(
                f"Заказ №{row.id}\nСтатус: {row.status}\nСумма: {row.total_price:,.0f} сум",
                reply_markup=order_buttons(row), parse_mode=None,
            )
    elif action == "catalog" or action.startswith("catalog:"):
        try:
            page = int(action.split(":")[1]) if ":" in action else 0
        except ValueError:
            page = 0
        await show_catalog(message, max(0, page))
    await callback.answer()


class CatalogEdit(StatesGroup):
    price = State()
    new_name = State()
    new_price = State()


async def show_catalog(message, page=0):
    rows = await get_admin_catalog()
    page = min(page, max(0, (len(rows) - 1) // 8))
    buttons = [
        [InlineKeyboardButton(text=f"{row.name} · {row.price:,.0f} сум",
                              callback_data=f"admin_item:open:{row.id}")]
        for row in rows[page * 8:page * 8 + 8]
    ]
    navigation = []
    if page:
        navigation.append(InlineKeyboardButton(text="←", callback_data=f"admin_panel:catalog:{page - 1}"))
    if (page + 1) * 8 < len(rows):
        navigation.append(InlineKeyboardButton(text="→", callback_data=f"admin_panel:catalog:{page + 1}"))
    if navigation:
        buttons.append(navigation)
    buttons.append([InlineKeyboardButton(text="＋ Новая позиция", callback_data="admin_item:create")])
    buttons.append([InlineKeyboardButton(text="← Админка", callback_data="admin_panel:home")])
    await message.answer(f"🍽 Меню ресторана · {len(rows)} позиций",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=None)


@router.callback_query(F.data.startswith("admin_item:"))
async def edit_item(callback: CallbackQuery, state: FSMContext):
    if not await has_tenant_role(callback.from_user.id, ROLES):
        await callback.answer("Нет доступа.", show_alert=True)
        return
    parts = callback.data.split(":")
    if parts == ["admin_item", "create"]:
        await state.clear()
        await state.set_state(CatalogEdit.new_name)
        await callback.message.answer("Введите название новой позиции или /cancel.")
    elif len(parts) == 3 and parts[1] in {"open", "toggle", "price"} and parts[2].isdigit():
        item = next((r for r in await get_admin_catalog() if r.id == int(parts[2])), None)
        if item is None:
            await callback.answer("Позиция не найдена.", show_alert=True)
            return
        if parts[1] == "price":
            await state.clear()
            await state.update_data(item_id=item.id)
            await state.set_state(CatalogEdit.price)
            await callback.message.answer("Введите новую цену в сумах или /cancel.")
        else:
            if parts[1] == "toggle":
                await update_catalog_item(item.id, {"is_available": not item.is_available})
                item = next(r for r in await get_admin_catalog() if r.id == item.id)
            buttons = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Изменить цену", callback_data=f"admin_item:price:{item.id}")],
                [InlineKeyboardButton(text="Скрыть" if item.is_available else "Включить",
                                      callback_data=f"admin_item:toggle:{item.id}")],
                [InlineKeyboardButton(text="← Меню", callback_data="admin_panel:catalog")],
            ])
            availability = "в продаже" if item.is_available else "скрыто"
            await callback.message.answer(f"{item.name}\n{item.price:,.0f} сум · {availability}",
                                          reply_markup=buttons, parse_mode=None)
    await callback.answer()


@router.message(Command("cancel"), CatalogEdit.price)
@router.message(Command("cancel"), CatalogEdit.new_name)
@router.message(Command("cancel"), CatalogEdit.new_price)
async def cancel_catalog_edit(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Изменение отменено.", reply_markup=panel_keyboard())


@router.message(CatalogEdit.new_name)
async def catalog_name(message: Message, state: FSMContext):
    if not await has_tenant_role(message.from_user.id, ROLES):
        await state.clear()
        return
    name = (message.text or "").strip()
    if not 1 <= len(name) <= 120:
        await message.answer("Введите название до 120 символов.")
        return
    await state.update_data(name=name)
    await message.answer("Выберите категорию.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=f"admin_category:{key}")]
        for key, label in (("pizza", "Пицца"), ("salad", "Салаты"), ("snack", "Закуски"), ("other", "Другое"))
    ]))


@router.callback_query(F.data.startswith("admin_category:"))
async def catalog_category(callback: CallbackQuery, state: FSMContext):
    category = callback.data.split(":", 1)[1]
    if (not await has_tenant_role(callback.from_user.id, ROLES)
            or await state.get_state() != CatalogEdit.new_name.state
            or category not in {"pizza", "salad", "snack", "other"}
            or not (await state.get_data()).get("name")):
        await callback.answer("Начните добавление заново.", show_alert=True)
        return
    await state.update_data(category=category)
    await state.set_state(CatalogEdit.new_price)
    await callback.message.answer("Введите цену в сумах или /cancel.")
    await callback.answer()


@router.message(CatalogEdit.price)
@router.message(CatalogEdit.new_price)
async def catalog_price(message: Message, state: FSMContext):
    if not await has_tenant_role(message.from_user.id, ROLES):
        await state.clear()
        return
    value = (message.text or "").strip()
    if len(value) > 9 or not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 100_000_000:
        await message.answer("Введите целую цену от 1 до 100 000 000.")
        return
    data = await state.get_data()
    if "item_id" in data:
        changed = await update_catalog_item(data["item_id"], {"price": int(value)})
    elif "name" in data and "category" in data:
        await create_catalog_item(name=data["name"], description=None, price=int(value),
                                  category=data["category"], photo_path=None)
        changed = True
    else:
        changed = False
    await state.clear()
    await message.answer("✅ Позиция сохранена." if changed else "Позиция не сохранена.",
                         reply_markup=panel_keyboard())


def order_buttons(row):
    buttons = []
    if row.status == NEW:
        buttons.append([InlineKeyboardButton(text="Взять в работу", callback_data=f"manager_start:{row.id}:{row.telegram_id}")])
    if row.status == IN_PROGRESS:
        buttons.append([InlineKeyboardButton(text="Завершить", callback_data=f"manager_done:{row.id}:{row.telegram_id}")])
    if row.status in {NEW, IN_PROGRESS}:
        code = "new" if row.status == NEW else "work"
        buttons.append([InlineKeyboardButton(text="Отменить", callback_data=f"admin_cancel:{row.id}:{row.telegram_id}:{code}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None


@router.callback_query(F.data.startswith("admin_cancel:"))
async def cancel_order(callback: CallbackQuery):
    try:
        _, order_id, telegram_id, code = callback.data.split(":")
        order_id, telegram_id = int(order_id), int(telegram_id)
        expected = {"new": NEW, "work": IN_PROGRESS}[code]
    except (ValueError, KeyError):
        await callback.answer("Не удалось определить заказ.", show_alert=True)
        return
    await _set_status_and_notify(callback, order_id, telegram_id, expected, CANCELLED,
                                 f"Заказ №{order_id} отменён. Свяжитесь с менеджером для уточнения.")
