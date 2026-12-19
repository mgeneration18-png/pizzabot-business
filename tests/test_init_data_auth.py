import hashlib
import hmac
import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlencode


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.api.auth import InitDataError, validate_init_data  # noqa: E402


BOT_TOKEN = "123456:test-token-for-unit-tests"
NOW = 1_800_000_000


def signed_init_data(**overrides):
    values = {
        "auth_date": str(NOW),
        "query_id": "AAE-test-query",
        "user": json.dumps({"id": 12345, "first_name": "Test", "language_code": "ru"}, separators=(",", ":")),
    }
    values.update(overrides)
    check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class InitDataValidationTests(unittest.TestCase):
    def test_accepts_valid_signed_init_data(self):
        result = validate_init_data(signed_init_data(), BOT_TOKEN, now=NOW)
        self.assertEqual(result["user"]["id"], 12345)
        self.assertEqual(result["auth_date"], NOW)

    def test_rejects_modified_user(self):
        init_data = signed_init_data().replace("Test", "Evil")
        with self.assertRaises(InitDataError):
            validate_init_data(init_data, BOT_TOKEN, now=NOW)

    def test_rejects_expired_data(self):
        init_data = signed_init_data()
        with self.assertRaises(InitDataError):
            validate_init_data(init_data, BOT_TOKEN, now=NOW + 3601)

    def test_rejects_future_auth_date(self):
        init_data = signed_init_data(auth_date=str(NOW + 31))
        with self.assertRaises(InitDataError):
            validate_init_data(init_data, BOT_TOKEN, now=NOW)

    def test_rejects_missing_hash(self):
        init_data = signed_init_data()
        init_data = "&".join(part for part in init_data.split("&") if not part.startswith("hash="))
        with self.assertRaises(InitDataError):
            validate_init_data(init_data, BOT_TOKEN, now=NOW)

    def test_rejects_duplicate_fields(self):
        init_data = signed_init_data() + "&query_id=attacker"
        with self.assertRaises(InitDataError):
            validate_init_data(init_data, BOT_TOKEN, now=NOW)


if __name__ == "__main__":
    unittest.main()
