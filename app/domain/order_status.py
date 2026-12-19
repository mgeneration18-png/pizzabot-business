"""Order status names shared by the bot and the admin panel."""

NEW = "Новый"
IN_PROGRESS = "В работе"
COMPLETED = "Выполнен"
CANCELLED = "Отменён"

ORDER_STATUSES = frozenset({NEW, IN_PROGRESS, COMPLETED, CANCELLED})


def is_order_status(value: object) -> bool:
    return isinstance(value, str) and value in ORDER_STATUSES


ALLOWED_TRANSITIONS = {
    NEW: frozenset({IN_PROGRESS, CANCELLED}),
    IN_PROGRESS: frozenset({COMPLETED, CANCELLED}),
    COMPLETED: frozenset(),
    CANCELLED: frozenset(),
}


def can_transition(current, target):
    return (is_order_status(current) and is_order_status(target)
            and (current == target or target in ALLOWED_TRANSITIONS[current]))


class OrderTransitionError(ValueError):
    """The requested status change is not allowed from the current status."""
