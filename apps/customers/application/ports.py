from dataclasses import dataclass


@dataclass(frozen=True)
class Admission:
    allowed: bool
    retry_after: int | None = None


@dataclass(frozen=True)
class CustomerPolicySnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class CustomerSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class CustomerPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


class CustomerNotFound(Exception):
    pass


class CustomerValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Customer validation failed.")


class CustomerConflict(Exception):
    pass


class StaleCustomer(Exception):
    pass


class CustomerPreconditionRequired(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__("Rate limited.")


class Unavailable(Exception):
    def __init__(self, retry_after=None):
        self.retry_after = retry_after
        super().__init__("Service unavailable.")
