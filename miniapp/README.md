# PizzaBot Mini App

Веб-клиент Mini App находится в `miniapp/`. Он использует Telegram Web Apps SDK, получает активный каталог и цены из PizzaBot API, показывает фотографии, переключает русский/узбекский интерфейс, собирает корзину и предлагает доставку или самовывоз. Контакт, геопозиция для доставки и способ оплаты при получении выбираются в Mini App.

## Как работает заказ

Mini App сначала отправляет заказ в HTTP API с `Telegram.WebApp.initData` и уникальным `Idempotency-Key`. Сервер проверяет подпись и возраст initData, повторно читает цены/доступность из базы и создаёт заказ. Если сервер явно отклоняет заказ из-за отсутствующего телефона или места доставки, клиент сохраняет прежний `Telegram.WebApp.sendData` fallback, чтобы бот запросил недостающие данные в чате. При сетевой ошибке Mini App показывает сообщение повтора и не пересылает автоматически тот же заказ через второй канал.

Каталог API использует названия/описания из текущей базы. Пока в схеме нет отдельного Uzbek-текста, для языка UZ временно показывается исходное название/описание из базы.

Для локального запуска API сначала запустите бота, чтобы инициализировать схему и seed-меню, затем из корня проекта выполните `python api_main.py`. Для другого API origin задайте только публичный HTTPS origin в `miniapp/config.js` через `window.PIZZABOT_API_URL`; секретов в этом файле быть не должно. Сервер должен иметь `MINI_APP_URL`, совпадающий с origin Mini App, чтобы CORS разрешал запросы.

## Публикация

1. Разместите содержимое папки `miniapp/` на HTTPS-хостинге как статический сайт. `index.html` должен открываться по адресу сайта; `style.css`, `app.js` и папка `assets/` должны оставаться рядом.
2. В `.env` проекта задайте `MINI_APP_URL=https://ваш-домен/`.
3. Укажите домен Mini App в настройках бота через @BotFather и перезапустите `main.py`.
4. В Telegram выберите язык, нажмите запуск бота, затем кнопку «Открыть приложение» в меню.

При настроенном HTTPS адресе в чате остаётся только кнопка запуска приложения. Telegram требует нажатие пользователем и не разрешает боту автоматически раскрывать Mini App при открытии чата.

Не добавляйте цены или полный каталог в `app.js`; изменяйте товары через серверный источник данных. Убедитесь, что фото каталога доступны в `app/assets/pizzas/`, поскольку API раздаёт только файлы из этой папки.
# Tenant selection for API requests

The Mini App reads an optional `tenant` query parameter (for example `?tenant=pizzabot`) and sends it as `X-Tenant-Slug`. The server resolves the slug to an active bot binding and verifies protected requests using that bot's token. Keep the bot token server-side; never put it in `config.js` or the page URL. Current production/runtime support for multiple polling bots and onboarding is not implemented yet.
