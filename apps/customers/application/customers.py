from datetime import UTC, timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.customers.application.ports import (
    CustomerConflict,
    CustomerNotFound,
    CustomerPage,
    CustomerPolicySnapshot,
    CustomerPreconditionRequired,
    CustomerSnapshot,
    CustomerValidation,
    RateLimited,
    StaleCustomer,
    Unavailable,
)
from apps.customers.domain.customers import (
    format_etag,
    parse_etag,
    validate_customer_create,
    validate_customer_patch,
    validate_policy_patch,
)
from apps.customers.models import Customer, CustomerIdentityPolicy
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
from apps.workspaces.domain.permissions import READ_CUSTOMERS, WRITE_CUSTOMERS
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("customers.cursor")
_DEFAULT_MODE = "reuse_existing"
_DEFAULT_MATCH_FIELDS = ["email", "phone"]
_DEFAULT_ALLOW_GUEST = False


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def policy_body(workspace_id, policy: CustomerIdentityPolicy | None) -> dict:
    if policy is None:
        return {
            "id": None,
            "workspace_id": str(workspace_id),
            "mode": _DEFAULT_MODE,
            "match_fields": list(_DEFAULT_MATCH_FIELDS),
            "allow_guest_booking": _DEFAULT_ALLOW_GUEST,
            "version": 0,
            "created_at": None,
            "updated_at": None,
        }
    return {
        "id": str(policy.pk),
        "workspace_id": str(policy.workspace_id),
        "mode": policy.mode,
        "match_fields": list(policy.match_fields or []),
        "allow_guest_booking": policy.allow_guest_booking,
        "version": policy.version,
        "created_at": _iso_utc(policy.created_at),
        "updated_at": _iso_utc(policy.updated_at),
    }


def policy_snapshot(workspace_id, policy: CustomerIdentityPolicy | None) -> CustomerPolicySnapshot:
    version = policy.version if policy is not None else 0
    return CustomerPolicySnapshot(policy_body(workspace_id, policy), format_etag(version))


def customer_body(customer: Customer) -> dict:
    return {
        "id": str(customer.pk),
        "workspace_id": str(customer.workspace_id),
        "full_name": customer.full_name,
        "email": customer.email,
        "phone": customer.phone,
        "preferred_locale": customer.preferred_locale,
        "notes": customer.notes,
        "is_active": customer.is_active,
        "version": customer.version,
        "created_at": _iso_utc(customer.created_at),
        "updated_at": _iso_utc(customer.updated_at),
    }


def customer_snapshot(customer: Customer) -> CustomerSnapshot:
    return CustomerSnapshot(customer_body(customer), format_etag(customer.version))


def _emit_policy_updated(policy: CustomerIdentityPolicy, *, request_id, actor_type, actor_id):
    record_event(
        workspace_id=policy.workspace_id,
        event_type="customer_policy.updated",
        version=1,
        occurred_at=policy.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "customer_identity_policy",
            "id": str(policy.pk),
            "mode": policy.mode,
            "allow_guest_booking": policy.allow_guest_booking,
            "updated_at": _iso_utc(policy.updated_at),
        },
    )


def _emit_customer_event(customer: Customer, *, event_type: str, request_id, actor_type, actor_id):
    # Strictly exclude PII (full_name, email, phone, notes) from event payloads.
    record_event(
        workspace_id=customer.workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=customer.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "customer",
            "id": str(customer.pk),
            "is_active": customer.is_active,
            "updated_at": _iso_utc(customer.updated_at),
        },
    )


def _parse_optional_etag(expected_etag):
    if expected_etag is None:
        return None
    try:
        return parse_etag(expected_etag)
    except ValueError as err:
        raise CustomerValidation([("if_match", "invalid")]) from err


def _parse_required_version(expected_etag):
    if expected_etag is None:
        raise CustomerPreconditionRequired
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise CustomerValidation([("if_match", "invalid")]) from err
    if parsed == "*" or parsed == 0:
        raise CustomerValidation([("if_match", "invalid")])
    return parsed


