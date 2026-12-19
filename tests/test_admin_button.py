import unittest
from unittest.mock import patch

from app.keyboards import main_menu


class AdminButtonTests(unittest.TestCase):
    def setUp(self):
        self.url_patch = patch.object(main_menu, "ADMIN_APP_URL", "https://admin.example.test/admin")
        self.id_patch = patch.object(main_menu, "ADMIN_ID", 12345)
        self.mini_patch = patch.object(main_menu, "MINI_APP_URL", "https://shop.example.test")
        self.url_patch.start(); self.id_patch.start(); self.mini_patch.start()

    def tearDown(self):
        self.url_patch.stop(); self.id_patch.stop(); self.mini_patch.stop()

    def test_admin_sees_separate_admin_web_app_button(self):
        markup = main_menu.get_main_menu("ru", 12345)
        buttons = [button for row in markup.keyboard for button in row]
        admin = next(button for button in buttons if button.text == "⚙️ Админ-панель")
        self.assertEqual(admin.web_app.url, "https://admin.example.test/admin")

    def test_other_users_do_not_see_admin_button(self):
        markup = main_menu.get_main_menu("ru", 87654)
        buttons = [button for row in markup.keyboard for button in row]
        self.assertFalse(any("Админ" in button.text for button in buttons))

    def test_owner_gets_telegram_panel_without_web_url(self):
        with patch.object(main_menu, "ADMIN_APP_URL", "http://127.0.0.1:8000/admin"):
            markup = main_menu.get_main_menu("ru", 12345)
        buttons = [button for row in markup.keyboard for button in row]
        admin = next(button for button in buttons if button.text == "⚙️ Админка")
        self.assertIsNone(admin.web_app)


if __name__ == "__main__":
    unittest.main()
