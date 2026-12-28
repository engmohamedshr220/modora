from datetime import UTC, timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.application.ports import (
    RateLimited,
    ServiceEntitlementRequired,
    ServiceNotFound,
    ServicePage,
    ServicePlanLimitReached,
    ServicePreconditionRequired,
    ServiceSnapshot,
    ServiceValidation,
    StaleService,
    Unavailable,
)
from apps.catalog.domain.profile import format_etag, parse_etag
from apps.catalog.domain.services import validate_service_create, validate_service_patch
from apps.catalog.models import Service
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.entitlements import (
    require_module_access,
    require_module_capacity,
)
from apps.workspaces.application.permissions import (
    lock_workspace,
    memberships_granting,
    owner_membership_for,
)
from apps.workspaces.application.ports import (
    EntitlementRequired,
    PlanLimitReached,
)
from apps.workspaces.application.ports import (
    Unavailable as WorkspaceUnavailable,
)
from apps.workspaces.domain.entitlements import SERVICE_CATALOG
from apps.workspaces.domain.permissions import READ_SERVICES, WRITE_SERVICES
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("catalog.services.cursor")


def active_service_exists(workspace_id, service_id) -> bool:
    return Service.objects.filter(workspace_id=workspace_id, pk=service_id, is_active=True).exists()


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def _format_price(price_amount) -> str | None:
    return f"{price_amount:.2f}" if price_amount is not None else None


def _idempotency_payload(normalized: dict) -> dict:
    payload = dict(normalized)
    if "price_amount" in payload:
        payload["price_amount"] = _format_price(payload["price_amount"])
    return payload


def _count_active_services(workspace_id) -> int:
    return Service.objects.filter(workspace_id=workspace_id, is_active=True).count()


def service_body(service: Service) -> dict:
    return {
        "id": str(service.pk),
        "workspace_id": str(service.workspace_id),
        "name": dict(service.name or {}),
        "description": dict(service.description or {}),
        "booking_model": service.booking_model,
        "duration_minutes": service.duration_minutes,
        "price_amount": _format_price(service.price_amount),
        "currency": service.currency,
        "is_active": service.is_active,
        "is_public": service.is_public,
        "version": service.version,
        "created_at": _iso_utc(service.created_at),
        "updated_at": _iso_utc(service.updated_at),
    }


def service_snapshot(service: Service) -> ServiceSnapshot:
    return ServiceSnapshot(service_body(service), format_etag(service.version))


def _emit_service_event(service: Service, *, event_type: str, request_id, actor_type, actor_id):
    timestamp = _iso_utc(service.updated_at)
    record_event(
        workspace_id=service.workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=service.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "service",
            "id": str(service.pk),
            "booking_model": service.booking_model,
            "duration_minutes": service.duration_minutes,
            "price_amount": _format_price(service.price_amount),
            "currency": service.currency,
            "is_active": service.is_active,
            "is_public": service.is_public,
            "updated_at": timestamp,
        },
    )


def _parse_expected_version(expected_etag):
    if expected_etag is None:
        raise ServicePreconditionRequired
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise ServiceValidation([("if_match", "invalid")]) from err
    if parsed == "*":
        raise ServiceValidation([("if_match", "invalid")])
    return parsed


