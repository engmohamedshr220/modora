class OrdersError(Exception):
    pass


class OrdersNotFound(OrdersError):
    pass


class OrdersPermissionDenied(OrdersError):
    pass


class OrdersEntitlementRequired(OrdersError):
    pass


class InvalidOrdersInput(OrdersError):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("Invalid orders input.")
        self.errors = errors


class InvalidMenuItemTransition(OrdersError):
    def __init__(self, message: str = "Menu item state change is not allowed."):
        super().__init__(message)


class InvalidOrderTransition(OrdersError):
    def __init__(self, message: str = "Order state change is not allowed."):
        super().__init__(message)


class MenuItemUnavailable(OrdersError):
    def __init__(self, item_ids: list[str] | None = None):
        super().__init__("One or more menu items are unavailable.")
        self.item_ids = item_ids or []


class OrdersPreconditionRequired(OrdersError):
    pass


class OrdersPreconditionFailed(OrdersError):
    pass


class OrdersRateLimited(OrdersError):
    def __init__(self, retry_after: int | None = None):
        super().__init__("Orders rate limit exceeded.")
        self.retry_after = retry_after


class OrdersUnavailable(OrdersError):
    def __init__(self, retry_after: int | None = None):
        super().__init__("Orders service is unavailable.")
        self.retry_after = retry_after
