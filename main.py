import asyncio

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from app.config import BOT_TOKEN
from app.database.db import create_tables
from app.database.queries import add_initial_menu
from app.handlers.start import router as start_router
from app.handlers.menu import router as menu_router
from app.handlers.cart import router as cart_router
from app.handlers.orders import router as orders_router
from app.handlers.contacts import router as contacts_router
from app.handlers.manager import router as manager_router
from app.handlers.admin_panel import router as admin_router


async def main():
    """Запускает PizzaBot и подключает все обработчики."""
    bot = Bot(token=BOT_TOKEN)
    await bot.set_my_commands([
        BotCommand(command="start", description="Открыть PizzaBot / Ilovani ochish"),
    ])
    dp = Dispatcher()

    dp.include_router(admin_router)
    dp.include_router(start_router)
    dp.include_router(menu_router)
    dp.include_router(cart_router)
    dp.include_router(orders_router)
    dp.include_router(contacts_router)
    dp.include_router(manager_router)

    await create_tables()
    await add_initial_menu()

    print("PizzaBot запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