def _list_services_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> ServicePage:
    qs = Service.objects.filter(workspace_id=workspace_id)
    if "booking_model" in filters:
        qs = qs.filter(booking_model=filters["booking_model"])
    if "is_active" in filters:
        qs = qs.filter(is_active=filters["is_active"])
    if "is_public" in filters:
        qs = qs.filter(is_public=filters["is_public"])

    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
        except ValueError as err:
            raise ServiceValidation([("cursor", "invalid")]) from err
        if direction == "next":
            qs = qs.filter(
                Q(created_at__gt=anchor_created_at)
                | Q(created_at=anchor_created_at, id__gt=anchor_id)
            ).order_by("created_at", "id")
        else:
            qs = qs.filter(
                Q(created_at__lt=anchor_created_at)
                | Q(created_at=anchor_created_at, id__lt=anchor_id)
            ).order_by("-created_at", "-id")
    else:
        qs = qs.order_by("created_at", "id")

    rows = list(qs[: limit + 1])
    has_more = len(rows) > limit
    if has_more:
        rows = rows[:limit]
    if direction == "previous":
        rows.reverse()

    if not rows:
        return ServicePage(results=(), next=None, previous=None)

    first = rows[0]
    last = rows[-1]

    if direction == "previous":
        has_next = True
        has_previous = has_more
    else:
        has_next = has_more
        has_previous = direction == "next"

    next_cursor = (
        _CURSOR_CODEC.encode(workspace_id, "next", last.created_at, last.pk) if has_next else None
    )
    prev_cursor = (
        _CURSOR_CODEC.encode(workspace_id, "previous", first.created_at, first.pk)
        if has_previous
        else None
    )
    return ServicePage(
        results=tuple(service_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _enforce_capacity(workspace_id):
    try:
        require_module_capacity(
            workspace_id,
            SERVICE_CATALOG,
            requested_units=1,
            count_usage=_count_active_services,
        )
    except EntitlementRequired as err:
        raise ServiceEntitlementRequired from err
    except PlanLimitReached as err:
        raise ServicePlanLimitReached from err
    except WorkspaceUnavailable as err:
        raise Unavailable(retry_after=err.retry_after) from err


def _enforce_access(workspace_id):
    try:
        require_module_access(workspace_id, SERVICE_CATALOG)
    except EntitlementRequired as err:
        raise ServiceEntitlementRequired from err
    except WorkspaceUnavailable as err:
        raise Unavailable(retry_after=err.retry_after) from err


def _create_service_record(
    workspace_id, normalized: dict, request_id, *, actor_type, actor_id
) -> ServiceSnapshot:
    is_active = normalized.get("is_active", True)
    if is_active:
        _enforce_capacity(workspace_id)
    else:
        _enforce_access(workspace_id)
    now = timezone.now()
    service = Service.objects.create(
        workspace_id=workspace_id,
        name=normalized["name"],
        description=normalized.get("description", {}),
        booking_model=normalized.get("booking_model", "appointment"),
        duration_minutes=normalized["duration_minutes"],
        price_amount=normalized.get("price_amount"),
        currency=normalized["currency"],
        is_active=is_active,
        is_public=normalized.get("is_public", True),
        version=1,
        created_at=now,
        updated_at=now,
    )
    _emit_service_event(
        service,
        event_type="service.created",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return service_snapshot(service)


def _update_service_record(
    workspace_id,
    service_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type,
    actor_id,
) -> ServiceSnapshot:
    service = (
        Service.objects.select_for_update().filter(pk=service_id, workspace_id=workspace_id).first()
    )
    if service is None:
        raise ServiceNotFound
    if service.version != expected_version:
        raise StaleService

    changes = {
        field: value for field, value in normalized.items() if getattr(service, field) != value
    }
    if changes:
        if changes.get("is_active") is True and not service.is_active:
            _enforce_capacity(workspace_id)
        for field, value in changes.items():
            setattr(service, field, value)
        service.version += 1
        service.updated_at = max(timezone.now(), service.updated_at + timedelta(microseconds=1))
        service.save(update_fields=[*changes, "version", "updated_at"])
        _emit_service_event(
            service,
            event_type="service.updated",
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return service_snapshot(service)


class CatalogServiceService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def list(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> ServicePage:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_SERVICES).exists():
                raise ServiceNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_services_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except (ServiceNotFound, ServiceValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> ServicePage:
        try:
            return _list_services_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except ServiceValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def read(self, token, workspace_id, service_id, source="local") -> ServiceSnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_SERVICES).exists():
                raise ServiceNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            service = Service.objects.filter(pk=service_id, workspace_id=workspace_id).first()
            if service is None:
                raise ServiceNotFound
            return service_snapshot(service)
        except (ServiceNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_by_credential(self, workspace_id, service_id) -> ServiceSnapshot:
        try:
            service = Service.objects.filter(pk=service_id, workspace_id=workspace_id).first()
            if service is None:
                raise ServiceNotFound
            return service_snapshot(service)
        except ServiceNotFound:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def create(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ServiceSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_SERVICES)
            if member_id is None:
                raise ServiceNotFound
            normalized, errors = validate_service_create(values)
            if errors:
                raise ServiceValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_SERVICES, lock=True
                )
                if locked_member_id is None:
                    raise ServiceNotFound
                return _create_service_record(
                    workspace_id,
                    normalized,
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
                operation="catalog.services.create",
                method="POST",
                route="/v1/services",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _idempotency_payload(normalized)},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ServiceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ServiceNotFound,
            ServiceValidation,
            ServiceEntitlementRequired,
            ServicePlanLimitReached,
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

    def create_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ServiceSnapshot, bool]:
        try:
            normalized, errors = validate_service_create(values)
            if errors:
                raise ServiceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ServiceNotFound
                return _create_service_record(
                    workspace_id,
                    normalized,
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
                operation="catalog.services.create",
                method="POST",
                route="/v1/services",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _idempotency_payload(normalized)},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ServiceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ServiceNotFound,
            ServiceValidation,
            ServiceEntitlementRequired,
            ServicePlanLimitReached,
            Unavailable,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def update(
        self,
        token,
        workspace_id,
        service_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ServiceSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_SERVICES)
            if member_id is None:
                raise ServiceNotFound
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_service_patch(values)
            if errors:
                raise ServiceValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_SERVICES, lock=True
                )
                if locked_member_id is None:
                    raise ServiceNotFound
                return _update_service_record(
                    workspace_id,
                    service_id,
                    normalized,
                    expected_version,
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
                operation="catalog.services.update",
                method="PATCH",
                route=f"/v1/services/{service_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _idempotency_payload(normalized), "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ServiceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ServiceNotFound,
            ServiceValidation,
            StaleService,
            ServicePreconditionRequired,
            ServiceEntitlementRequired,
            ServicePlanLimitReached,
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

    def update_by_credential(
        self,
        credential_id,
        workspace_id,
        service_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ServiceSnapshot, bool]:
        try:
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_service_patch(values)
            if errors:
                raise ServiceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ServiceNotFound
                return _update_service_record(
                    workspace_id,
                    service_id,
                    normalized,
                    expected_version,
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
                operation="catalog.services.update",
                method="PATCH",
                route=f"/v1/services/{service_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _idempotency_payload(normalized), "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ServiceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ServiceNotFound,
            ServiceValidation,
            StaleService,
            ServicePreconditionRequired,
            ServiceEntitlementRequired,
            ServicePlanLimitReached,
            Unavailable,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
