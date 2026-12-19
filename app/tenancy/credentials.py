"""Resolve bot credentials from approved secret references only.

Database rows may contain a reference such as ``env:BOT_TOKEN``; they must
never contain the token itself. Production secret-manager providers can be
added behind this interface without changing tenant routing.
"""
import os
import re
from collections.abc import Mapping


class BotCredentialError(ValueError):
    """The secret reference is unsupported or resolves to no credential."""


_ENV_REFERENCE = re.compile(r"env:([A-Z][A-Z0-9_]{0,127})\Z")


def resolve_bot_token(secret_ref: str, environ: Mapping[str, str] | None = None) -> str:
    match = _ENV_REFERENCE.fullmatch(secret_ref or "")
    if match is None:
        raise BotCredentialError("Unsupported bot credential reference")
    token = (os.environ if environ is None else environ).get(match.group(1), "")
    if not token or not token.strip():
        raise BotCredentialError("Bot credential is not configured")
    return token.strip()
