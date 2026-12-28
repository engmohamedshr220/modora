"""Owner-only workspace payment gateway configuration service."""

from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.payments.application.ports import GatewayConfigDTO, PaymentAuthority
from apps.payments.application.selectors import (
    gateway_config_to_dto,
    get_gateway_config,
    list_gateway_configs,
)
from apps.payments.domain.errors import (
    PaymentConfigNotFoundError,
    PaymentConflictError,
    PaymentPreconditionRequiredError,
    PaymentValidationError,
    StalePaymentVersionError,
)
from apps.payments.domain.transitions import (
    secret_prefix,
    validate_credentials,
    validate_label,
    validate_merchant_ref,
    validate_provider,
    validate_webhook_secret,
)
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.infrastructure.rate_limit import PaymentRateLimiter
from apps.payments.infrastructure.secret_store import FernetGatewaySecretStore
from apps.payments.models import MerchantGatewayConfig
from apps.workspaces.application.audit import record_payment_audit
from apps.workspaces.domain.audit import PAYMENT_GATEWAY_CONFIGURED

_ALLOWED_CREATE_KEYS = frozenset(
    {"provider", "merchant_ref", "label", "credentials", "webhook_secret", "is_default"}
)
_ALLOWED_UPDATE_KEYS = frozenset(
    {"label", "is_active", "is_default", "credentials", "webhook_secret"}
)


