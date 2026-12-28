"""Application-layer actor contexts, DTOs, authorization, and PaymentReference handle."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from uuid import UUID

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.payments.domain.errors import (
    PaymentEntitlementRequiredError,
    PaymentPermissionDeniedError,
    PaymentUnavailableError,
)
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    ActorScope,
    lock_workspace,
    resolve_membership_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.entitlements import PAYMENTS
from apps.workspaces.domain.permissions import (
    MANAGE_CREDENTIALS,
    READ_PAYMENTS,
    REFUND_PAYMENTS,
    WRITE_PAYMENTS,
)


def utc_iso(value) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class PaymentSessionActor:
    token: str
    source: str


@dataclass(frozen=True)
class PaymentCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    source: str


@dataclass(frozen=True)
class PaymentActorContext:
    actor_type: str  # "member" | "api_credential" | "system" | "webhook"
    actor_id: UUID
    scope: ActorScope
    source: str = "internal"


@dataclass(frozen=True)
class GatewayConfigDTO:
    id: UUID
    provider: str
    merchant_ref: str
    label: str
    is_active: bool
    is_default: bool
    has_credentials: bool
    webhook_secret_prefix: str
    version: int
    created_at: str
    updated_at: str

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "provider": self.provider,
            "merchant_ref": self.merchant_ref,
            "label": self.label,
            "is_active": self.is_active,
            "is_default": self.is_default,
            "has_credentials": self.has_credentials,
            "webhook_secret_prefix": self.webhook_secret_prefix,
            "version": self.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class PaymentAttemptDTO:
    id: UUID
    billing_record_id: UUID
    gateway_config_id: UUID
    provider: str
    merchant_ref: str
    internal_reference: str
    provider_tx_ref: str | None
    amount_minor: int
    currency: str
    status: str
    reconciliation_status: str
    checkout_url: str | None
    failure_code: str | None
    version: int
    initiated_at: str
    settled_at: str | None
    failed_at: str | None
    created_at: str
    updated_at: str

    @property
    def etag(self) -> str:
        return f'"{self.version}"'

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "billing_record_id": str(self.billing_record_id),
            "gateway_config_id": str(self.gateway_config_id),
            "provider": self.provider,
            "merchant_ref": self.merchant_ref,
            "internal_reference": self.internal_reference,
            "provider_tx_ref": self.provider_tx_ref,
            "amount_minor": self.amount_minor,
            "currency": self.currency,
            "status": self.status,
            "reconciliation_status": self.reconciliation_status,
            "checkout_url": self.checkout_url,
            "failure_code": self.failure_code,
            "version": self.version,
            "initiated_at": self.initiated_at,
            "settled_at": self.settled_at,
            "failed_at": self.failed_at,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class RefundDTO:
    id: UUID
    payment_attempt_id: UUID
    billing_record_id: UUID
    provider: str
    merchant_ref: str
    internal_reference: str
    provider_refund_ref: str | None
    amount_minor: int
    currency: str
    reason_code: str
    status: str
    failure_code: str | None
    created_at: str
    settled_at: str | None
    failed_at: str | None
    updated_at: str

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "payment_attempt_id": str(self.payment_attempt_id),
            "billing_record_id": str(self.billing_record_id),
            "provider": self.provider,
            "merchant_ref": self.merchant_ref,
            "internal_reference": self.internal_reference,
            "provider_refund_ref": self.provider_refund_ref,
            "amount_minor": self.amount_minor,
            "currency": self.currency,
            "reason_code": self.reason_code,
            "status": self.status,
            "failure_code": self.failure_code,
            "created_at": self.created_at,
            "settled_at": self.settled_at,
            "failed_at": self.failed_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class CursorPage:
    results: list[dict]
    next_cursor: str | None
    previous_cursor: str | None


@dataclass(frozen=True)
class WebhookResultDTO:
    received: bool
    deduplicated: bool
    outcome: str

    def to_dict(self) -> dict:
        return {
            "received": self.received,
            "deduplicated": self.deduplicated,
            "outcome": self.outcome,
        }


class PaymentReference:
    """Lightweight provider-neutral handle bound to one BillingRecord and PaymentService.

    Callers invoke ``reference.pay(...)`` without importing any provider SDK or adapter.
    """

    def __init__(
        self,
        service,
        *,
        actor,
        workspace_id: UUID,
        billing_record_id: UUID,
        gateway_config_id: UUID | None = None,
        amount_minor: int | None = None,
        return_url: str | None = None,
    ):
        self._service = service
        self._actor = actor
        self.workspace_id = workspace_id
        self.billing_record_id = billing_record_id
        self.gateway_config_id = gateway_config_id
        self.amount_minor = amount_minor
        self.return_url = return_url

    def pay(self, *, idempotency_key: str | None, request_id: UUID | str | None):
        return self._service.initiate_checkout(
            self._actor,
            self.workspace_id,
            {
                "billing_record_id": str(self.billing_record_id),
                "gateway_config_id": (
                    str(self.gateway_config_id) if self.gateway_config_id is not None else None
                ),
                "amount_minor": self.amount_minor,
                "return_url": self.return_url,
            },
            idempotency_key=idempotency_key,
            request_id=request_id,
        )


class PaymentAuthority:
    """Resolve current payments RBAC, credential scope, OrgScope, and module entitlement."""

    def authorize(
        self, actor, workspace_id: UUID, *, action: str = "read", lock: bool = False
    ) -> PaymentActorContext:
        permission_map = {
            "read": READ_PAYMENTS,
            "write": WRITE_PAYMENTS,
            "config_write": MANAGE_CREDENTIALS,
            "refund": REFUND_PAYMENTS,
        }
        scope_map = {
            "read": READ_PAYMENTS,
            "write": WRITE_PAYMENTS,
            "config_write": WRITE_PAYMENTS,
            "refund": REFUND_PAYMENTS,
        }
        if action not in permission_map:
            raise ValueError(f"Unsupported payment action: {action}")

        if isinstance(actor, PaymentCredentialActor):
            if actor.workspace_id != workspace_id:
                raise PaymentPermissionDeniedError("Workspace mismatch.")
            if lock and not lock_workspace(workspace_id):
                raise PaymentPermissionDeniedError("Workspace unavailable.")
            try:
                require_active_credential(
                    actor.credential_id, workspace_id, scope_map[action], lock=lock
                )
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise PaymentPermissionDeniedError from error
            context = PaymentActorContext(
                actor_type="api_credential",
                actor_id=actor.credential_id,
                scope=WORKSPACE_WIDE_SCOPE,
                source=actor.source,
            )
        elif isinstance(actor, PaymentSessionActor):
            try:
                account_id = (
                    locked_account_id(actor.token) if lock else current_account_id(actor.token)
                )
            except DependencyUnavailable as error:
                raise PaymentUnavailableError from error
            # Check membership visibility first (non-member gets 404 via caller or denied).
            read_scope = resolve_membership_scope(
                account_id, workspace_id, READ_PAYMENTS, lock=lock
            )
            if read_scope is None:
                from apps.payments.domain.errors import PaymentAttemptNotFoundError

                raise PaymentAttemptNotFoundError
            if action != "read":
                action_scope = resolve_membership_scope(
                    account_id, workspace_id, permission_map[action], lock=lock
                )
                if action_scope is None:
                    raise PaymentPermissionDeniedError
                read_scope = action_scope
            context = PaymentActorContext(
                actor_type="member",
                actor_id=read_scope.membership_id,
                scope=read_scope,
                source=actor.source,
            )
        else:
            raise AuthenticationRequired

        try:
            require_module_access(workspace_id, PAYMENTS)
        except EntitlementRequired as error:
            raise PaymentEntitlementRequiredError from error
        return context
