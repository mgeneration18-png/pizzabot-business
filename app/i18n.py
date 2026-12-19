TEXTS = {
    "ru": {
        "welcome": "🍕 Добро пожаловать в PizzaBot!\n\nСвежая пицца — несколько нажатий до заказа.",
        "start": "🚀 Запустить бота", "menu": "🍕 Меню", "cart": "🛒 Корзина",
        "orders": "📦 Мои заказы", "contacts": "☎️ Контакты",
        "manager": "👨‍💼 Позвать менеджера", "choose_action": "Выберите действие в меню ниже.",
    },
    "uz": {
        "welcome": "🍕 PizzaBot'ga xush kelibsiz!\n\nYangi pitsa — buyurtmagacha bir necha bosish.",
        "start": "🚀 Botni ishga tushirish", "menu": "🍕 Menyu", "cart": "🛒 Savat",
        "orders": "📦 Buyurtmalarim", "contacts": "☎️ Aloqa",
        "manager": "👨‍💼 Menejerni chaqirish", "choose_action": "Quyidagi menyudan tanlang.",
    },
}

def t(language: str, key: str) -> str:
    return TEXTS.get(language, TEXTS["ru"]).get(key, TEXTS["ru"].get(key, key))
