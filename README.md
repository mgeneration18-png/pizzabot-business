# PizzaBot

Телеграм-бот для заказов и управления пиццерией. В проект входят бот, Mini App, панель заказов, PostgreSQL и отчёты.

## Возможности

- Каталог с категориями, фотографиями и корзиной
- Доставка и самовывоз с контактами и геопозицией через Telegram
- Сохранение заказов и уведомление менеджера
- Telegram-админка для заказов и меню
- Веб-панель с отчётами по выручке, среднему чеку и популярным блюдам
- Mini App на русском и узбекском языках

Салаты и закуски в Mini App сейчас отмечены как тестовые образцы и недоступны для заказа.

## Локальный запуск

Создайте виртуальное окружение, установите зависимости и скопируйте пример настроек в локальный файл .env. Заполните BOT_TOKEN, ADMIN_ID и DATABASE_URL. Настоящие настройки подключения в репозитории не хранятся.

~~~~powershell
python -m venv .venv
\.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~~

Запустите бота и API. Боту нужен действующий токен Telegram и доступная база.

~~~~powershell
\.\.venv\Scripts\python.exe main.py
\.\.venv\Scripts\python.exe api_main.py
~~~~

DATABASE_URL задаёт адрес PostgreSQL. При пустой переменной бот использует SQLite. MINI_APP_URL задаёт HTTPS-адрес Mini App. ADMIN_APP_URL включает веб-панель владельца. Если адрес панели не указан, владельцу доступно управление в Telegram.

## Проверки

~~~~powershell
\.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
~~~~

~~~~sh
node --test tests/admin_dashboard.test.cjs tests/menu_categories.test.cjs
~~~~

## Структура

- app/ — бот, API, база и бизнес-логика
- adminapp/ — панель заказов, меню и отчётов
- miniapp/ — приложение заказов
- migrations/ — миграции базы данных
- scripts/ — скрипты базы
- tests/ — тесты

Атрибуция фотографий указана в miniapp/photo-credits.html и app/assets/pizzas/README.md.
