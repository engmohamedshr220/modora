from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.integrations.domain.idempotency import (
    CALLER_TYPES,
    DEFAULT_RETENTION_HOURS,
    hash_key,
    request_fingerprint,
)
from apps.integrations.models import IdempotencyRecord


class IdempotencyKeyInvalid(Exception):
    pass


class IdempotencyInProgress(Exception):
    pass


class IdempotencyKeyReused(Exception):
    pass


@dataclass(frozen=True)
class IdempotencyScope:
    workspace_id: UUID
    caller_type: str
    caller_id: UUID
    operation: str
    method: str
    route: str


@dataclass(frozen=True)
class IdempotencyOutcome:
    status: int
    body: object
    replayed: bool


def _retention_delta():
    hours = getattr(settings, "IDEMPOTENCY_RETENTION_HOURS", DEFAULT_RETENTION_HOURS)
    return timedelta(hours=max(int(hours), DEFAULT_RETENTION_HOURS))


def _prepare(scope, raw_key, payload):
    if scope.caller_type not in CALLER_TYPES:
        raise ValueError(f"Unsupported caller_type: {scope.caller_type}")
    try:
        key_digest = hash_key(raw_key)
    except ValueError as error:
        raise IdempotencyKeyInvalid from error
    fingerprint = request_fingerprint(scope.method, scope.route, payload)
    return key_digest, fingerprint


def _resolve_existing(existing, fingerprint):
    if existing.fingerprint != fingerprint:
        raise IdempotencyKeyReused
    if existing.status == "in_progress":
        raise IdempotencyInProgress
    return IdempotencyOutcome(
        status=existing.response_status,
        body=existing.response_body,
        replayed=True,
    )


class IdempotencyService:
    def __init__(self, *, clock=None):
        self.clock = clock or timezone.now

    def run_atomic(self, scope, raw_key, payload, action):
        key_digest, fingerprint = _prepare(scope, raw_key, payload)
        now = self.clock()
        expires_at = now + _retention_delta()
        with transaction.atomic():
            try:
                with transaction.atomic():
                    record = IdempotencyRecord.objects.create(
                        workspace_id=scope.workspace_id,
                        caller_type=scope.caller_type,
                        caller_id=scope.caller_id,
                        operation=scope.operation,
                        key_digest=key_digest,
                        fingerprint=fingerprint,
                        status="in_progress",
                        created_at=now,
                        expires_at=expires_at,
                    )
            except IntegrityError:
                existing = IdempotencyRecord.objects.select_for_update().get(
                    workspace_id=scope.workspace_id,
                    caller_type=scope.caller_type,
                    caller_id=scope.caller_id,
                    operation=scope.operation,
                    key_digest=key_digest,
                )
                return _resolve_existing(existing, fingerprint)
            response_status, response_body = action()
            record.status = "completed"
            record.response_status = response_status
            record.response_body = response_body
            record.completed_at = self.clock()
            record.save(
                update_fields=["status", "response_status", "response_body", "completed_at"]
            )
            return IdempotencyOutcome(status=response_status, body=response_body, replayed=False)

    def reserve(self, scope, raw_key, payload):
        key_digest, fingerprint = _prepare(scope, raw_key, payload)
        now = self.clock()
        expires_at = now + _retention_delta()
        with transaction.atomic():
            try:
                with transaction.atomic():
                    record = IdempotencyRecord.objects.create(
                        workspace_id=scope.workspace_id,
                        caller_type=scope.caller_type,
                        caller_id=scope.caller_id,
                        operation=scope.operation,
                        key_digest=key_digest,
                        fingerprint=fingerprint,
                        status="in_progress",
                        created_at=now,
                        expires_at=expires_at,
                    )
                    return record.pk, None
            except IntegrityError:
                existing = IdempotencyRecord.objects.select_for_update().get(
                    workspace_id=scope.workspace_id,
                    caller_type=scope.caller_type,
                    caller_id=scope.caller_id,
                    operation=scope.operation,
                    key_digest=key_digest,
                )
                return existing.pk, _resolve_existing(existing, fingerprint)

    def complete(self, record_id, response_status, response_body):
        now = self.clock()
        updated = IdempotencyRecord.objects.filter(pk=record_id, status="in_progress").update(
            status="completed",
            response_status=response_status,
            response_body=response_body,
            completed_at=now,
        )
        if not updated:
            raise ValueError("Idempotency record is not in progress.")
        return IdempotencyOutcome(status=response_status, body=response_body, replayed=False)

    def release(self, record_id):
        IdempotencyRecord.objects.filter(pk=record_id, status="in_progress").delete()


def purge_expired_idempotency_records(now=None, *, batch_size=500, max_batches=10):
    cutoff = now or timezone.now()
    deleted_total = 0
    for _ in range(max_batches):
        batch_ids = list(
            IdempotencyRecord.objects.filter(expires_at__lte=cutoff)
            .order_by("expires_at", "id")
            .values_list("id", flat=True)[:batch_size]
        )
        if not batch_ids:
            break
        deleted, _ = IdempotencyRecord.objects.filter(id__in=batch_ids).delete()
        deleted_total += deleted
        if len(batch_ids) < batch_size:
            break
    return deleted_total
