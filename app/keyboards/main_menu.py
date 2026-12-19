from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, WebAppInfo
from app.i18n import t
from app.config import ADMIN_APP_URL, ADMIN_ID, MINI_APP_URL

def get_main_menu(language: str = "ru", telegram_user_id: int | None = None) -> ReplyKeyboardMarkup:
    admin_row = []
    if telegram_user_id and telegram_user_id == ADMIN_ID:
        if ADMIN_APP_URL.startswith("https://"):
            admin_row = [KeyboardButton(
                text="⚙️ Админ-панель" if language == "ru" else "⚙️ Boshqaruv paneli",
                web_app=WebAppInfo(url=ADMIN_APP_URL),
            )]
        else:
            admin_row = [KeyboardButton(text="⚙️ Админка" if language == "ru" else "⚙️ Boshqaruv paneli")]
    if MINI_APP_URL.startswith("https://"):
        keyboard = [[
            KeyboardButton(
                text="🍕 Заказать" if language == "ru" else "🍕 Buyurtma berish",
                web_app=WebAppInfo(url=MINI_APP_URL),
            )
        ]]
        if admin_row:
            keyboard.append(admin_row)
        return ReplyKeyboardMarkup(
            keyboard=keyboard,
            resize_keyboard=True,
            input_field_placeholder="Откройте приложение для заказа" if language == "ru" else "Buyurtma uchun ilovani oching",
        )
    keyboard = [
            [KeyboardButton(text=t(language, "menu")), KeyboardButton(text=t(language, "cart"))],
            [KeyboardButton(text=t(language, "orders")), KeyboardButton(text=t(language, "contacts"))],
            [KeyboardButton(text=t(language, "manager"))],
        ]
    if admin_row:
        keyboard.append(admin_row)
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True,
                               input_field_placeholder=t(language, "choose_action"))
