import unittest

from app.tenancy.credentials import BotCredentialError, resolve_bot_token


class BotCredentialTests(unittest.TestCase):
    def test_resolves_environment_secret_reference(self):
        token = resolve_bot_token("env:BOT_TOKEN_TENANT_A", {
            "BOT_TOKEN_TENANT_A": "123456:fake-test-token",
        })
        self.assertEqual(token, "123456:fake-test-token")

    def test_rejects_plaintext_token_in_database_field(self):
        with self.assertRaises(BotCredentialError):
            resolve_bot_token("123456:raw-token", {})

    def test_rejects_missing_secret_and_unknown_provider(self):
        with self.assertRaises(BotCredentialError):
            resolve_bot_token("env:BOT_TOKEN_TENANT_A", {})
        with self.assertRaises(BotCredentialError):
            resolve_bot_token("vault://bots/tenant-a", {})


if __name__ == "__main__":
    unittest.main()