def _has_duplicate_contacts(workspace_id, match_fields: list[str]) -> bool:
    if (
        "email" in match_fields
        and Customer.objects.filter(workspace_id=workspace_id, normalized_email__isnull=False)
        .values("normalized_email")
        .annotate(cnt=Count("id"))
        .filter(cnt__gt=1)
        .exists()
    ):
        return True
    return bool(
        "phone" in match_fields
        and Customer.objects.filter(workspace_id=workspace_id, normalized_phone__isnull=False)
        .values("normalized_phone")
        .annotate(cnt=Count("id"))
        .filter(cnt__gt=1)
        .exists()
    )


def _effective_policy(workspace_id) -> tuple[str, list[str]]:
    policy = CustomerIdentityPolicy.objects.filter(workspace_id=workspace_id).first()
    if policy is None:
        return _DEFAULT_MODE, list(_DEFAULT_MATCH_FIELDS)
    return policy.mode, list(policy.match_fields or [])


def _enforce_identity_uniqueness(
    workspace_id,
    *,
    normalized_email: str | None,
    normalized_phone: str | None,
    exclude_id=None,
):
    mode, match_fields = _effective_policy(workspace_id)
    if mode != "reuse_existing":
        return
    base = Customer.objects.filter(workspace_id=workspace_id)
    if exclude_id is not None:
        base = base.exclude(pk=exclude_id)
    if (
        "email" in match_fields
        and normalized_email is not None
        and base.filter(normalized_email=normalized_email).exists()
    ):
        raise CustomerConflict
    if (
        "phone" in match_fields
        and normalized_phone is not None
        and base.filter(normalized_phone=normalized_phone).exists()
    ):
        raise CustomerConflict


def _apply_policy_patch(
    workspace_id,
    values: dict,
    expected_tag,
    request_id,
    *,
    actor_type,
    actor_id,
) -> CustomerPolicySnapshot:
    policy = (
        CustomerIdentityPolicy.objects.select_for_update().filter(workspace_id=workspace_id).first()
    )
    if policy is None:
        if expected_tag not in (None, "*", 0):
            raise StaleCustomer
        normalized, errors = validate_policy_patch(
            values, current_mode=_DEFAULT_MODE, current_match_fields=_DEFAULT_MATCH_FIELDS
        )
        if errors:
            raise CustomerValidation(errors)
        next_mode = normalized.get("mode", _DEFAULT_MODE)
        next_fields = normalized.get("match_fields", list(_DEFAULT_MATCH_FIELDS))
        if next_mode == "reuse_existing" and _has_duplicate_contacts(workspace_id, next_fields):
            raise CustomerConflict
        now = timezone.now()
        policy = CustomerIdentityPolicy.objects.create(
            workspace_id=workspace_id,
            mode=next_mode,
            match_fields=next_fields,
            allow_guest_booking=normalized.get("allow_guest_booking", _DEFAULT_ALLOW_GUEST),
            version=1,
            created_at=now,
            updated_at=now,
        )
        _emit_policy_updated(
            policy, request_id=request_id, actor_type=actor_type, actor_id=actor_id
        )
        return policy_snapshot(workspace_id, policy)

    if expected_tag is None:
        raise CustomerPreconditionRequired
    if expected_tag != "*" and expected_tag != policy.version:
        raise StaleCustomer

    normalized, errors = validate_policy_patch(
        values, current_mode=policy.mode, current_match_fields=list(policy.match_fields or [])
    )
    if errors:
        raise CustomerValidation(errors)

    changes = {
        field: value for field, value in normalized.items() if getattr(policy, field) != value
    }
    if changes:
        next_mode = changes.get("mode", policy.mode)
        next_fields = changes.get("match_fields", list(policy.match_fields or []))
        if next_mode == "reuse_existing" and _has_duplicate_contacts(workspace_id, next_fields):
            raise CustomerConflict
        for field, value in changes.items():
            setattr(policy, field, value)
        policy.version += 1
        policy.updated_at = max(timezone.now(), policy.updated_at + timedelta(microseconds=1))
        policy.save(update_fields=[*changes, "version", "updated_at"])
        _emit_policy_updated(
            policy, request_id=request_id, actor_type=actor_type, actor_id=actor_id
        )
    return policy_snapshot(workspace_id, policy)


