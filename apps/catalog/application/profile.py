from datetime import UTC, timedelta

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.catalog.application.ports import (
    ProfileNotFound,
    ProfilePreconditionRequired,
    ProfileSlugConflict,
    ProfileSnapshot,
    ProfileValidation,
    RateLimited,
    StaleProfile,
    Unavailable,
)
from apps.catalog.domain.profile import format_etag, parse_etag, validate_profile_patch
from apps.catalog.models import ProfessionalProfile
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.permissions import (
    lock_workspace,
    memberships_granting,
    owner_membership_for,
)
from apps.workspaces.domain.permissions import READ_PROFILE, WRITE_PROFILE


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def profile_body(profile: ProfessionalProfile) -> dict:
    return {
        "id": str(profile.pk),
        "workspace_id": str(profile.workspace_id),
        "slug": profile.slug,
        "display_name": dict(profile.display_name or {}),
        "headline": dict(profile.headline or {}),
        "bio": dict(profile.bio or {}),
        "status": profile.status,
        "published_at": _iso_utc(profile.published_at) if profile.published_at else None,
        "version": profile.version,
        "created_at": _iso_utc(profile.created_at),
        "updated_at": _iso_utc(profile.updated_at),
    }


def profile_snapshot(profile: ProfessionalProfile) -> ProfileSnapshot:
    return ProfileSnapshot(profile_body(profile), format_etag(profile.version))


def _parse_expected_etag(expected_etag):
    if expected_etag is None:
        return None
    try:
        return parse_etag(expected_etag)
    except ValueError as err:
        raise ProfileValidation([("if_match", "invalid")]) from err


def _emit_profile_updated(profile: ProfessionalProfile, *, request_id, actor_type, actor_id):
    timestamp = _iso_utc(profile.updated_at)
    record_event(
        workspace_id=profile.workspace_id,
        event_type="profile.updated",
        version=1,
        occurred_at=profile.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "professional_profile",
            "id": str(profile.pk),
            "slug": profile.slug,
            "status": profile.status,
            "updated_at": timestamp,
        },
    )


def _apply_upsert(
    workspace_id,
    values,
    expected_tag,
    request_id,
    *,
    actor_type,
    actor_id,
) -> ProfileSnapshot:
    profile = (
        ProfessionalProfile.objects.select_for_update().filter(workspace_id=workspace_id).first()
    )
    if profile is None:
        if expected_tag is not None and expected_tag != "*":
            raise StaleProfile
        normalized, errors = validate_profile_patch(values, creating=True)
        if errors:
            raise ProfileValidation(errors)
        now = timezone.now()
        try:
            profile = ProfessionalProfile.objects.create(
                workspace_id=workspace_id,
                slug=normalized["slug"],
                display_name=normalized["display_name"],
                headline=normalized.get("headline", {}),
                bio=normalized.get("bio", {}),
                status="draft",
                published_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
        except IntegrityError as error:
            raise ProfileSlugConflict from error
        _emit_profile_updated(
            profile, request_id=request_id, actor_type=actor_type, actor_id=actor_id
        )
        return profile_snapshot(profile)

    if expected_tag is None:
        raise ProfilePreconditionRequired
    if expected_tag != "*" and expected_tag != profile.version:
        raise StaleProfile

    normalized, errors = validate_profile_patch(values, creating=False)
    if errors:
        raise ProfileValidation(errors)

    changes = {
        field: value for field, value in normalized.items() if getattr(profile, field) != value
    }
    if changes:
        for field, value in changes.items():
            setattr(profile, field, value)
        profile.version += 1
        profile.updated_at = max(timezone.now(), profile.updated_at + timedelta(microseconds=1))
        try:
            profile.save(update_fields=[*changes, "version", "updated_at"])
        except IntegrityError as error:
            raise ProfileSlugConflict from error
        _emit_profile_updated(
            profile, request_id=request_id, actor_type=actor_type, actor_id=actor_id
        )
    return profile_snapshot(profile)


class ProfileService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def read(self, token, workspace_id, source="local") -> ProfileSnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_PROFILE).exists():
                raise ProfileNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            profile = ProfessionalProfile.objects.filter(workspace_id=workspace_id).first()
            if profile is None:
                raise ProfileNotFound
            return profile_snapshot(profile)
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_by_credential(self, workspace_id) -> ProfileSnapshot:
        try:
            profile = ProfessionalProfile.objects.filter(workspace_id=workspace_id).first()
            if profile is None:
                raise ProfileNotFound
            return profile_snapshot(profile)
        except DatabaseError as error:
            raise _database_failure(error) from error

    def upsert(
        self,
        token,
        workspace_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProfileSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROFILE)
            if member_id is None:
                raise ProfileNotFound
            expected_tag = _parse_expected_etag(expected_etag)
            _, early_errors = validate_profile_patch(values, creating=False)
            if early_errors:
                raise ProfileValidation(early_errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROFILE, lock=True
                )
                if locked_member_id is None:
                    raise ProfileNotFound
                return _apply_upsert(
                    workspace_id,
                    values,
                    expected_tag,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=member_id,
                operation="catalog.profile.upsert",
                method="PATCH",
                route="/v1/profile",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": values, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProfileNotFound,
            ProfileValidation,
            ProfileSlugConflict,
            StaleProfile,
            ProfilePreconditionRequired,
            RateLimited,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise _database_failure(error.__cause__) from error
            raise Unavailable from error

    def upsert_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProfileSnapshot, bool]:
        try:
            expected_tag = _parse_expected_etag(expected_etag)
            _, early_errors = validate_profile_patch(values, creating=False)
            if early_errors:
                raise ProfileValidation(early_errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProfileNotFound
                return _apply_upsert(
                    workspace_id,
                    values,
                    expected_tag,
                    request_id,
                    actor_type="api_credential",
                    actor_id=credential_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="api_credential",
                caller_id=credential_id,
                operation="catalog.profile.upsert",
                method="PATCH",
                route="/v1/profile",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": values, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProfileNotFound,
            ProfileValidation,
            ProfileSlugConflict,
            StaleProfile,
            ProfilePreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
