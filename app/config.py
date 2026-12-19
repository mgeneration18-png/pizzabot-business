import os

from dotenv import load_dotenv

# Загружаем переменные из файла .env
load_dotenv()


# Токен Telegram-бота
BOT_TOKEN = os.getenv("BOT_TOKEN")

# Telegram ID администратора
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

# Путь к базе данных
DATABASE_PATH = os.getenv("DATABASE_PATH", "pizza.db")

# Необязательно: PostgreSQL DSN. Если пуст, используется локальная SQLite база.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()


# Проверяем наличие токена
if not BOT_TOKEN or BOT_TOKEN == "ВСТАВИМ_ТОКЕН_ПОЗЖЕ":
    raise ValueError(
        "Необходимо указать BOT_TOKEN в файле .env"
    )

# Контактная информация пиццерии (задаётся в .env)
CONTACT_PHONE = os.getenv("CONTACT_PHONE", "").strip()
CONTACT_ADDRESS = os.getenv("CONTACT_ADDRESS", "").strip()
CONTACT_TELEGRAM = os.getenv("CONTACT_TELEGRAM", "").strip()

CONTACT_NAME = os.getenv("CONTACT_NAME", "").strip()
MANAGER_CHAT_ID = os.getenv("MANAGER_CHAT_ID", "").strip() or ADMIN_ID or None
MINI_APP_URL = os.getenv("MINI_APP_URL", "").strip()
ADMIN_APP_URL = os.getenv("ADMIN_APP_URL", "").strip()