def _list_customers_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> CustomerPage:
    qs = Customer.objects.filter(workspace_id=workspace_id)
    if "is_active" in filters:
        qs = qs.filter(is_active=filters["is_active"])
    if "email" in filters:
        qs = qs.filter(normalized_email=filters["email"])
    if "phone" in filters:
        qs = qs.filter(normalized_phone=filters["phone"])
    if "q" in filters:
        q = filters["q"]
        qs = qs.filter(
            Q(full_name__icontains=q)
            | Q(normalized_email__icontains=q)
            | Q(normalized_phone__icontains=q)
        )

    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
        except ValueError as err:
            raise CustomerValidation([("cursor", "invalid")]) from err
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
        return CustomerPage(results=(), next=None, previous=None)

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
    return CustomerPage(
        results=tuple(customer_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _create_customer_record(
    workspace_id, normalized: dict, request_id, *, actor_type, actor_id
) -> CustomerSnapshot:
    _enforce_identity_uniqueness(
        workspace_id,
        normalized_email=normalized.get("normalized_email"),
        normalized_phone=normalized.get("normalized_phone"),
    )
    now = timezone.now()
    customer = Customer.objects.create(
        workspace_id=workspace_id,
        full_name=normalized["full_name"],
        email=normalized.get("email"),
        normalized_email=normalized.get("normalized_email"),
        phone=normalized.get("phone"),
        normalized_phone=normalized.get("normalized_phone"),
        preferred_locale=normalized.get("preferred_locale"),
        notes=normalized.get("notes", ""),
        is_active=normalized.get("is_active", True),
        version=1,
        created_at=now,
        updated_at=now,
    )
    _emit_customer_event(
        customer,
        event_type="customer.created",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return customer_snapshot(customer)


def _update_customer_record(
    workspace_id,
    customer_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type,
    actor_id,
) -> CustomerSnapshot:
    customer = (
        Customer.objects.select_for_update()
        .filter(pk=customer_id, workspace_id=workspace_id)
        .first()
    )
    if customer is None:
        raise CustomerNotFound
    if customer.version != expected_version:
        raise StaleCustomer

    changes = {
        field: value for field, value in normalized.items() if getattr(customer, field) != value
    }
    if changes:
        next_email = changes.get("normalized_email", customer.normalized_email)
        next_phone = changes.get("normalized_phone", customer.normalized_phone)
        if "normalized_email" in changes or "normalized_phone" in changes:
            _enforce_identity_uniqueness(
                workspace_id,
                normalized_email=next_email if "normalized_email" in changes else None,
                normalized_phone=next_phone if "normalized_phone" in changes else None,
                exclude_id=customer.pk,
            )
        for field, value in changes.items():
            setattr(customer, field, value)
        customer.version += 1
        customer.updated_at = max(timezone.now(), customer.updated_at + timedelta(microseconds=1))
        customer.save(update_fields=[*changes, "version", "updated_at"])
        _emit_customer_event(
            customer,
            event_type="customer.updated",
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return customer_snapshot(customer)


class CustomerService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def read_policy(self, token, workspace_id, source="local") -> CustomerPolicySnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_CUSTOMERS).exists():
                raise CustomerNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            policy = CustomerIdentityPolicy.objects.filter(workspace_id=workspace_id).first()
            return policy_snapshot(workspace_id, policy)
        except (CustomerNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_policy_by_credential(self, workspace_id) -> CustomerPolicySnapshot:
        try:
            policy = CustomerIdentityPolicy.objects.filter(workspace_id=workspace_id).first()
            return policy_snapshot(workspace_id, policy)
        except DatabaseError as error:
            raise _database_failure(error) from error

    def update_policy(
        self,
        token,
        workspace_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[CustomerPolicySnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_CUSTOMERS)
            if member_id is None:
                raise CustomerNotFound
            expected_tag = _parse_optional_etag(expected_etag)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_CUSTOMERS, lock=True
                )
                if locked_member_id is None:
                    raise CustomerNotFound
                return _apply_policy_patch(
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
                operation="customers.policy.update",
                method="PATCH",
                route="/v1/customer_identity_policy",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": values, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerPolicySnapshot(
                outcome.body["body"], outcome.body["etag"]
            ), outcome.replayed
        except (
            AuthenticationRequired,
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
            StaleCustomer,
            CustomerPreconditionRequired,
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

    def update_policy_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[CustomerPolicySnapshot, bool]:
        try:
            expected_tag = _parse_optional_etag(expected_etag)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise CustomerNotFound
                return _apply_policy_patch(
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
                operation="customers.policy.update",
                method="PATCH",
                route="/v1/customer_identity_policy",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": values, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerPolicySnapshot(
                outcome.body["body"], outcome.body["etag"]
            ), outcome.replayed
        except (
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
            StaleCustomer,
            CustomerPreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def list(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> CustomerPage:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_CUSTOMERS).exists():
                raise CustomerNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_customers_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except (CustomerNotFound, CustomerValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> CustomerPage:
        try:
            return _list_customers_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except CustomerValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def read(self, token, workspace_id, customer_id, source="local") -> CustomerSnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_CUSTOMERS).exists():
                raise CustomerNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            customer = Customer.objects.filter(pk=customer_id, workspace_id=workspace_id).first()
            if customer is None:
                raise CustomerNotFound
            return customer_snapshot(customer)
        except (CustomerNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_by_credential(self, workspace_id, customer_id) -> CustomerSnapshot:
        try:
            customer = Customer.objects.filter(pk=customer_id, workspace_id=workspace_id).first()
            if customer is None:
                raise CustomerNotFound
            return customer_snapshot(customer)
        except CustomerNotFound:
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
    ) -> tuple[CustomerSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_CUSTOMERS)
            if member_id is None:
                raise CustomerNotFound
            normalized, errors = validate_customer_create(values)
            if errors:
                raise CustomerValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_CUSTOMERS, lock=True
                )
                if locked_member_id is None:
                    raise CustomerNotFound
                return _create_customer_record(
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
                operation="customers.create",
                method="POST",
                route="/v1/customers",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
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

    def create_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[CustomerSnapshot, bool]:
        try:
            normalized, errors = validate_customer_create(values)
            if errors:
                raise CustomerValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise CustomerNotFound
                return _create_customer_record(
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
                operation="customers.create",
                method="POST",
                route="/v1/customers",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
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
        customer_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[CustomerSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_CUSTOMERS)
            if member_id is None:
                raise CustomerNotFound
            expected_version = _parse_required_version(expected_etag)
            normalized, errors = validate_customer_patch(values)
            if errors:
                raise CustomerValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_CUSTOMERS, lock=True
                )
                if locked_member_id is None:
                    raise CustomerNotFound
                return _update_customer_record(
                    workspace_id,
                    customer_id,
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
                operation="customers.update",
                method="PATCH",
                route=f"/v1/customers/{customer_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
            StaleCustomer,
            CustomerPreconditionRequired,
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

    def update_by_credential(
        self,
        credential_id,
        workspace_id,
        customer_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[CustomerSnapshot, bool]:
        try:
            expected_version = _parse_required_version(expected_etag)
            normalized, errors = validate_customer_patch(values)
            if errors:
                raise CustomerValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise CustomerNotFound
                return _update_customer_record(
                    workspace_id,
                    customer_id,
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
                operation="customers.update",
                method="PATCH",
                route=f"/v1/customers/{customer_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return CustomerSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            CustomerNotFound,
            CustomerValidation,
            CustomerConflict,
            StaleCustomer,
            CustomerPreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
