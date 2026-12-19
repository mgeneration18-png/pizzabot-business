"""Menu sections shared by Telegram menu navigation."""

CATEGORY_LABELS = {
    "pizza": ("Пицца", "Pitsa"),
    "salad": ("Салаты", "Salatlar"),
    "snack": ("Закуски", "Gazaklar"),
    "other": ("Другое", "Boshqa"),
}

_ALIASES = {
    "pizza": {"pizza", "pizzas", "пицца", "пиццы", "pitsa", "pitsalar"},
    "salad": {"salad", "salads", "салат", "салаты", "salat", "salatlar"},
    "snack": {"snack", "snacks", "appetizer", "appetizers", "закуска", "закуски", "gazak", "gazaklar"},
}


def category_key(value):
    normalized = str(value or "").strip().casefold()
    return next((key for key, aliases in _ALIASES.items() if normalized in aliases), "other")


def category_label(key, language="ru"):
    return CATEGORY_LABELS[key][1 if language == "uz" else 0]
