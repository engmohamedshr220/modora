from datetime import UTC, timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.catalog.application.ports import (
    ProfileEntitlementRequired,
    ProfileNotFound,
    ProfileSnapshot,
    ProfileStateConflict,
    ProfileValidation,
    RateLimited,
    Unavailable,
)
from apps.catalog.application.profile import profile_snapshot
from apps.catalog.domain.publishing import validate_public_slug, validate_publishable
from apps.catalog.models import Location, ProfessionalProfile, Provider, ProviderAssignment, Service
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    lock_workspace,
    memberships_granting,
    owner_membership_for,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE
from apps.workspaces.domain.permissions import PUBLISH_PROFILE, READ_PROFILE


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def _published_profile(slug):
    normalized_slug = validate_public_slug(slug)
    if normalized_slug is None:
        return None
    return ProfessionalProfile.objects.filter(slug=normalized_slug, status="published").first()


def published_profile_workspace_id(slug):
    """Resolve a published slug without returning the private workspace record."""
    profile = _published_profile(slug)
    return profile.workspace_id if profile else None


def _assemble_offering(profile: ProfessionalProfile) -> dict:
    workspace_id = profile.workspace_id
    locations = list(
        Location.objects.filter(workspace_id=workspace_id, is_active=True, is_public=True).order_by(
            "created_at", "id"
        )
    )
    services = list(
        Service.objects.filter(workspace_id=workspace_id, is_active=True, is_public=True).order_by(
            "created_at", "id"
        )
    )
    loc_ids = {loc.pk for loc in locations}
    svc_ids = {svc.pk for svc in services}

    providers_qs = list(
        Provider.objects.filter(workspace_id=workspace_id, is_active=True).order_by(
            "created_at", "id"
        )
    )
    assignments = list(
        ProviderAssignment.objects.filter(
            workspace_id=workspace_id,
            provider_id__in=[p.pk for p in providers_qs],
            service_id__in=svc_ids,
            location_id__in=loc_ids,
        ).order_by("created_at", "id")
    )
    assignments_by_provider: dict = {}
    for assignment in assignments:
        assignments_by_provider.setdefault(assignment.provider_id, []).append(
            {
                "service_id": str(assignment.service_id),
                "location_id": str(assignment.location_id),
            }
        )

    return {
        "profile": {
            "id": str(profile.pk),
            "slug": profile.slug,
            "display_name": dict(profile.display_name or {}),
            "headline": dict(profile.headline or {}),
            "bio": dict(profile.bio or {}),
            "status": profile.status,
            "published_at": _iso_utc(profile.published_at) if profile.published_at else None,
            "updated_at": _iso_utc(profile.updated_at),
        },
        "locations": [
            {
                "id": str(loc.pk),
                "name": dict(loc.name or {}),
                "kind": loc.kind,
                "time_zone": loc.time_zone,
                "address": dict(loc.address) if loc.address is not None else None,
                "meeting_instructions": (
                    dict(loc.meeting_instructions) if loc.meeting_instructions is not None else None
                ),
            }
            for loc in locations
        ],
        "services": [
            {
                "id": str(svc.pk),
                "name": dict(svc.name or {}),
                "description": dict(svc.description or {}),
                "booking_model": svc.booking_model,
                "duration_minutes": svc.duration_minutes,
                "price_amount": f"{svc.price_amount:.2f}" if svc.price_amount is not None else None,
                "currency": svc.currency,
            }
            for svc in services
        ],
        "providers": [
            {
                "id": str(prov.pk),
                "display_name": dict(prov.display_name or {}),
                "assignments": assignments_by_provider[prov.pk],
            }
            for prov in providers_qs
            if prov.pk in assignments_by_provider
        ],
    }


def _emit_publishing_event(
    profile: ProfessionalProfile, *, event_type: str, request_id, actor_type, actor_id
):
    record_event(
        workspace_id=profile.workspace_id,
        event_type=event_type,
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
            "updated_at": _iso_utc(profile.updated_at),
        },
    )


