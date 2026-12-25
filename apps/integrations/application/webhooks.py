from datetime import timedelta

from django.conf import settings
from django.db import DatabaseError, OperationalError, transaction
from django.db.models import Q

from apps.integrations.application.webhook_types import (
    WebhookAuthenticationRequired,
    WebhookInvalid,
    WebhookKeyReused,
    WebhookMetadata,
    WebhookMutationResult,
    WebhookNotFound,
    WebhookPage,
    WebhookRateLimited,
    WebhookUnavailable,
)
from apps.integrations.domain.idempotency import hash_key, request_fingerprint
from apps.integrations.domain.webhooks import (
    secret_prefix,
    validate_event_types,
    validate_label,
)
from apps.integrations.models import WebhookEndpoint, WebhookSigningSecret
from apps.workspaces.domain.permissions import MANAGE_WEBHOOKS


def _metadata_for(endpoint, secrets, now):
    primary_prefix = ""
    overlap_until = None
    for secret in secrets:
        if secret.revoked_at is not None:
            continue
        if secret.expires_at is None:
            primary_prefix = secret.prefix
        elif secret.expires_at > now and (
            overlap_until is None or secret.expires_at > overlap_until
        ):
            overlap_until = secret.expires_at
    return WebhookMetadata(
        id=endpoint.id,
        workspace_id=endpoint.workspace_id,
        label=endpoint.label,
        url=endpoint.url,
        event_types=tuple(endpoint.event_types),
        status=endpoint.status,
        signing_secret_prefix=primary_prefix,
        signing_secret_overlap_until=overlap_until,
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
    )


def _key_digest(raw_key):
    try:
        return hash_key(raw_key)
    except ValueError as error:
        raise WebhookInvalid("idempotency_key") from error


