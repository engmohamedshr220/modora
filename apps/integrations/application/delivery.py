from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.integrations.application.webhook_types import WebhookUnavailable
from apps.integrations.domain.delivery import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_ATTEMPTS,
    build_event_envelope,
    next_outcome,
    sign_payload,
)
from apps.integrations.models import (
    WebhookDelivery,
    WebhookDeliveryAttempt,
    WebhookSigningSecret,
)


class WebhookDeliveryService:
    def __init__(self, cipher, sender, clock=None):
        self.cipher = cipher
        self.sender = sender
        self.clock = clock or timezone.now

    def deliver(self, delivery_id):
        now = self.clock()
        # Phase 1: short atomic claim with skip_locked
        with transaction.atomic():
            delivery = (
                WebhookDelivery.objects.select_for_update(skip_locked=True)
                .select_related("event", "endpoint")
                .filter(pk=delivery_id, status="pending")
                .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=now))
                .first()
            )
            if delivery is None:
                return None
            if delivery.endpoint.status != "active":
                return None
            attempt_number = delivery.attempt_count + 1
            delivery.status = "delivering"
            delivery.attempt_count = attempt_number
            delivery.last_attempt_at = now
            delivery.updated_at = now
            delivery.save(
                update_fields=["status", "attempt_count", "last_attempt_at", "updated_at"]
            )

            event = delivery.event
            endpoint_url = delivery.endpoint.url
            encrypted_secrets = list(
                WebhookSigningSecret.objects.filter(
                    endpoint_id=delivery.endpoint_id, revoked_at__isnull=True
                )
                .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
                .order_by("-created_at")
                .values_list("encrypted_secret", flat=True)
            )

        # Phase 2: lock-free signing & HTTP delivery
        started_at = self.clock()
        raw_body = build_event_envelope(
            event_id=event.id,
            event_type=event.type,
            version=event.version,
            occurred_at=event.occurred_at,
            workspace_id=event.workspace_id,
            request_id=event.request_id,
            actor_type=event.actor_type,
            actor_id=event.actor_id,
            data=event.data,
        )
        try:
            if not encrypted_secrets:
                raise WebhookUnavailable("No active signing secrets.")
            secrets = [self.cipher.decrypt(ct) for ct in encrypted_secrets]
            signature = sign_payload(raw_body, secrets, int(started_at.timestamp()))
        except WebhookUnavailable:
            response_status = None
            error_code = "secret_unavailable"
            duration_ms = 0
        else:
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "Modora-Webhooks/1.0",
                "Modora-Event-Id": str(event.id),
                "Modora-Event-Type": event.type,
                "Modora-Signature": signature,
            }
            result = self.sender.send(endpoint_url, raw_body, headers)
            response_status = result.response_status
            error_code = result.error_code
            duration_ms = result.duration_ms

        finished_at = self.clock()
        succeeded = (
            error_code is None and response_status is not None and 200 <= response_status < 300
        )
        max_attempts = getattr(settings, "WEBHOOK_DELIVERY_MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS)
        backoff = getattr(settings, "WEBHOOK_DELIVERY_BACKOFF_SECONDS", DEFAULT_BACKOFF_SECONDS)
        new_status, next_retry_at = next_outcome(
            attempt_number=attempt_number,
            succeeded=succeeded,
            max_attempts=max_attempts,
            backoff_seconds=backoff,
            now=finished_at,
        )

        # Phase 3: short atomic outcome commit
        with transaction.atomic():
            WebhookDeliveryAttempt.objects.create(
                delivery_id=delivery_id,
                attempt_number=attempt_number,
                started_at=started_at,
                finished_at=finished_at,
                response_status=response_status,
                error_code=error_code,
                duration_ms=duration_ms,
                request_id=event.request_id,
            )
            WebhookDelivery.objects.filter(pk=delivery_id).update(
                status=new_status,
                next_retry_at=next_retry_at,
                last_attempt_at=finished_at,
                updated_at=finished_at,
            )
        return new_status

    def sweep_due_deliveries(self, enqueue, *, now=None):
        current = now or self.clock()
        stale_seconds = getattr(settings, "WEBHOOK_DELIVERY_STALE_SECONDS", 120)
        batch_limit = getattr(settings, "WEBHOOK_DELIVERY_SWEEP_BATCH", 100)
        stale_cutoff = current - timedelta(seconds=stale_seconds)

        WebhookDelivery.objects.filter(
            status="delivering", last_attempt_at__lte=stale_cutoff
        ).update(status="pending", next_retry_at=current, updated_at=current)

        due_ids = list(
            WebhookDelivery.objects.filter(
                status="pending",
                endpoint__status="active",
            )
            .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=current))
            .order_by("next_retry_at", "id")
            .values_list("id", flat=True)[:batch_limit]
        )
        for delivery_id in due_ids:
            enqueue(str(delivery_id))
        return len(due_ids)
