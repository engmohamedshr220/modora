from apps.orders.domain.errors import InvalidMenuItemTransition, InvalidOrderTransition

MENU_ITEM_STATUSES = ("draft", "published", "archived")
ORDER_STATUSES = ("submitted", "confirmed", "preparing", "ready", "completed", "cancelled")
ORDER_SOURCES = ("dashboard", "api", "public")
TERMINAL_ORDER_STATUSES = frozenset({"completed", "cancelled"})

MENU_ITEM_TRANSITIONS: dict[str, tuple[frozenset[str], str, str | None]] = {
    "publish": (frozenset({"draft"}), "published", "published_at"),
    "unpublish": (frozenset({"published"}), "draft", None),
    "archive": (frozenset({"draft", "published"}), "archived", "archived_at"),
}

ORDER_TRANSITIONS: dict[str, tuple[frozenset[str], str, str, str]] = {
    "confirm": (frozenset({"submitted"}), "confirmed", "confirmed_at", "order.confirmed"),
    "prepare": (frozenset({"confirmed"}), "preparing", "preparing_at", "order.preparing"),
    "ready": (frozenset({"preparing"}), "ready", "ready_at", "order.ready"),
    "complete": (frozenset({"ready"}), "completed", "completed_at", "order.completed"),
    "cancel": (
        frozenset({"submitted", "confirmed", "preparing", "ready"}),
        "cancelled",
        "cancelled_at",
        "order.cancelled",
    ),
}

ORDER_ACTION_EVENT_TYPES = {action: spec[3] for action, spec in ORDER_TRANSITIONS.items()}


def can_edit_menu_item(status: str) -> bool:
    return status in ("draft", "published")


def can_transition_menu_item(status: str, action: str) -> bool:
    spec = MENU_ITEM_TRANSITIONS.get(action)
    if spec is None:
        return False
    return status in spec[0]


def next_menu_item_status(status: str, action: str) -> tuple[str, str | None]:
    spec = MENU_ITEM_TRANSITIONS.get(action)
    if spec is None or status not in spec[0]:
        raise InvalidMenuItemTransition(f"Cannot {action} menu item in status {status}.")
    return spec[1], spec[2]


def can_transition_order(status: str, action: str) -> bool:
    spec = ORDER_TRANSITIONS.get(action)
    if spec is None:
        return False
    return status in spec[0]


def next_order_status(status: str, action: str) -> tuple[str, str, str]:
    spec = ORDER_TRANSITIONS.get(action)
    if spec is None or status not in spec[0]:
        raise InvalidOrderTransition(f"Cannot {action} order in status {status}.")
    return spec[1], spec[2], spec[3]
