from datetime import UTC, timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import memberships_granting, owner_membership_for
from apps.workspaces.application.ports import (
    OnboardingNotFound,
    OnboardingPreconditionRequired,
    OnboardingSnapshot,
    OnboardingStateConflict,
    OnboardingValidation,
    RateLimited,
    StaleOnboarding,
    Unavailable,
)
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE, SERVICE_CATALOG
from apps.workspaces.domain.onboarding import (
    DEFAULT_MODULES,
    format_etag,
    parse_etag,
    validate_onboarding_confirm,
    validate_onboarding_patch,
    validate_selected_modules,
)
from apps.workspaces.domain.permissions import READ_ONBOARDING, WRITE_ONBOARDING
from apps.workspaces.models import WorkspaceEntitlement, WorkspaceOnboarding

DEFAULT_STEP = "profile"
DEFAULT_SERVICE_CATALOG_LIMIT = 25


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def onboarding_body(workspace_id, onboarding: WorkspaceOnboarding | None) -> dict:
    if onboarding is None:
        return {
            "id": None,
            "workspace_id": str(workspace_id),
            "status": "in_progress",
            "current_step": DEFAULT_STEP,
            "selected_modules": list(DEFAULT_MODULES),
            "draft_payload": {},
            "confirmed_at": None,
            "version": 0,
            "created_at": None,
            "updated_at": None,
        }
    return {
        "id": str(onboarding.pk),
        "workspace_id": str(onboarding.workspace_id),
        "status": onboarding.status,
        "current_step": onboarding.current_step,
        "selected_modules": list(onboarding.selected_modules or []),
        "draft_payload": dict(onboarding.draft_payload or {}),
        "confirmed_at": _iso_utc(onboarding.confirmed_at) if onboarding.confirmed_at else None,
        "version": onboarding.version,
        "created_at": _iso_utc(onboarding.created_at),
        "updated_at": _iso_utc(onboarding.updated_at),
    }


def onboarding_snapshot(workspace_id, onboarding: WorkspaceOnboarding | None) -> OnboardingSnapshot:
    version = onboarding.version if onboarding is not None else 0
    return OnboardingSnapshot(onboarding_body(workspace_id, onboarding), format_etag(version))


def _parse_optional_etag(expected_etag):
    if expected_etag is None:
        return None
    try:
        return parse_etag(expected_etag)
    except ValueError as err:
        raise OnboardingValidation([("if_match", "invalid")]) from err


def _grant_selected_entitlements(workspace_id, selected_modules: list[str]):
    for module_code in selected_modules:
        if module_code == PROFESSIONAL_PROFILE:
            grant, created = WorkspaceEntitlement.objects.select_for_update().get_or_create(
                workspace_id=workspace_id,
                module_code=PROFESSIONAL_PROFILE,
                defaults={"is_enabled": True, "unit_limit": None},
            )
            if not created and (not grant.is_enabled or grant.unit_limit is not None):
                grant.is_enabled = True
                grant.unit_limit = None
                grant.save(update_fields=["is_enabled", "unit_limit"])
        elif module_code == SERVICE_CATALOG:
            grant, created = WorkspaceEntitlement.objects.select_for_update().get_or_create(
                workspace_id=workspace_id,
                module_code=SERVICE_CATALOG,
                defaults={"is_enabled": True, "unit_limit": DEFAULT_SERVICE_CATALOG_LIMIT},
            )
            if not created and not grant.is_enabled:
                grant.is_enabled = True
                if grant.unit_limit is None:
                    grant.unit_limit = DEFAULT_SERVICE_CATALOG_LIMIT
                grant.save(update_fields=["is_enabled", "unit_limit"])


