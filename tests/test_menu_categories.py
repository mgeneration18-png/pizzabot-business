import unittest

from app.domain.menu_categories import category_key, category_label
from app.keyboards.inline_menu import get_category_keyboard, get_pizza_keyboard


class MenuCategoryTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(category_key("Пицца"), "pizza")
        self.assertEqual(category_key(" Salatlar "), "salad")
        self.assertEqual(category_key("Закуски"), "snack")
        self.assertEqual(category_key("drinks"), "other")

    def test_labels(self):
        self.assertEqual(category_label("salad", "ru"), "Салаты")
        self.assertEqual(category_label("snack", "uz"), "Gazaklar")

    def test_navigation_buttons(self):
        sections = get_category_keyboard("ru").inline_keyboard
        self.assertEqual([row[0].text for row in sections], ["Пицца", "Салаты", "Закуски"])
        choices = get_pizza_keyboard([(1, "Салат", "", 100)], back=True).inline_keyboard
        self.assertEqual(choices[-1][0].callback_data, "menu_categories")
