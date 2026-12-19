from aiogram import F, Router
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.database.queries import get_user_language
from app.config import (
    CONTACT_ADDRESS,
    CONTACT_NAME,
    CONTACT_PHONE,
    CONTACT_TELEGRAM,
)

router = Router()


@router.message(F.text.in_({"☎️ Контакты", "☎️ Aloqa"}))
async def show_contacts(message: Message):
    language = await get_user_language(message.from_user.id)
    contacts = ["☎️ <b>Pitseriya bilan aloqa</b>" if language == "uz" else "☎️ <b>Контакты пиццерии</b>"]
    if CONTACT_NAME:
        contacts.append(f"👤 {CONTACT_NAME}")
    if CONTACT_PHONE:
        contacts.append(f"📞 {CONTACT_PHONE}")
    if CONTACT_ADDRESS:
        contacts.append(f"📍 {CONTACT_ADDRESS}")
    if CONTACT_TELEGRAM:
        contacts.append(f"✉️ Telegram: {CONTACT_TELEGRAM}")

    if len(contacts) == 1:
        contacts.append("Aloqa ma'lumotlari hali sozlanmagan." if language == "uz" else "Контактная информация пока не настроена.")

    if language == "uz":
        contacts = [line.replace("Пиццерия", "Pitseriya") for line in contacts]
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="👨‍💼 Menejerni chaqirish" if language == "uz" else "👨‍💼 Позвать менеджера",
                callback_data="call_manager",
            )]
        ]
    )
    await message.answer(
        "\n".join(contacts),
        parse_mode="HTML",
        reply_markup=keyboard,
    )