class GatewayConfigService:
    def __init__(
        self,
        authority: PaymentAuthority,
        registry: GatewayRegistry,
        secret_store: FernetGatewaySecretStore,
        rate_limiter: PaymentRateLimiter,
        *,
        clock=None,
    ):
        self.authority = authority
        self.registry = registry
        self.secret_store = secret_store
        self.rate_limiter = rate_limiter
        self.clock = clock or timezone.now

    def list_configs(self, actor, workspace_id: UUID) -> dict:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        providers = [
            {
                "provider": meta.provider,
                "verification_status": meta.verification_status,
                "supported_capabilities": sorted(meta.supported_capabilities),
                "enabled": meta.enabled,
            }
            for meta in self.registry.list_providers()
        ]
        items = [dto.to_dict() for dto in list_gateway_configs(workspace_id)]
        return {"providers": providers, "items": items}

    def get_config(self, actor, workspace_id: UUID, config_id: UUID) -> GatewayConfigDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        return get_gateway_config(workspace_id, config_id)

    def create_config(
        self,
        actor,
        workspace_id: UUID,
        data: dict,
        *,
        request_id: UUID | str | None,
    ) -> GatewayConfigDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="config_write")
        self.rate_limiter.admit(
            "config",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        if set(data) - _ALLOWED_CREATE_KEYS:
            raise PaymentValidationError([("body", "invalid")])
        provider = validate_provider(data.get("provider"))
        merchant_ref = validate_merchant_ref(data.get("merchant_ref"))
        label = validate_label(data.get("label"))
        credentials = validate_credentials(data.get("credentials"))
        webhook_secret = validate_webhook_secret(data.get("webhook_secret"))
        is_default = data.get("is_default", False)
        if not isinstance(is_default, bool):
            raise PaymentValidationError([("is_default", "invalid")])

        encrypted_creds = self.secret_store.encrypt_credentials(credentials)
        encrypted_secret = self.secret_store.encrypt_secret(webhook_secret)
        prefix = secret_prefix(webhook_secret)
        now = self.clock()
        parsed_request_id = _coerce_uuid(request_id)

        with transaction.atomic():
            ctx = self.authority.authorize(actor, workspace_id, action="config_write", lock=True)
            if is_default:
                MerchantGatewayConfig.objects.filter(
                    workspace_id=workspace_id, is_default=True
                ).update(is_default=False, updated_at=now)
            try:
                config = MerchantGatewayConfig.objects.create(
                    workspace_id=workspace_id,
                    provider=provider,
                    merchant_ref=merchant_ref,
                    label=label,
                    is_active=True,
                    is_default=is_default,
                    encrypted_credentials=encrypted_creds,
                    encrypted_webhook_secret=encrypted_secret,
                    webhook_secret_prefix=prefix,
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
            except IntegrityError as error:
                raise PaymentConflictError(
                    "Gateway configuration already exists for this provider and merchant."
                ) from error

            record_payment_audit(
                workspace_id,
                ctx.actor_id,
                action=PAYMENT_GATEWAY_CONFIGURED,
                occurred_at=now,
                request_id=parsed_request_id,
                metadata={
                    "gateway_config_id": str(config.id),
                    "provider": config.provider,
                    "is_active": config.is_active,
                    "is_default": config.is_default,
                    "version": config.version,
                    "operation": "create",
                    "actor_type": ctx.actor_type,
                },
            )
            return gateway_config_to_dto(config)

    def update_config(
        self,
        actor,
        workspace_id: UUID,
        config_id: UUID,
        data: dict,
        *,
        expected_version: int | None,
        request_id: UUID | str | None,
    ) -> GatewayConfigDTO:
        if expected_version is None:
            raise PaymentPreconditionRequiredError
        ctx = self.authority.authorize(actor, workspace_id, action="config_write")
        self.rate_limiter.admit(
            "config",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        if not data or set(data) - _ALLOWED_UPDATE_KEYS:
            raise PaymentValidationError([("body", "invalid")])

        updates: dict = {}
        changed: list[str] = []
        if "label" in data:
            updates["label"] = validate_label(data["label"])
            changed.append("label")
        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                raise PaymentValidationError([("is_active", "invalid")])
            updates["is_active"] = data["is_active"]
            changed.append("is_active")
        if "is_default" in data:
            if not isinstance(data["is_default"], bool):
                raise PaymentValidationError([("is_default", "invalid")])
            updates["is_default"] = data["is_default"]
            changed.append("is_default")
        if "credentials" in data:
            creds = validate_credentials(data["credentials"])
            updates["encrypted_credentials"] = self.secret_store.encrypt_credentials(creds)
            changed.append("credentials_rotated")
        if "webhook_secret" in data:
            wh_secret = validate_webhook_secret(data["webhook_secret"])
            updates["encrypted_webhook_secret"] = self.secret_store.encrypt_secret(wh_secret)
            updates["webhook_secret_prefix"] = secret_prefix(wh_secret)
            changed.append("webhook_secret_rotated")

        now = self.clock()
        parsed_request_id = _coerce_uuid(request_id)

        with transaction.atomic():
            ctx = self.authority.authorize(actor, workspace_id, action="config_write", lock=True)
            config = (
                MerchantGatewayConfig.objects.select_for_update()
                .filter(pk=config_id, workspace_id=workspace_id)
                .first()
            )
            if config is None:
                raise PaymentConfigNotFoundError
            if config.version != expected_version:
                raise StalePaymentVersionError

            next_is_active = updates.get("is_active", config.is_active)
            next_is_default = updates.get("is_default", config.is_default)
            if not next_is_active and next_is_default:
                next_is_default = False
                updates["is_default"] = False
            if next_is_default and next_is_active:
                MerchantGatewayConfig.objects.filter(
                    workspace_id=workspace_id, is_default=True
                ).exclude(pk=config.id).update(is_default=False, updated_at=now)

            for attr, val in updates.items():
                setattr(config, attr, val)
            config.version += 1
            config.updated_at = now
            config.save(update_fields=[*updates.keys(), "version", "updated_at"])

            record_payment_audit(
                workspace_id,
                ctx.actor_id,
                action=PAYMENT_GATEWAY_CONFIGURED,
                occurred_at=now,
                request_id=parsed_request_id,
                metadata={
                    "gateway_config_id": str(config.id),
                    "provider": config.provider,
                    "is_active": config.is_active,
                    "is_default": config.is_default,
                    "version": config.version,
                    "changed_fields": sorted(set(changed)),
                    "operation": "update",
                    "actor_type": ctx.actor_type,
                },
            )
            return gateway_config_to_dto(config)


def _coerce_uuid(raw) -> UUID | None:
    if raw is None or isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw))
    except (ValueError, TypeError):
        return None
