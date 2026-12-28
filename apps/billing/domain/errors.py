class BillingError(Exception):
    """Base error for billing domain and application rules."""


class BillingRecordNotFound(BillingError):
    """Raised when a billing record does not exist or is outside the caller scope."""


class InvalidBillingTransition(BillingError):
    """Raised when a billing record state transition is not permitted."""


class InvalidBillingInput(BillingError):
    """Raised when submitted billing input violates domain validation."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Invalid billing input.")


class StaleBillingVersion(BillingError):
    """Raised when If-Match ETag does not match the current billing record version."""


class BillingPreconditionRequired(BillingError):
    """Raised when a versioned mutation omits the required If-Match header."""


class BillingPermissionDenied(BillingError):
    """Raised when the caller lacks required billing permissions or scopes."""


class BillingEntitlementRequired(BillingError):
    """Raised when the workspace does not have the billing entitlement enabled."""


class BillingRateLimited(BillingError):
    """Raised when a caller exceeds the billing rate limit."""

    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__("Rate limited.")


class BillingUnavailable(BillingError):
    """Raised when a required billing dependency is temporarily unavailable."""

    def __init__(self, retry_after=None):
        self.retry_after = retry_after
        super().__init__("Billing service unavailable.")
