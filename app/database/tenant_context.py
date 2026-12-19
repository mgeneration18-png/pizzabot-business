"""Tenant selection for the current bot/API request."""
from contextvars import ContextVar


_tenant_id: ContextVar[int] = ContextVar("pizzabot_tenant_id", default=1)


def get_tenant_id() -> int:
    return _tenant_id.get()


def set_tenant_id(tenant_id: int):
    if int(tenant_id) < 1:
        raise ValueError("tenant_id must be a positive integer")
    return _tenant_id.set(int(tenant_id))


def reset_tenant_id(token) -> None:
    _tenant_id.reset(token)
