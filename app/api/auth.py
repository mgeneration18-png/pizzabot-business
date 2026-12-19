import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


class InitDataError(ValueError):
    """Raised when Telegram Mini App initData cannot be trusted."""


def validate_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 3600,
    now: int | None = None,
) -> dict:
    """Validate Telegram Web App initData and return its decoded fields.

    The returned user is trustworthy only because the whole initData signature
    has been verified. Callers must still validate every business field in API
    request bodies independently.
    """
    if not isinstance(init_data, str) or not init_data or len(init_data) > 16_384:
        raise InitDataError("Missing or oversized initData")
    if not bot_token:
        raise InitDataError("Bot token is not configured")

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as error:
        raise InitDataError("Malformed initData") from error

    values = {}
    for key, value in pairs:
        if key in values:
            raise InitDataError("Duplicate initData field")
        values[key] = value

    received_hash = values.pop("hash", None)
    if not received_hash or len(received_hash) != 64:
        raise InitDataError("Missing initData hash")

    data_check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise InitDataError("Invalid initData signature")

    try:
        auth_date = int(values["auth_date"])
    except (KeyError, TypeError, ValueError) as error:
        raise InitDataError("Missing or invalid auth_date") from error

    current_time = int(time.time()) if now is None else int(now)
    age = current_time - auth_date
    if age < -30 or age > max_age_seconds:
        raise InitDataError("Expired initData")

    if "user" not in values:
        raise InitDataError("Missing Telegram user")
    try:
        user = json.loads(values["user"])
    except (TypeError, json.JSONDecodeError) as error:
        raise InitDataError("Malformed Telegram user") from error
    if not isinstance(user, dict) or not isinstance(user.get("id"), int) or isinstance(user.get("id"), bool):
        raise InitDataError("Invalid Telegram user")

    return {**values, "auth_date": auth_date, "user": user}
