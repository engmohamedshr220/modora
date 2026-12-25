from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.db import OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.integrations.application.webhook_types import (
    WebhookAdmission,
    WebhookAuthenticationRequired,
    WebhookInvalid,
    WebhookKeyReused,
    WebhookNotFound,
    WebhookRateLimited,
    WebhookUnavailable,
)
from apps.integrations.domain.delivery import STATUSES as DELIVERY_STATUSES
from apps.integrations.domain.delivery import format_utc_timestamp
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.integrations.models import WebhookDelivery, WebhookDeliveryAttempt
from apps.workspaces.domain.permissions import MANAGE_WEBHOOKS
from modora.api.pagination import SignedCursorCodec
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class DeliveryConflict(Exception):
    pass


class DeliveryIdempotencyInProgress(Exception):
    pass


@dataclass(frozen=True)
class DeliveryHistoryPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class DeliveryReplayOutcome:
    body: dict
    replayed: bool


class DeliveryHistoryRateLimits:
    def __init__(self, url):
        self.limiter = SharedRateLimiter(
            url, "modora:integrations:delivery_history:v1", "integrations.delivery_history.limit"
        )
        self.client = self.limiter.client

    def admit(self, group, **identifiers):
        budgets = [
            (scope, str(identifiers[scope]), limit, seconds)
            for scope, limit, seconds in settings.WEBHOOK_DELIVERY_HISTORY_LIMITS[group]
        ]
        try:
            decision = self.limiter.admit(group, budgets)
        except RateLimitUnavailable as error:
            raise WebhookUnavailable from error
        return WebhookAdmission(decision.allowed, decision.retry_after)


class DeliveryHistoryCursors(SignedCursorCodec):
    def __init__(self):
        super().__init__(salt="modora.webhook_deliveries.cursor.v1")


def _default_enqueue(delivery_id: str):
    from apps.integrations.tasks import deliver_webhook_task

    with suppress(Exception):
        deliver_webhook_task.delay(delivery_id)


def _ts(value):
    return format_utc_timestamp(value) if value is not None else None


def _summary_dict(delivery):
    return {
        "id": str(delivery.id),
        "workspace_id": str(delivery.workspace_id),
        "event_id": str(delivery.event_id),
        "event_type": delivery.event.type,
        "endpoint_id": str(delivery.endpoint_id),
        "endpoint_label": delivery.endpoint.label,
        "status": delivery.status,
        "attempt_count": delivery.attempt_count,
        "next_retry_at": _ts(delivery.next_retry_at),
        "last_attempt_at": _ts(delivery.last_attempt_at),
        "created_at": _ts(delivery.created_at),
        "updated_at": _ts(delivery.updated_at),
    }


def _attempt_dict(attempt):
    return {
        "attempt_number": attempt.attempt_number,
        "started_at": _ts(attempt.started_at),
        "finished_at": _ts(attempt.finished_at),
        "response_status": attempt.response_status,
        "error_code": attempt.error_code,
        "duration_ms": attempt.duration_ms,
        "request_id": str(attempt.request_id) if attempt.request_id is not None else None,
    }


def _parse_utc_timestamp(raw, field):
    if not isinstance(raw, str) or not raw.endswith("Z"):
        raise WebhookInvalid(field)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as error:
        raise WebhookInvalid(field) from error
    if parsed.tzinfo is None:
        raise WebhookInvalid(field)
    return parsed.astimezone(UTC)


