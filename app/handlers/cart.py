from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.database.queries import get_menu_item, get_user_language
from app.keyboards.inline_menu import get_back_to_categories_button, get_order_keyboard
from app.states.cart_states import CartStates

router = Router()
PIZZA_UZ = {"Маргарита": "Margarita", "Пепперони": "Pepperoni", "4 сыра": "4 xil pishloq", "Гавайская": "Gavayi", "Мясная": "Go'shtli"}


@router.callback_query(F.data.startswith("select_pizza:"))
async def select_pizza(callback: CallbackQuery, state: FSMContext):
    pizza_id = int(callback.data.split(":", 1)[1])
    await state.update_data(selected_pizza_id=pizza_id)
    await state.set_state(CartStates.choosing_quantity)
    language = await get_user_language(callback.from_user.id)
    await callback.message.answer(
        "Miqdorni 1 dan 20 gacha kiriting:" if language == "uz" else "Введите количество от 1 до 20:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[get_back_to_categories_button(language)]]),
    )
    await callback.answer()


@router.message(CartStates.choosing_quantity)
async def add_to_cart(message: Message, state: FSMContext):
    language = await get_user_language(message.from_user.id)
    if not message.text or not message.text.isdigit():
        await message.answer("1 dan 20 gacha butun son kiriting." if language == "uz" else "Введите целое число от 1 до 20.")
        return
    quantity = int(message.text)
    if not 1 <= quantity <= 20:
        await message.answer("Miqdor 1 dan 20 gacha bo'lishi kerak." if language == "uz" else "Количество должно быть от 1 до 20.")
        return
    data = await state.get_data()
    pizza_id = data.get("selected_pizza_id")
    if not pizza_id:
        await message.answer("Pitsani aniqlab bo'lmadi." if language == "uz" else "Не удалось определить выбранную пиццу.")
        await state.set_state(None)
        return
    cart = data.get("cart", {})
    key = str(pizza_id)
    cart[key] = cart.get(key, 0) + quantity
    await state.update_data(cart=cart)
    await state.set_state(None)
    await message.answer(f"✅ Savatga qo'shildi: {quantity} dona." if language == "uz" else f"✅ Добавлено в корзину: {quantity} шт.")


@router.message(F.text.in_({"🛒 Корзина", "🛒 Savat"}))
async def show_cart(message: Message, state: FSMContext):
    language = await get_user_language(message.from_user.id)
    cart = (await state.get_data()).get("cart", {})
    if not cart:
        await message.answer("🛒 Savatingiz bo'sh." if language == "uz" else "🛒 Ваша корзина пока пуста.")
        return
    rows, total = [], 0
    for pizza_id, quantity in cart.items():
        pizza = await get_menu_item(pizza_id)
        if not pizza:
            continue
        name, price = pizza
        if language == "uz":
            name = PIZZA_UZ.get(name, name)
        item_total = price * quantity
        total += item_total
        currency = "so'm" if language == "uz" else "сум"
        rows.append(f"🍕 {name} × {quantity} — {item_total:,.0f} {currency}")
    if not total:
        await message.answer("Savat ma'lumotini olish imkoni bo'lmadi." if language == "uz" else "Не удалось получить данные корзины.")
        return
    heading = "🛒 <b>Savatingiz:</b>" if language == "uz" else "🛒 <b>Ваша корзина:</b>"
    currency = "so'm" if language == "uz" else "сум"
    await message.answer(
        f"{heading}\n\n" + "\n".join(rows) + f"\n\n💰 <b>{total:,.0f} {currency}</b>",
        parse_mode="HTML", reply_markup=get_order_keyboard(language),
    )


@router.callback_query(F.data == "clear_cart")
async def clear_cart(callback: CallbackQuery, state: FSMContext):
    await state.update_data(cart={})
    language = await get_user_language(callback.from_user.id)
    await callback.message.edit_text("🛒 Savat tozalandi." if language == "uz" else "🛒 Корзина очищена.")
    await callback.answer("Tozalandi" if language == "uz" else "Корзина очищена!")