class OnboardingService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def read(self, token, workspace_id, source="local") -> OnboardingSnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_ONBOARDING).exists():
                raise OnboardingNotFound
            admission = self.admission.admit(account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            onboarding = WorkspaceOnboarding.objects.filter(workspace_id=workspace_id).first()
            return onboarding_snapshot(workspace_id, onboarding)
        except (OnboardingNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def save_draft(
        self,
        token,
        workspace_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[OnboardingSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_ONBOARDING)
            if member_id is None:
                raise OnboardingNotFound
            expected_tag = _parse_optional_etag(expected_etag)
            normalized, errors = validate_onboarding_patch(values)
            if errors:
                raise OnboardingValidation(errors)
            admission = self.admission.admit(account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_ONBOARDING, lock=True
                )
                if locked_member_id is None:
                    raise OnboardingNotFound
                onboarding = (
                    WorkspaceOnboarding.objects.select_for_update()
                    .filter(workspace_id=workspace_id)
                    .first()
                )
                if onboarding is None:
                    if expected_tag not in (None, "*", 0):
                        raise StaleOnboarding
                    now = timezone.now()
                    onboarding = WorkspaceOnboarding.objects.create(
                        workspace_id=workspace_id,
                        status="in_progress",
                        current_step=normalized.get("current_step", DEFAULT_STEP),
                        selected_modules=normalized.get("selected_modules", list(DEFAULT_MODULES)),
                        draft_payload=normalized.get("draft_payload", {}),
                        confirmed_at=None,
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                    return onboarding_snapshot(workspace_id, onboarding)

                if onboarding.status == "confirmed":
                    raise OnboardingStateConflict
                if expected_tag is None:
                    raise OnboardingPreconditionRequired
                if expected_tag != "*" and expected_tag != onboarding.version:
                    raise StaleOnboarding

                changes = {
                    field: value
                    for field, value in normalized.items()
                    if getattr(onboarding, field) != value
                }
                if changes:
                    for field, value in changes.items():
                        setattr(onboarding, field, value)
                    onboarding.version += 1
                    onboarding.updated_at = max(
                        timezone.now(), onboarding.updated_at + timedelta(microseconds=1)
                    )
                    onboarding.save(update_fields=[*changes, "version", "updated_at"])
                return onboarding_snapshot(workspace_id, onboarding)

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=member_id,
                operation="workspaces.onboarding.save",
                method="PATCH",
                route="/v1/onboarding",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return OnboardingSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            OnboardingNotFound,
            OnboardingValidation,
            OnboardingStateConflict,
            StaleOnboarding,
            OnboardingPreconditionRequired,
            RateLimited,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise database_failure(error.__cause__) from error
            raise Unavailable from error

    def confirm(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[OnboardingSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_ONBOARDING)
            if member_id is None:
                raise OnboardingNotFound
            normalized, errors = validate_onboarding_confirm(values)
            if errors:
                raise OnboardingValidation(errors)
            admission = self.admission.admit(account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_ONBOARDING, lock=True
                )
                if locked_member_id is None:
                    raise OnboardingNotFound
                onboarding = (
                    WorkspaceOnboarding.objects.select_for_update()
                    .filter(workspace_id=workspace_id)
                    .first()
                )
                if onboarding is not None and onboarding.status == "confirmed":
                    raise OnboardingStateConflict

                candidate_modules = (
                    normalized["selected_modules"]
                    if "selected_modules" in normalized
                    else (
                        list(onboarding.selected_modules or [])
                        if onboarding is not None
                        else list(DEFAULT_MODULES)
                    )
                )
                try:
                    selected_modules = validate_selected_modules(
                        candidate_modules, require_non_empty=True
                    )
                except ValueError as err:
                    raise OnboardingValidation([("selected_modules", str(err))]) from err

                now = timezone.now()
                if onboarding is None:
                    onboarding = WorkspaceOnboarding.objects.create(
                        workspace_id=workspace_id,
                        status="confirmed",
                        current_step="review",
                        selected_modules=selected_modules,
                        draft_payload={},
                        confirmed_at=now,
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                else:
                    onboarding.status = "confirmed"
                    onboarding.selected_modules = selected_modules
                    onboarding.confirmed_at = now
                    onboarding.version += 1
                    onboarding.updated_at = max(
                        now, onboarding.updated_at + timedelta(microseconds=1)
                    )
                    onboarding.save(
                        update_fields=[
                            "status",
                            "selected_modules",
                            "confirmed_at",
                            "version",
                            "updated_at",
                        ]
                    )

                _grant_selected_entitlements(workspace_id, selected_modules)
                record_event(
                    workspace_id=workspace_id,
                    event_type="onboarding.confirmed",
                    version=1,
                    occurred_at=onboarding.updated_at,
                    request_id=request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                    data={
                        "object": "workspace_onboarding",
                        "id": str(onboarding.pk),
                        "status": "confirmed",
                        "selected_modules": selected_modules,
                        "updated_at": _iso_utc(onboarding.updated_at),
                    },
                )
                return onboarding_snapshot(workspace_id, onboarding)

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=member_id,
                operation="workspaces.onboarding.confirm",
                method="POST",
                route="/v1/onboarding/confirm",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return OnboardingSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            OnboardingNotFound,
            OnboardingValidation,
            OnboardingStateConflict,
            RateLimited,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise database_failure(error.__cause__) from error
            raise Unavailable from error
