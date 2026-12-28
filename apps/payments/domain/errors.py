"""Pure domain error types for provider-neutral payments (stdlib only)."""


class PaymentError(Exception):
    code: str = "internal_error"

    def __init__(self, message: str = "", *, code: str | None = None):
        if code is not None:
            self.code = code
        super().__init__(message or self.code)


class PaymentValidationError(PaymentError):
    code = "validation_error"

    def __init__(self, errors: list[tuple[str, str]] | tuple[tuple[str, str], ...]):
        self.errors = tuple(errors)
        super().__init__("validation_error")


class PaymentPermissionDeniedError(PaymentError):
    code = "forbidden"


class PaymentEntitlementRequiredError(PaymentError):
    code = "entitlement_required"


class PaymentConfigNotFoundError(PaymentError):
    code = "not_found"


class PaymentAttemptNotFoundError(PaymentError):
    code = "not_found"


class RefundNotFoundError(PaymentError):
    code = "not_found"


class BillingRecordNotFoundError(PaymentError):
    code = "not_found"


class PaymentConflictError(PaymentError):
    code = "conflict"


class StalePaymentVersionError(PaymentError):
    code = "stale_version"


class PaymentPreconditionRequiredError(PaymentError):
    code = "precondition_required"


class InvalidPaymentTransitionError(PaymentError):
    code = "invalid_state_transition"


class ReconciliationRequiredError(PaymentError):
    code = "reconciliation_required"


class RefundLimitExceededError(PaymentError):
    code = "refund_limit_exceeded"


class GatewayContractUnverifiedError(PaymentError):
    code = "gateway_contract_unverified"

    def __init__(self, provider: str, message: str | None = None):
        self.provider = provider
        super().__init__(
            message or f"Gateway '{provider}' contract is unverified pending official docs."
        )


class GatewayDisabledError(PaymentError):
    code = "sandbox_gateway_disabled"

    def __init__(self, provider: str = "sandbox"):
        self.provider = provider
        super().__init__(f"Gateway '{provider}' is disabled in this environment.")


class GatewayTimeoutError(PaymentError):
    code = "gateway_timeout"

    def __init__(self, message: str = "Payment gateway request timed out."):
        super().__init__(message)


class GatewayRejectedError(PaymentError):
    code = "gateway_rejected"

    def __init__(self, failure_code: str = "gateway_rejected", message: str = ""):
        self.failure_code = failure_code
        super().__init__(message or failure_code)


class InvalidWebhookSignatureError(PaymentError):
    code = "invalid_webhook_signature"


class WebhookPayloadMismatchError(PaymentError):
    code = "webhook_payload_mismatch"


class PaymentRateLimitedError(PaymentError):
    code = "rate_limited"

    def __init__(self, retry_after: int):
        self.retry_after = max(1, int(retry_after))
        super().__init__(f"Rate limited; retry after {self.retry_after}s.")


class PaymentUnavailableError(PaymentError):
    code = "service_unavailable"

    def __init__(
        self, message: str = "Payment service temporarily unavailable.", *, retry_after=None
    ):
        self.retry_after = retry_after
        super().__init__(message)
