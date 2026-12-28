"""Application service for staff invitations, membership listing, discovery, and revocation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.domain.policies import canonical_address
from apps.integrations.application.events import (
    record_membership_accepted,
    record_membership_invitation_revoked,
    record_membership_invited,
    record_membership_revoked,
    record_membership_scope_updated,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.audit import record_staff_audit
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import (
    memberships_granting,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import RateLimited, StaleSettings, Unavailable
from apps.workspaces.application.provisioning import workspace_body
from apps.workspaces.domain.audit import (
    MEMBERSHIP_ACCEPTED,
    MEMBERSHIP_INVITATION_REVOKED,
    MEMBERSHIP_INVITED,
    MEMBERSHIP_REVOKED,
    MEMBERSHIP_SCOPE_UPDATED,
)
from apps.workspaces.domain.permissions import READ_MEMBERSHIPS, WRITE_MEMBERSHIPS
from apps.workspaces.domain.staff import (
    INVITATION_LIFETIME_DAYS,
    OWNER_ROLE,
    effective_invitation_status,
    ensure_invitation_acceptable,
    ensure_invitation_revocable,
    ensure_membership_revocable,
    validate_invitable_role,
    validate_invitation_locale,
    validate_invitation_status_filter,
    validate_invitation_token_syntax,
    validate_membership_status_filter,
)
from apps.workspaces.models import Membership, StaffInvitation, Workspace
from modora.api.pagination import SignedCursorCodec


class StaffNotFound(Exception):
    pass


class StaffValidation(Exception):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("validation_error")
        self.errors = errors


class StaffConflict(Exception):
    pass


class InvalidStaffTransition(Exception):
    pass


class StaffPermissionDenied(Exception):
    pass


class StaffPreconditionRequired(Exception):
    pass


@dataclass(frozen=True)
class StaffSessionActor:
    token: str | None
    source: str


@dataclass(frozen=True)
class StaffCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    scopes: frozenset[str] | tuple[str, ...]
    source: str


@dataclass(frozen=True)
class StaffSnapshot:
    body: dict[str, Any]
    etag: str
    replayed: bool = False


@dataclass(frozen=True)
class StaffPage:
    results: list[dict[str, Any]]
    next_cursor: str | None
    previous_cursor: str | None


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic(now: datetime, current: datetime) -> datetime:
    return max(now, current + timedelta(microseconds=1))


def membership_etag(membership_id: UUID, updated_at: datetime) -> str:
    return f'"membership-v1:{membership_id}:{_utc_iso(updated_at)}"'


def invitation_etag(invitation_id: UUID, updated_at: datetime) -> str:
    return f'"staff-invitation-v1:{invitation_id}:{_utc_iso(updated_at)}"'


def _parse_optional_uuid(raw: Any, field_name: str) -> UUID | None:
    if raw is None:
        return None
    if isinstance(raw, UUID):
        return raw
    if not isinstance(raw, str):
        raise StaffValidation([(field_name, "invalid")])
    try:
        parsed = UUID(raw)
        if str(parsed) != raw:
            raise ValueError
        return parsed
    except ValueError as error:
        raise StaffValidation([(field_name, "invalid")]) from error


def membership_body(member: Membership) -> dict[str, Any]:
    return {
        "id": str(member.pk),
        "workspace_id": str(member.workspace_id),
        "user_id": str(member.user_id),
        "user_email": member.user.email,
        "role": member.role,
        "status": member.status,
        "branch_id": str(member.branch_id) if member.branch_id else None,
        "department_id": str(member.department_id) if member.department_id else None,
        "revoked_at": _utc_iso(member.revoked_at),
        "created_at": _utc_iso(member.created_at),
        "updated_at": _utc_iso(member.updated_at),
    }


def invitation_body(invitation: StaffInvitation, now: datetime) -> dict[str, Any]:
    return {
        "id": str(invitation.pk),
        "workspace_id": str(invitation.workspace_id),
        "email": invitation.email,
        "role": invitation.role,
        "locale": invitation.locale,
        "status": effective_invitation_status(invitation.status, invitation.expires_at, now),
        "branch_id": str(invitation.branch_id) if invitation.branch_id else None,
        "department_id": str(invitation.department_id) if invitation.department_id else None,
        "delivery_state": invitation.delivery_state,
        "delivery_attempt_count": invitation.delivery_attempt_count,
        "sent_at": _utc_iso(invitation.sent_at),
        "expires_at": _utc_iso(invitation.expires_at),
        "accepted_at": _utc_iso(invitation.accepted_at),
        "revoked_at": _utc_iso(invitation.revoked_at),
        "membership_id": str(invitation.membership_id) if invitation.membership_id else None,
        "created_at": _utc_iso(invitation.created_at),
        "updated_at": _utc_iso(invitation.updated_at),
    }


def _normalize_invite_email(raw_email: Any) -> tuple[str, str]:
    try:
        display, canonical = canonical_address(raw_email)
        validate_email(display)
    except (ValueError, TypeError, DjangoValidationError) as error:
        raise StaffValidation([("email", "invalid")]) from error
    return display, canonical


def _paginate_queryset(queryset, *, codec: SignedCursorCodec, scope_id: UUID, limit: int, cursor):
    direction = "next"
    if cursor is not None:
        try:
            direction, cursor_ts, cursor_id = codec.decode(cursor, scope_id)
        except ValueError as error:
            raise StaffValidation([("cursor", "invalid")]) from error
        if direction == "next":
            queryset = queryset.filter(
                Q(created_at__gt=cursor_ts) | Q(created_at=cursor_ts, pk__gt=cursor_id)
            ).order_by("created_at", "pk")
        else:
            queryset = queryset.filter(
                Q(created_at__lt=cursor_ts) | Q(created_at=cursor_ts, pk__lt=cursor_id)
            ).order_by("-created_at", "-pk")
    else:
        queryset = queryset.order_by("created_at", "pk")

    rows = list(queryset[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    if direction == "prev":
        rows.reverse()

    next_cursor = None
    prev_cursor = None
    if rows:
        if direction == "next":
            if has_more:
                last = rows[-1]
                next_cursor = codec.encode(scope_id, "next", last.created_at, last.pk)
            if cursor is not None:
                first = rows[0]
                prev_cursor = codec.encode(scope_id, "prev", first.created_at, first.pk)
        else:
            last = rows[-1]
            next_cursor = codec.encode(scope_id, "next", last.created_at, last.pk)
            if has_more:
                first = rows[0]
                prev_cursor = codec.encode(scope_id, "prev", first.created_at, first.pk)
    return rows, next_cursor, prev_cursor


_ACCESSIBLE_CODEC = SignedCursorCodec(salt="workspaces.accessible.cursor.v1")
_MEMBERSHIPS_CODEC = SignedCursorCodec(salt="workspaces.memberships.cursor.v1")
_INVITATIONS_CODEC = SignedCursorCodec(salt="workspaces.staff_invitations.cursor.v1")


class StaffManagementService:
    def __init__(
        self,
        *,
        current_account_id,
        locked_account_id,
        locked_booking_account,
        admission,
        locks,
        tokens,
        token_cipher,
        broker,
        clock=None,
        lifetime_days: int = INVITATION_LIFETIME_DAYS,
    ):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.locked_booking_account = locked_booking_account
        self.admission = admission
        self.locks = locks
        self.tokens = tokens
        self.token_cipher = token_cipher
        self.broker = broker
        self.clock = clock or timezone.now
        self.lifetime_days = lifetime_days

    def _admit(self, bucket: str, *, account_id=None, workspace_id=None, source: str) -> None:
        decision = self.admission.admit(
            bucket, account_id=account_id, workspace_id=workspace_id, source=source
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    def _authorize_read(self, actor, workspace_id: UUID, permission: str):
        if isinstance(actor, StaffCredentialActor):
            if permission not in actor.scopes:
                raise StaffPermissionDenied
            if actor.workspace_id != workspace_id:
                raise StaffNotFound
            self._admit(
                "list",
                account_id=actor.credential_id,
                workspace_id=workspace_id,
                source=actor.source,
            )
            return ("api_credential", actor.credential_id)
        account_id = self.current_account_id(actor.token)
        member_id = (
            memberships_granting(account_id, workspace_id, permission)
            .values_list("pk", flat=True)
            .first()
        )
        if member_id is None:
            raise StaffNotFound
        self._admit("list", account_id=account_id, workspace_id=workspace_id, source=actor.source)
        return ("member", account_id)

    def _authorize_write_precheck(self, actor, workspace_id: UUID, permission: str, bucket: str):
        if isinstance(actor, StaffCredentialActor):
            if permission not in actor.scopes:
                raise StaffPermissionDenied
            if actor.workspace_id != workspace_id:
                raise StaffNotFound
            self._admit(
                bucket,
                account_id=actor.credential_id,
                workspace_id=workspace_id,
                source=actor.source,
            )
            return ("api_credential", actor.credential_id)
        account_id = self.current_account_id(actor.token)
        if not memberships_granting(account_id, workspace_id, permission).exists():
            raise StaffNotFound
        self._admit(bucket, account_id=account_id, workspace_id=workspace_id, source=actor.source)
        return ("member", account_id)

    def _lock_workspace_and_actor(
        self, actor, caller_id: UUID, workspace_id: UUID, permission: str
    ):
        self.locks.set_timeout()
        if isinstance(actor, StaffCredentialActor):
            workspace = Workspace.objects.select_for_update().filter(pk=workspace_id).first()
            if workspace is None:
                raise StaffNotFound
            return workspace, "api_credential", actor.credential_id
        if self.locked_account_id(actor.token) != caller_id:
            raise AuthenticationRequired
        workspace = (
            Workspace.objects.select_for_update()
            .filter(pk=workspace_id, owner_id=caller_id)
            .first()
        )
        if workspace is None:
            raise StaffNotFound
        member = (
            memberships_granting(caller_id, workspace_id, permission)
            .select_for_update(of=("self",))
            .first()
        )
        if member is None:
            raise StaffNotFound
        return workspace, "member", member.pk

    def list_accessible_workspaces(
        self, token: str | None, source: str, *, limit: int = 25, cursor: str | None = None
    ) -> StaffPage:
        try:
            account_id = self.current_account_id(token)
            self._admit("accessible", account_id=account_id, source=source)
            queryset = (
                Membership.objects.select_related("workspace")
                .filter(user_id=account_id, status="active")
                .filter(
                    Q(role=OWNER_ROLE, workspace__owner_id=account_id)
                    | Q(role__in=("receptionist", "provider"))
                )
            )
            rows, next_cursor, prev_cursor = _paginate_queryset(
                queryset, codec=_ACCESSIBLE_CODEC, scope_id=account_id, limit=limit, cursor=cursor
            )
            results = [
                {
                    "workspace": workspace_body(row.workspace),
                    "membership": {
                        "id": str(row.pk),
                        "role": row.role,
                        "status": row.status,
                        "branch_id": str(row.branch_id) if row.branch_id else None,
                        "department_id": str(row.department_id) if row.department_id else None,
                        "created_at": _utc_iso(row.created_at),
                        "updated_at": _utc_iso(row.updated_at),
                    },
                }
                for row in rows
            ]
            return StaffPage(results, next_cursor, prev_cursor)
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_memberships(
        self,
        actor,
        workspace_id: UUID,
        *,
        status: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> StaffPage:
        try:
            try:
                status_filter = validate_membership_status_filter(status)
            except ValueError as error:
                raise StaffValidation([("status", "invalid")]) from error
            self._authorize_read(actor, workspace_id, READ_MEMBERSHIPS)
            queryset = Membership.objects.select_related("user").filter(workspace_id=workspace_id)
            if status_filter is not None:
                queryset = queryset.filter(status=status_filter)
            rows, next_cursor, prev_cursor = _paginate_queryset(
                queryset,
                codec=_MEMBERSHIPS_CODEC,
                scope_id=workspace_id,
                limit=limit,
                cursor=cursor,
            )
            return StaffPage([membership_body(row) for row in rows], next_cursor, prev_cursor)
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def get_membership(self, actor, workspace_id: UUID, membership_id: UUID) -> StaffSnapshot:
        try:
            self._authorize_read(actor, workspace_id, READ_MEMBERSHIPS)
            member = (
                Membership.objects.select_related("user")
                .filter(pk=membership_id, workspace_id=workspace_id)
                .first()
            )
            if member is None:
                raise StaffNotFound
            return StaffSnapshot(
                membership_body(member), membership_etag(member.pk, member.updated_at)
            )
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def revoke_membership(
        self,
        actor,
        workspace_id: UUID,
        membership_id: UUID,
        *,
        idempotency_key: str | None,
        expected_etag: str | None = None,
        request_id: UUID | None = None,
    ) -> StaffSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_MEMBERSHIPS, "revoke"
            )
            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.memberships.revoke",
                method="POST",
                route=f"/v1/memberships/{membership_id}/revoke",
            )
            payload = {"membership_id": str(membership_id), "if_match": expected_etag}

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_MEMBERSHIPS
                )
                target = (
                    Membership.objects.select_related("user")
                    .select_for_update(of=("self",))
                    .filter(pk=membership_id, workspace_id=workspace.pk)
                    .first()
                )
                if target is None:
                    raise StaffNotFound
                current_etag = membership_etag(target.pk, target.updated_at)
                if expected_etag is not None and expected_etag != current_etag:
                    raise StaleSettings
                try:
                    ensure_membership_revocable(
                        target.role,
                        target.status,
                        is_workspace_owner=(target.user_id == workspace.owner_id),
                    )
                except ValueError as error:
                    raise InvalidStaffTransition from error
                now = self.clock()
                target.status = "revoked"
                target.revoked_at = now
                target.updated_at = _monotonic(now, target.updated_at)
                target.save(update_fields=["status", "revoked_at", "updated_at"])
                body = membership_body(target)
                etag = membership_etag(target.pk, target.updated_at)
                record_staff_audit(
                    workspace.pk,
                    actor_id,
                    action=MEMBERSHIP_REVOKED,
                    occurred_at=target.updated_at,
                    metadata={
                        "membership_id": str(target.pk),
                        "role": target.role,
                        "previous_status": "active",
                        "status": "revoked",
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_membership_revoked(
                    workspace_id=workspace.pk,
                    membership_id=target.pk,
                    role=target.role,
                    revoked_at=target.revoked_at,
                    updated_at=target.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 200, {"body": body, "etag": etag}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return StaffSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            InvalidStaffTransition,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            RateLimited,
            StaffNotFound,
            StaffPermissionDenied,
            StaffValidation,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_invitations(
        self,
        actor,
        workspace_id: UUID,
        *,
        status: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> StaffPage:
        try:
            try:
                status_filter = validate_invitation_status_filter(status)
            except ValueError as error:
                raise StaffValidation([("status", "invalid")]) from error
            self._authorize_read(actor, workspace_id, READ_MEMBERSHIPS)
            now = self.clock()
            queryset = StaffInvitation.objects.filter(workspace_id=workspace_id)
            if status_filter == "pending":
                queryset = queryset.filter(status="pending", expires_at__gt=now)
            elif status_filter == "expired":
                queryset = queryset.filter(
                    Q(status="expired") | Q(status="pending", expires_at__lte=now)
                )
            elif status_filter in ("accepted", "revoked"):
                queryset = queryset.filter(status=status_filter)
            rows, next_cursor, prev_cursor = _paginate_queryset(
                queryset,
                codec=_INVITATIONS_CODEC,
                scope_id=workspace_id,
                limit=limit,
                cursor=cursor,
            )
            return StaffPage([invitation_body(row, now) for row in rows], next_cursor, prev_cursor)
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def create_invitation(
        self,
        actor,
        workspace_id: UUID,
        *,
        email: Any,
        role: Any,
        locale: Any = None,
        branch_id: Any = None,
        department_id: Any = None,
        idempotency_key: str | None,
        request_id: UUID | None = None,
    ) -> StaffSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_MEMBERSHIPS, "invite"
            )
            display_email, canonical_email = _normalize_invite_email(email)
            try:
                validated_role = validate_invitable_role(role)
            except ValueError as error:
                raise StaffValidation([("role", "invalid")]) from error
            if locale is not None:
                try:
                    validate_invitation_locale(locale, "en")
                except ValueError as error:
                    raise StaffValidation([("locale", "invalid")]) from error
            clean_branch_id = _parse_optional_uuid(branch_id, "branch_id")
            clean_department_id = _parse_optional_uuid(department_id, "department_id")
            if clean_department_id is not None and clean_branch_id is None:
                raise StaffValidation([("department_id", "invalid")])

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.staff_invitations.create",
                method="POST",
                route="/v1/staff_invitations",
            )
            # Resolve locale deterministically before fingerprinting so retries match.
            ws_locale = (
                Workspace.objects.filter(pk=workspace_id)
                .values_list("default_locale", flat=True)
                .first()
            )
            resolved_locale = validate_invitation_locale(locale, ws_locale or "en")
            payload = {
                "canonical_email": canonical_email,
                "role": validated_role,
                "locale": resolved_locale,
                "branch_id": str(clean_branch_id) if clean_branch_id else None,
                "department_id": str(clean_department_id) if clean_department_id else None,
            }

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_MEMBERSHIPS
                )
                if not validate_active_org_scope(
                    workspace.pk, clean_branch_id, clean_department_id
                ):
                    field = "department_id" if clean_department_id is not None else "branch_id"
                    raise StaffValidation([(field, "invalid")])
                now = self.clock()
                if Membership.objects.filter(
                    workspace_id=workspace.pk,
                    user__canonical_email=canonical_email,
                    status="active",
                ).exists():
                    raise StaffConflict
                # Materialize stale expired pending rows for this email before creating a fresh invite.
                stale_rows = list(
                    StaffInvitation.objects.select_for_update().filter(
                        workspace_id=workspace.pk,
                        canonical_email=canonical_email,
                        status="pending",
                        expires_at__lte=now,
                    )
                )
                for stale in stale_rows:
                    stale.status = "expired"
                    stale.encrypted_token = ""
                    if stale.delivery_state == "pending":
                        stale.delivery_state = "suppressed"
                        stale.next_delivery_at = None
                    stale.updated_at = _monotonic(now, stale.updated_at)
                    stale.save(
                        update_fields=[
                            "status",
                            "encrypted_token",
                            "delivery_state",
                            "next_delivery_at",
                            "updated_at",
                        ]
                    )
                if StaffInvitation.objects.filter(
                    workspace_id=workspace.pk,
                    canonical_email=canonical_email,
                    status="pending",
                ).exists():
                    raise StaffConflict

                raw_token, token_digest = self.tokens.create()
                expires_at = now + timedelta(days=self.lifetime_days)
                invitation = StaffInvitation(
                    workspace=workspace,
                    email=display_email,
                    canonical_email=canonical_email,
                    role=validated_role,
                    locale=resolved_locale,
                    status="pending",
                    branch_id=clean_branch_id,
                    department_id=clean_department_id,
                    token_digest=token_digest,
                    encrypted_token="",
                    invited_by_actor_type=actor_type,
                    invited_by_actor_id=actor_id,
                    expires_at=expires_at,
                    delivery_state="pending",
                    delivery_attempt_count=0,
                    next_delivery_at=now,
                    created_at=now,
                    updated_at=now,
                )
                invitation.encrypted_token = self.token_cipher.protect(
                    str(invitation.pk), canonical_email, raw_token
                )
                try:
                    invitation.save()
                except IntegrityError as error:
                    raise StaffConflict from error

                body = invitation_body(invitation, now)
                etag = invitation_etag(invitation.pk, invitation.updated_at)
                record_staff_audit(
                    workspace.pk,
                    actor_id,
                    action=MEMBERSHIP_INVITED,
                    occurred_at=invitation.updated_at,
                    metadata={
                        "invitation_id": str(invitation.pk),
                        "role": invitation.role,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_membership_invited(
                    workspace_id=workspace.pk,
                    invitation_id=invitation.pk,
                    role=invitation.role,
                    expires_at=invitation.expires_at,
                    updated_at=invitation.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    branch_id=invitation.branch_id,
                    department_id=invitation.department_id,
                )
                inv_id = str(invitation.pk)
                transaction.on_commit(lambda: self.broker.enqueue(inv_id))
                return 201, {"body": body, "etag": etag}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return StaffSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            RateLimited,
            StaffConflict,
            StaffNotFound,
            StaffPermissionDenied,
            StaffValidation,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def revoke_invitation(
        self,
        actor,
        workspace_id: UUID,
        invitation_id: UUID,
        *,
        idempotency_key: str | None,
        expected_etag: str | None = None,
        request_id: UUID | None = None,
    ) -> StaffSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_MEMBERSHIPS, "revoke"
            )
            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.staff_invitations.revoke",
                method="POST",
                route=f"/v1/staff_invitations/{invitation_id}/revoke",
            )
            payload = {"invitation_id": str(invitation_id), "if_match": expected_etag}

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_MEMBERSHIPS
                )
                invitation = (
                    StaffInvitation.objects.select_for_update()
                    .filter(pk=invitation_id, workspace_id=workspace.pk)
                    .first()
                )
                if invitation is None:
                    raise StaffNotFound
                current_etag = invitation_etag(invitation.pk, invitation.updated_at)
                if expected_etag is not None and expected_etag != current_etag:
                    raise StaleSettings
                now = self.clock()
                try:
                    ensure_invitation_revocable(invitation.status, invitation.expires_at, now)
                except ValueError as error:
                    raise InvalidStaffTransition from error
                invitation.status = "revoked"
                invitation.revoked_at = now
                invitation.encrypted_token = ""
                if invitation.delivery_state == "pending":
                    invitation.delivery_state = "suppressed"
                    invitation.next_delivery_at = None
                invitation.updated_at = _monotonic(now, invitation.updated_at)
                invitation.save(
                    update_fields=[
                        "status",
                        "revoked_at",
                        "encrypted_token",
                        "delivery_state",
                        "next_delivery_at",
                        "updated_at",
                    ]
                )
                body = invitation_body(invitation, now)
                etag = invitation_etag(invitation.pk, invitation.updated_at)
                record_staff_audit(
                    workspace.pk,
                    actor_id,
                    action=MEMBERSHIP_INVITATION_REVOKED,
                    occurred_at=invitation.updated_at,
                    metadata={
                        "invitation_id": str(invitation.pk),
                        "role": invitation.role,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_membership_invitation_revoked(
                    workspace_id=workspace.pk,
                    invitation_id=invitation.pk,
                    role=invitation.role,
                    revoked_at=invitation.revoked_at,
                    updated_at=invitation.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 200, {"body": body, "etag": etag}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return StaffSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            InvalidStaffTransition,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            RateLimited,
            StaffNotFound,
            StaffPermissionDenied,
            StaffValidation,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def accept_invitation(
        self,
        token: str | None,
        source: str,
        *,
        invitation_token: Any,
        idempotency_key: str | None,
        request_id: UUID | None = None,
    ) -> StaffSnapshot:
        try:
            try:
                validated_token = validate_invitation_token_syntax(invitation_token)
            except ValueError as error:
                raise StaffValidation([("token", "invalid")]) from error
            with transaction.atomic():
                account = self.locked_booking_account(token)
            self._admit("accept", account_id=account.id, source=source)
            token_digest = self.tokens.digest(validated_token)
            candidate = (
                StaffInvitation.objects.filter(token_digest=token_digest)
                .values("id", "workspace_id", "canonical_email")
                .first()
            )
            if candidate is None or candidate["canonical_email"] != account.canonical_email:
                raise StaffNotFound

            scope = IdempotencyScope(
                workspace_id=candidate["workspace_id"],
                caller_type="public_account",
                caller_id=account.id,
                operation="workspaces.staff_invitations.accept",
                method="POST",
                route="/v1/staff_invitations/accept",
            )
            payload = {"token_digest": token_digest}

            def _apply():
                self.locks.set_timeout()
                locked_account = self.locked_booking_account(token)
                if locked_account.id != account.id:
                    raise AuthenticationRequired
                workspace = (
                    Workspace.objects.select_for_update()
                    .filter(pk=candidate["workspace_id"])
                    .first()
                )
                if workspace is None:
                    raise StaffNotFound
                invitation = (
                    StaffInvitation.objects.select_for_update()
                    .filter(pk=candidate["id"], workspace_id=workspace.pk)
                    .first()
                )
                if (
                    invitation is None
                    or invitation.canonical_email != locked_account.canonical_email
                ):
                    raise StaffNotFound
                now = self.clock()
                try:
                    ensure_invitation_acceptable(invitation.status, invitation.expires_at, now)
                except ValueError as error:
                    raise InvalidStaffTransition from error

                if not validate_active_org_scope(
                    workspace.pk, invitation.branch_id, invitation.department_id
                ):
                    raise InvalidStaffTransition

                existing_member = (
                    Membership.objects.select_related("user")
                    .select_for_update(of=("self",))
                    .filter(workspace_id=workspace.pk, user_id=locked_account.id)
                    .first()
                )
                if existing_member is not None:
                    if existing_member.status == "active" or existing_member.role == OWNER_ROLE:
                        raise InvalidStaffTransition
                    existing_member.role = invitation.role
                    existing_member.status = "active"
                    existing_member.branch_id = invitation.branch_id
                    existing_member.department_id = invitation.department_id
                    existing_member.revoked_at = None
                    existing_member.updated_at = _monotonic(now, existing_member.updated_at)
                    existing_member.save(
                        update_fields=[
                            "role",
                            "status",
                            "branch_id",
                            "department_id",
                            "revoked_at",
                            "updated_at",
                        ]
                    )
                    member = existing_member
                else:
                    member = Membership.objects.create(
                        workspace=workspace,
                        user_id=locked_account.id,
                        role=invitation.role,
                        status="active",
                        branch_id=invitation.branch_id,
                        department_id=invitation.department_id,
                        revoked_at=None,
                        created_at=now,
                        updated_at=now,
                    )
                    member = Membership.objects.select_related("user").get(pk=member.pk)

                invitation.status = "accepted"
                invitation.accepted_at = now
                invitation.accepted_by_user_id = locked_account.id
                invitation.membership = member
                invitation.encrypted_token = ""
                if invitation.delivery_state == "pending":
                    invitation.delivery_state = "suppressed"
                    invitation.next_delivery_at = None
                invitation.updated_at = _monotonic(now, invitation.updated_at)
                invitation.save(
                    update_fields=[
                        "status",
                        "accepted_at",
                        "accepted_by_user_id",
                        "membership",
                        "encrypted_token",
                        "delivery_state",
                        "next_delivery_at",
                        "updated_at",
                    ]
                )
                record_staff_audit(
                    workspace.pk,
                    member.pk,
                    action=MEMBERSHIP_ACCEPTED,
                    occurred_at=invitation.updated_at,
                    metadata={
                        "invitation_id": str(invitation.pk),
                        "membership_id": str(member.pk),
                        "role": invitation.role,
                    },
                    request_id=request_id,
                )
                record_membership_accepted(
                    workspace_id=workspace.pk,
                    membership_id=member.pk,
                    invitation_id=invitation.pk,
                    role=invitation.role,
                    updated_at=invitation.updated_at,
                    request_id=request_id,
                    branch_id=member.branch_id,
                    department_id=member.department_id,
                )
                body = {
                    "membership": membership_body(member),
                    "workspace": {"id": str(workspace.pk), "name": workspace.name},
                }
                return 200, {"body": body, "etag": membership_etag(member.pk, member.updated_at)}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return StaffSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            InvalidStaffTransition,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            RateLimited,
            StaffNotFound,
            StaffValidation,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def update_membership_scope(
        self,
        actor,
        workspace_id: UUID,
        membership_id: UUID,
        *,
        patch: dict[str, Any],
        expected_etag: str | None,
        idempotency_key: str | None = None,
        request_id: UUID | None = None,
    ) -> StaffSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_MEMBERSHIPS, "write"
            )
            if not expected_etag:
                raise StaffPreconditionRequired
            if (
                not isinstance(patch, dict)
                or not patch
                or set(patch) - {"branch_id", "department_id"}
            ):
                raise StaffValidation([("body", "invalid")])
            parsed_patch: dict[str, UUID | None] = {}
            for field_name in ("branch_id", "department_id"):
                if field_name in patch:
                    parsed_patch[field_name] = _parse_optional_uuid(patch[field_name], field_name)

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_MEMBERSHIPS
                )
                target = (
                    Membership.objects.select_related("user")
                    .select_for_update(of=("self",))
                    .filter(pk=membership_id, workspace_id=workspace.pk)
                    .first()
                )
                if target is None:
                    raise StaffNotFound
                if target.role == OWNER_ROLE or target.user_id == workspace.owner_id:
                    raise InvalidStaffTransition
                if target.status != "active":
                    raise InvalidStaffTransition
                current_etag = membership_etag(target.pk, target.updated_at)
                if expected_etag != current_etag:
                    raise StaleSettings
                prev_branch_id = target.branch_id
                prev_dept_id = target.department_id
                next_branch_id = parsed_patch.get("branch_id", prev_branch_id)
                next_dept_id = parsed_patch.get("department_id", prev_dept_id)
                if next_dept_id is not None and next_branch_id is None:
                    raise StaffValidation([("department_id", "invalid")])
                if not validate_active_org_scope(workspace.pk, next_branch_id, next_dept_id):
                    field = "department_id" if next_dept_id is not None else "branch_id"
                    raise StaffValidation([(field, "invalid")])
                if (next_branch_id, next_dept_id) != (prev_branch_id, prev_dept_id):
                    now = self.clock()
                    target.branch_id = next_branch_id
                    target.department_id = next_dept_id
                    target.updated_at = _monotonic(now, target.updated_at)
                    target.save(update_fields=["branch_id", "department_id", "updated_at"])
                    record_staff_audit(
                        workspace.pk,
                        actor_id,
                        action=MEMBERSHIP_SCOPE_UPDATED,
                        occurred_at=target.updated_at,
                        metadata={
                            "membership_id": str(target.pk),
                            "role": target.role,
                            "previous_branch_id": str(prev_branch_id) if prev_branch_id else None,
                            "previous_department_id": str(prev_dept_id) if prev_dept_id else None,
                            "branch_id": str(next_branch_id) if next_branch_id else None,
                            "department_id": str(next_dept_id) if next_dept_id else None,
                            "actor_type": actor_type,
                        },
                        request_id=request_id,
                    )
                    record_membership_scope_updated(
                        workspace_id=workspace.pk,
                        membership_id=target.pk,
                        role=target.role,
                        previous_branch_id=prev_branch_id,
                        previous_department_id=prev_dept_id,
                        branch_id=next_branch_id,
                        department_id=next_dept_id,
                        updated_at=target.updated_at,
                        request_id=request_id,
                        actor_type=actor_type,
                        actor_id=actor_id,
                    )
                return 200, {
                    "body": membership_body(target),
                    "etag": membership_etag(target.pk, target.updated_at),
                }

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    _, data = _apply()
                return StaffSnapshot(data["body"], data["etag"], False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.memberships.scope_update",
                method="PATCH",
                route=f"/v1/memberships/{membership_id}",
            )
            payload = {
                "membership_id": str(membership_id),
                "branch_id": str(parsed_patch["branch_id"])
                if "branch_id" in parsed_patch and parsed_patch["branch_id"] is not None
                else (None if "branch_id" in parsed_patch else "__unchanged__"),
                "department_id": str(parsed_patch["department_id"])
                if "department_id" in parsed_patch and parsed_patch["department_id"] is not None
                else (None if "department_id" in parsed_patch else "__unchanged__"),
                "if_match": expected_etag,
            }
            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return StaffSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            InvalidStaffTransition,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            RateLimited,
            StaffNotFound,
            StaffPermissionDenied,
            StaffPreconditionRequired,
            StaffValidation,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error
