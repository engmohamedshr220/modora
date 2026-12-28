"""Maps payments application/domain errors to RFC 7807 bilingual problem responses."""

from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.payments.api.transport import payment_problem
from apps.payments.application.errors import (
    BillingRecordNotFoundError,
    GatewayContractUnverifiedError,
    GatewayDisabledError,
    GatewayRejectedError,
    GatewayTimeoutError,
    InvalidPaymentTransitionError,
    InvalidWebhookSignatureError,
    PaymentAttemptNotFoundError,
    PaymentConfigNotFoundError,
    PaymentConflictError,
    PaymentEntitlementRequiredError,
    PaymentPermissionDeniedError,
    PaymentPreconditionRequiredError,
    PaymentRateLimitedError,
    PaymentUnavailableError,
    PaymentValidationError,
    ReconciliationRequiredError,
    RefundLimitExceededError,
    RefundNotFoundError,
    StalePaymentVersionError,
    WebhookPayloadMismatchError,
)


def map_payment_error(request, error):
    if isinstance(error, (AuthenticationRequired, CredentialAuthenticationRequired)):
        response = payment_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    if isinstance(
        error,
        (
            PaymentConfigNotFoundError,
            PaymentAttemptNotFoundError,
            RefundNotFoundError,
            BillingRecordNotFoundError,
        ),
    ):
        return payment_problem(request, "not_found")
    if isinstance(error, (PaymentPermissionDeniedError, CredentialPermissionDenied)):
        return payment_problem(request, "forbidden")
    if isinstance(error, PaymentEntitlementRequiredError):
        return payment_problem(request, "entitlement_required")
    if isinstance(error, GatewayDisabledError):
        return payment_problem(request, "sandbox_gateway_disabled")
    if isinstance(error, GatewayContractUnverifiedError):
        return payment_problem(
            request,
            "gateway_contract_unverified",
            extensions={"provider": error.provider},
        )
    if isinstance(error, InvalidWebhookSignatureError):
        return payment_problem(request, "invalid_webhook_signature")
    if isinstance(error, WebhookPayloadMismatchError):
        return payment_problem(request, "webhook_payload_mismatch")
    if isinstance(error, PaymentValidationError):
        return payment_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, PaymentPreconditionRequiredError):
        return payment_problem(request, "precondition_required")
    if isinstance(error, StalePaymentVersionError):
        return payment_problem(request, "stale_version")
    if isinstance(error, InvalidPaymentTransitionError):
        return payment_problem(request, "invalid_state_transition")
    if isinstance(error, ReconciliationRequiredError):
        return payment_problem(request, "reconciliation_required")
    if isinstance(error, RefundLimitExceededError):
        return payment_problem(request, "refund_limit_exceeded")
    if isinstance(error, PaymentConflictError):
        return payment_problem(request, "conflict")
    if isinstance(error, IdempotencyKeyInvalid):
        return payment_problem(request, "idempotency_key_required")
    if isinstance(error, IdempotencyKeyReused):
        return payment_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return payment_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, GatewayRejectedError):
        return payment_problem(
            request,
            "gateway_rejected",
            extensions={"failure_code": error.failure_code},
        )
    if isinstance(error, GatewayTimeoutError):
        return payment_problem(request, "gateway_timeout")
    if isinstance(error, (PaymentRateLimitedError, CredentialRateLimited)):
        return payment_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, (PaymentUnavailableError, CredentialUnavailable)):
        return payment_problem(
            request, "service_unavailable", retry=getattr(error, "retry_after", None)
        )
    return payment_problem(request, "internal_error")
