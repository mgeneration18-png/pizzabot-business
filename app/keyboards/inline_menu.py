from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from app.domain.menu_categories import category_label


def get_category_keyboard(language="ru", include_other=False):
    keys = ["pizza", "salad", "snack"] + (["other"] if include_other else [])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=category_label(key, language), callback_data=f"menu_category:{key}")]
        for key in keys
    ])


def get_back_to_categories_button(language="ru"):
    return InlineKeyboardButton(
        text="← Bo‘limlarga qaytish" if language == "uz" else "← К разделам",
        callback_data="menu_categories",
    )


def get_pizza_keyboard(pizzas, language="ru", icon="🍕", back=False):
    buttons = []
    for pizza in pizzas:
        pizza_id, name, description, price = pizza[:4]
        currency = "so'm" if language == "uz" else "сум"
        buttons.append([InlineKeyboardButton(
            text=f"{icon} {name} — {price:,.0f} {currency}",
            callback_data=f"select_pizza:{pizza_id}",
        )])
    if back:
        buttons.append([get_back_to_categories_button(language)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_order_keyboard(language="ru"):
    checkout = "✅ Rasmiylashtirish" if language == "uz" else "✅ Оформить заказ"
    clear = "❌ Savatni tozalash" if language == "uz" else "❌ Очистить корзину"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=checkout, callback_data="checkout")],
        [InlineKeyboardButton(text=clear, callback_data="clear_cart")],
    ])