class WebhookManagement:
    def __init__(
        self,
        current_account,
        locked_account,
        owner_membership,
        limits,
        tokens,
        cipher,
        url_validator,
        cursors,
        clock,
        set_lock_timeout,
    ):
        self.current_account = current_account
        self.locked_account = locked_account
        self.owner_membership = owner_membership
        self.limits = limits
        self.tokens = tokens
        self.cipher = cipher
        self.url_validator = url_validator
        self.cursors = cursors
        self.clock = clock
        self.set_lock_timeout = set_lock_timeout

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

    def list_endpoints(self, token, workspace_id, source, *, limit=25, cursor=None):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("list", account_id, workspace_id, source)
        direction = None
        marker_time = marker_id = None
        if cursor is not None:
            try:
                direction, marker_time, marker_id = self.cursors.decode(cursor, workspace_id)
            except ValueError as error:
                raise WebhookInvalid("cursor") from error
        qs = WebhookEndpoint.objects.filter(workspace_id=workspace_id).prefetch_related(
            "signing_secrets"
        )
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
        now = self.clock()
        return WebhookPage(
            results=tuple(_metadata_for(row, row.signing_secrets.all(), now) for row in rows),
            next=next_cursor,
            previous=previous_cursor,
        )

    def get_endpoint(self, token, workspace_id, endpoint_id, source):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("list", account_id, workspace_id, source)
        endpoint = (
            WebhookEndpoint.objects.filter(pk=endpoint_id, workspace_id=workspace_id)
            .prefetch_related("signing_secrets")
            .first()
        )
        if endpoint is None:
            raise WebhookNotFound
        return _metadata_for(endpoint, endpoint.signing_secrets.all(), self.clock())

    def create_endpoint(self, token, workspace_id, source, *, label, url, event_types, key):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("mutate", account_id, workspace_id, source)
        digest = _key_digest(key)
        try:
            clean_label = validate_label(label)
            clean_events = validate_event_types(event_types)
        except ValueError as error:
            raise WebhookInvalid(str(error)) from error
        # SSRF DNS check runs strictly outside DB transaction.
        clean_url = self.url_validator.validate(url)
        fingerprint = request_fingerprint(
            "POST",
            "/v1/webhook_endpoints",
            {"label": clean_label, "url": clean_url, "event_types": clean_events},
        )
        plaintext = self.tokens.create()
        encrypted = self.cipher.encrypt(plaintext)

        try:
            with transaction.atomic():
                locked_account_id = self._require_locked_authority(token, workspace_id)
                existing = (
                    WebhookSigningSecret.objects.select_related("endpoint")
                    .filter(
                        workspace_id=workspace_id,
                        actor_account_id=locked_account_id,
                        action="created",
                        key_digest=digest,
                    )
                    .first()
                )
                now = self.clock()
                if existing is not None:
                    if existing.fingerprint != fingerprint:
                        raise WebhookKeyReused
                    secrets = list(existing.endpoint.signing_secrets.all())
                    return WebhookMutationResult(
                        endpoint=_metadata_for(existing.endpoint, secrets, now),
                        signing_secret=None,
                        replayed=True,
                    )
                endpoint = WebhookEndpoint.objects.create(
                    workspace_id=workspace_id,
                    label=clean_label,
                    url=clean_url,
                    event_types=clean_events,
                    status="active",
                    created_at=now,
                    updated_at=now,
                )
                secret_row = WebhookSigningSecret.objects.create(
                    workspace_id=workspace_id,
                    endpoint=endpoint,
                    actor_account_id=locked_account_id,
                    action="created",
                    prefix=secret_prefix(plaintext),
                    encrypted_secret=encrypted,
                    key_digest=digest,
                    fingerprint=fingerprint,
                    created_at=now,
                )
                return WebhookMutationResult(
                    endpoint=_metadata_for(endpoint, [secret_row], now),
                    signing_secret=plaintext,
                    replayed=False,
                )
        except OperationalError as error:
            raise WebhookUnavailable from error
        except DatabaseError as error:
            raise WebhookUnavailable from error

    def update_endpoint(self, token, workspace_id, endpoint_id, source, *, updates):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("mutate", account_id, workspace_id, source)
        if not isinstance(updates, dict) or not updates:
            raise WebhookInvalid("body")
        allowed_fields = {"label", "url", "event_types"}
        if set(updates) - allowed_fields:
            raise WebhookInvalid("body")
        clean = {}
        try:
            if "label" in updates:
                clean["label"] = validate_label(updates["label"])
            if "event_types" in updates:
                clean["event_types"] = validate_event_types(updates["event_types"])
        except ValueError as error:
            raise WebhookInvalid(str(error)) from error
        if "url" in updates:
            clean["url"] = self.url_validator.validate(updates["url"])

        try:
            with transaction.atomic():
                self._require_locked_authority(token, workspace_id)
                endpoint = (
                    WebhookEndpoint.objects.select_for_update()
                    .filter(pk=endpoint_id, workspace_id=workspace_id)
                    .first()
                )
                if endpoint is None:
                    raise WebhookNotFound
                now = self.clock()
                for field, value in clean.items():
                    setattr(endpoint, field, value)
                endpoint.updated_at = now
                endpoint.save(update_fields=[*clean.keys(), "updated_at"])
                secrets = list(endpoint.signing_secrets.all())
                return _metadata_for(endpoint, secrets, now)
        except OperationalError as error:
            raise WebhookUnavailable from error

    def rotate_secret(self, token, workspace_id, endpoint_id, source, *, key):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("mutate", account_id, workspace_id, source)
        digest = _key_digest(key)
        fingerprint = request_fingerprint(
            "POST",
            f"/v1/webhook_endpoints/{endpoint_id}/rotate_secret",
            {"endpoint_id": str(endpoint_id)},
        )
        plaintext = self.tokens.create()
        encrypted = self.cipher.encrypt(plaintext)
        grace_hours = getattr(settings, "WEBHOOK_SECRET_ROTATION_GRACE_HOURS", 24)

        try:
            with transaction.atomic():
                locked_account_id = self._require_locked_authority(token, workspace_id)
                endpoint = (
                    WebhookEndpoint.objects.select_for_update()
                    .filter(pk=endpoint_id, workspace_id=workspace_id)
                    .first()
                )
                if endpoint is None:
                    raise WebhookNotFound
                existing = (
                    WebhookSigningSecret.objects.filter(
                        workspace_id=workspace_id,
                        actor_account_id=locked_account_id,
                        action="rotated",
                        key_digest=digest,
                    )
                    .select_related("endpoint")
                    .first()
                )
                now = self.clock()
                if existing is not None:
                    if existing.fingerprint != fingerprint or existing.endpoint_id != endpoint.pk:
                        raise WebhookKeyReused
                    secrets = list(endpoint.signing_secrets.all())
                    return WebhookMutationResult(
                        endpoint=_metadata_for(endpoint, secrets, now),
                        signing_secret=None,
                        replayed=True,
                    )
                WebhookSigningSecret.objects.filter(
                    endpoint=endpoint, expires_at__isnull=True, revoked_at__isnull=True
                ).update(expires_at=now + timedelta(hours=grace_hours))
                WebhookSigningSecret.objects.create(
                    workspace_id=workspace_id,
                    endpoint=endpoint,
                    actor_account_id=locked_account_id,
                    action="rotated",
                    prefix=secret_prefix(plaintext),
                    encrypted_secret=encrypted,
                    key_digest=digest,
                    fingerprint=fingerprint,
                    created_at=now,
                )
                endpoint.updated_at = now
                endpoint.save(update_fields=["updated_at"])
                secrets = list(endpoint.signing_secrets.all())
                return WebhookMutationResult(
                    endpoint=_metadata_for(endpoint, secrets, now),
                    signing_secret=plaintext,
                    replayed=False,
                )
        except OperationalError as error:
            raise WebhookUnavailable from error

    def _set_status(self, token, workspace_id, endpoint_id, source, new_status):
        account_id = self._require_read_authority(token, workspace_id)
        self._admit("toggle", account_id, workspace_id, source)
        try:
            with transaction.atomic():
                self._require_locked_authority(token, workspace_id)
                endpoint = (
                    WebhookEndpoint.objects.select_for_update()
                    .filter(pk=endpoint_id, workspace_id=workspace_id)
                    .first()
                )
                if endpoint is None:
                    raise WebhookNotFound
                now = self.clock()
                if endpoint.status != new_status:
                    endpoint.status = new_status
                    endpoint.updated_at = now
                    endpoint.save(update_fields=["status", "updated_at"])
                secrets = list(endpoint.signing_secrets.all())
                return _metadata_for(endpoint, secrets, now)
        except OperationalError as error:
            raise WebhookUnavailable from error

    def disable_endpoint(self, token, workspace_id, endpoint_id, source):
        return self._set_status(token, workspace_id, endpoint_id, source, "disabled")

    def enable_endpoint(self, token, workspace_id, endpoint_id, source):
        return self._set_status(token, workspace_id, endpoint_id, source, "active")