class DeliveryHistoryService:
    def __init__(
        self,
        current_account,
        locked_account,
        owner_membership,
        limits,
        cursors,
        idempotency,
        clock,
        set_lock_timeout,
        enqueue=None,
    ):
        self.current_account = current_account
        self.locked_account = locked_account
        self.owner_membership = owner_membership
        self.limits = limits
        self.cursors = cursors
        self.idempotency = idempotency
        self.clock = clock or timezone.now
        self.set_lock_timeout = set_lock_timeout
        self.enqueue = enqueue or _default_enqueue

    def _admit(self, group, account_id, workspace_id, source):
        decision = self.limits.admit(
            group,
            account_workspace=f"{account_id}:{workspace_id}",
            source=source,
        )
        if not decision.allowed:
            raise WebhookRateLimited(decision.retry_after)

    def _require_read_authority(self, token, workspace_id):
        account_id = self.current_account(token)
        if not account_id:
            raise WebhookAuthenticationRequired
        if not self.owner_membership(account_id, workspace_id, MANAGE_WEBHOOKS, lock=False):
            raise WebhookNotFound
        return account_id

    def _require_locked_authority(self, token, workspace_id):
        self.set_lock_timeout()
        account_id = self.locked_account(token)
        if not account_id:
            raise WebhookAuthenticationRequired
        if not self.owner_membership(account_id, workspace_id, MANAGE_WEBHOOKS, lock=True):
            raise WebhookNotFound
        return account_id

    def list_deliveries(
        self,
        token,
        workspace_id,
        source,
        *,
        limit=25,
        cursor=None,
        endpoint_id=None,
        event_type=None,
        status=None,
        created_from=None,
        created_to=None,
    ):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("list", account_id, workspace_id, source)

        qs = WebhookDelivery.objects.filter(workspace_id=workspace_id).select_related(
            "event", "endpoint"
        )

        if endpoint_id is not None:
            try:
                parsed_ep = UUID(endpoint_id)
                if str(parsed_ep) != endpoint_id:
                    raise ValueError
            except ValueError as error:
                raise WebhookInvalid("endpoint_id") from error
            qs = qs.filter(endpoint_id=parsed_ep)

        if event_type is not None:
            if event_type not in ALLOWED_EVENT_TYPES:
                raise WebhookInvalid("event_type")
            qs = qs.filter(event__type=event_type)

        if status is not None:
            if status not in DELIVERY_STATUSES:
                raise WebhookInvalid("status")
            qs = qs.filter(status=status)

        if (created_from is None) != (created_to is None):
            raise WebhookInvalid("created_from" if created_from is None else "created_to")
        if created_from is not None and created_to is not None:
            start_dt = _parse_utc_timestamp(created_from, "created_from")
            end_dt = _parse_utc_timestamp(created_to, "created_to")
            if start_dt >= end_dt or (end_dt - start_dt) > timedelta(days=31):
                raise WebhookInvalid("created_to")
            qs = qs.filter(created_at__gte=start_dt, created_at__lte=end_dt)

        direction = None
        marker_time = marker_id = None
        if cursor is not None:
            try:
                direction, marker_time, marker_id = self.cursors.decode(cursor, workspace_id)
            except ValueError as error:
                raise WebhookInvalid("cursor") from error

        if direction == "next":
            qs = qs.filter(
                Q(created_at__gt=marker_time) | Q(created_at=marker_time, id__gt=marker_id)
            ).order_by("created_at", "id")
        elif direction == "previous":
            qs = qs.filter(
                Q(created_at__lt=marker_time) | Q(created_at=marker_time, id__lt=marker_id)
            ).order_by("-created_at", "-id")
        else:
            qs = qs.order_by("created_at", "id")

        rows = list(qs[: limit + 1])
        has_more = len(rows) > limit
        rows = rows[:limit]
        if direction == "previous":
            rows.reverse()

        next_cursor = previous_cursor = None
        if rows:
            first, last = rows[0], rows[-1]
            if direction == "previous" or has_more:
                next_cursor = self.cursors.encode(workspace_id, "next", last.created_at, last.pk)
            if direction == "next" or (direction == "previous" and has_more):
                previous_cursor = self.cursors.encode(
                    workspace_id, "previous", first.created_at, first.pk
                )
        return DeliveryHistoryPage(
            results=tuple(_summary_dict(row) for row in rows),
            next=next_cursor,
            previous=previous_cursor,
        )

    def get_delivery(self, token, workspace_id, delivery_id, source):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("list", account_id, workspace_id, source)
        delivery = (
            WebhookDelivery.objects.filter(pk=delivery_id, workspace_id=workspace_id)
            .select_related("event", "endpoint")
            .first()
        )
        if delivery is None:
            raise WebhookNotFound
        attempts = list(
            WebhookDeliveryAttempt.objects.filter(delivery_id=delivery.pk).order_by(
                "attempt_number"
            )
        )
        detail = _summary_dict(delivery)
        detail["attempts"] = [_attempt_dict(a) for a in attempts]
        return detail

    def replay_delivery(self, token, workspace_id, delivery_id, source, *, key, enqueue=None):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("replay", account_id, workspace_id, source)
        publisher = enqueue or self.enqueue
        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type="member",
            caller_id=account_id,
            operation="webhook_deliveries.replay",
            method="POST",
            route=f"/v1/webhook_deliveries/{delivery_id}/replay",
        )

        def _action():
            self._require_locked_authority(token, workspace_id)
            delivery = (
                WebhookDelivery.objects.select_for_update()
                .select_related("event", "endpoint")
                .filter(pk=delivery_id, workspace_id=workspace_id)
                .first()
            )
            if delivery is None:
                raise WebhookNotFound
            if delivery.status not in ("exhausted", "succeeded") or (
                delivery.endpoint.status != "active"
            ):
                raise DeliveryConflict
            now = self.clock()
            delivery.status = "pending"
            delivery.next_retry_at = now
            delivery.updated_at = now
            delivery.save(update_fields=["status", "next_retry_at", "updated_at"])
            target_id = str(delivery.pk)
            transaction.on_commit(lambda: publisher(target_id))
            return 202, _summary_dict(delivery)

        try:
            outcome = self.idempotency.run_atomic(
                scope, key, {"delivery_id": str(delivery_id)}, _action
            )
        except IdempotencyKeyInvalid as error:
            raise WebhookInvalid("idempotency_key") from error
        except IdempotencyKeyReused as error:
            raise WebhookKeyReused from error
        except IdempotencyInProgress as error:
            raise DeliveryIdempotencyInProgress from error
        except OperationalError as error:
            raise WebhookUnavailable from error
        return DeliveryReplayOutcome(body=outcome.body, replayed=outcome.replayed)


def build_delivery_history_service(
    current_account, locked_account, owner_membership, clock, set_lock_timeout
):
    return DeliveryHistoryService(
        current_account,
        locked_account,
        owner_membership,
        DeliveryHistoryRateLimits(settings.REGISTRATION_REDIS_URL),
        DeliveryHistoryCursors(),
        IdempotencyService(clock=clock),
        clock,
        set_lock_timeout,
    )