def _publish_profile(workspace_id, request_id, *, actor_type, actor_id) -> ProfileSnapshot:
    try:
        require_module_access(workspace_id, PROFESSIONAL_PROFILE)
    except EntitlementRequired as err:
        raise ProfileEntitlementRequired from err
    except WorkspaceUnavailable as err:
        raise Unavailable(retry_after=err.retry_after) from err

    profile = (
        ProfessionalProfile.objects.select_for_update().filter(workspace_id=workspace_id).first()
    )
    if profile is None:
        raise ProfileNotFound
    if profile.status == "published":
        raise ProfileStateConflict

    active_public_locations = Location.objects.filter(
        workspace_id=workspace_id, is_active=True, is_public=True
    ).count()
    active_public_services = Service.objects.filter(
        workspace_id=workspace_id, is_active=True, is_public=True
    ).count()
    errors = validate_publishable(
        slug=profile.slug,
        display_name=profile.display_name,
        active_public_locations_count=active_public_locations,
        active_public_services_count=active_public_services,
    )
    if errors:
        raise ProfileValidation(errors)

    now = timezone.now()
    profile.status = "published"
    profile.published_at = now
    profile.version += 1
    profile.updated_at = max(now, profile.updated_at + timedelta(microseconds=1))
    profile.save(update_fields=["status", "published_at", "version", "updated_at"])
    _emit_publishing_event(
        profile,
        event_type="profile.published",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return profile_snapshot(profile)


def _unpublish_profile(workspace_id, request_id, *, actor_type, actor_id) -> ProfileSnapshot:
    profile = (
        ProfessionalProfile.objects.select_for_update().filter(workspace_id=workspace_id).first()
    )
    if profile is None:
        raise ProfileNotFound
    if profile.status == "draft":
        raise ProfileStateConflict

    now = timezone.now()
    profile.status = "draft"
    profile.published_at = None
    profile.version += 1
    profile.updated_at = max(now, profile.updated_at + timedelta(microseconds=1))
    profile.save(update_fields=["status", "published_at", "version", "updated_at"])
    _emit_publishing_event(
        profile,
        event_type="profile.unpublished",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return profile_snapshot(profile)


class PublishingService:
    def __init__(self, current_account_id, locked_account_id, admission, public_admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.public_admission = public_admission
        self.locks = locks

    def preview(self, token, workspace_id, source="local") -> dict:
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
            return _assemble_offering(profile)
        except (ProfileNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def preview_by_credential(self, workspace_id) -> dict:
        try:
            profile = ProfessionalProfile.objects.filter(workspace_id=workspace_id).first()
            if profile is None:
                raise ProfileNotFound
            return _assemble_offering(profile)
        except ProfileNotFound:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def public_profile(self, slug: str, source="local") -> dict:
        try:
            admission = self.public_admission.admit(source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            profile = _published_profile(slug)
            if profile is None:
                raise ProfileNotFound
            return _assemble_offering(profile)
        except (ProfileNotFound, RateLimited, Unavailable):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def publish(
        self, token, workspace_id, source, request_id, *, idempotency_key=None
    ) -> tuple[ProfileSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, PUBLISH_PROFILE)
            if member_id is None:
                raise ProfileNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, PUBLISH_PROFILE, lock=True
                )
                if locked_member_id is None:
                    raise ProfileNotFound
                return _publish_profile(
                    workspace_id,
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
                operation="catalog.profile.publish",
                method="POST",
                route="/v1/profile/publish",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProfileNotFound,
            ProfileValidation,
            ProfileEntitlementRequired,
            ProfileStateConflict,
            RateLimited,
            Unavailable,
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

    def publish_by_credential(
        self, credential_id, workspace_id, request_id, *, idempotency_key=None
    ) -> tuple[ProfileSnapshot, bool]:
        try:

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProfileNotFound
                return _publish_profile(
                    workspace_id,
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
                operation="catalog.profile.publish",
                method="POST",
                route="/v1/profile/publish",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProfileNotFound,
            ProfileValidation,
            ProfileEntitlementRequired,
            ProfileStateConflict,
            Unavailable,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def unpublish(
        self, token, workspace_id, source, request_id, *, idempotency_key=None
    ) -> tuple[ProfileSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, PUBLISH_PROFILE)
            if member_id is None:
                raise ProfileNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, PUBLISH_PROFILE, lock=True
                )
                if locked_member_id is None:
                    raise ProfileNotFound
                return _unpublish_profile(
                    workspace_id,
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
                operation="catalog.profile.unpublish",
                method="POST",
                route="/v1/profile/unpublish",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProfileNotFound,
            ProfileStateConflict,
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

    def unpublish_by_credential(
        self, credential_id, workspace_id, request_id, *, idempotency_key=None
    ) -> tuple[ProfileSnapshot, bool]:
        try:

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProfileNotFound
                return _unpublish_profile(
                    workspace_id,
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
                operation="catalog.profile.unpublish",
                method="POST",
                route="/v1/profile/unpublish",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProfileSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProfileNotFound,
            ProfileStateConflict,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
