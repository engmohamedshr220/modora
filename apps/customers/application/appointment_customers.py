from apps.customers.application.customers import (
    _DEFAULT_ALLOW_GUEST,
    _create_customer_record,
    _effective_policy,
)
from apps.customers.application.ports import CustomerConflict
from apps.customers.domain.customers import normalize_email, normalize_full_name
from apps.customers.models import Customer, CustomerIdentityPolicy


def is_active_appointment_customer(workspace_id, customer_id):
    """Check an existing contact within an already authorized appointment workspace."""
    return Customer.objects.filter(
        workspace_id=workspace_id, pk=customer_id, is_active=True
    ).exists()


def allows_guest_appointments(workspace_id):
    configured = (
        CustomerIdentityPolicy.objects.filter(workspace_id=workspace_id)
        .values_list("allow_guest_booking", flat=True)
        .first()
    )
    return _DEFAULT_ALLOW_GUEST if configured is None else configured


def normalize_appointment_contact(full_name, email):
    try:
        normalized_name = normalize_full_name(full_name)
    except ValueError as error:
        raise ValueError("full_name") from error
    try:
        _, normalized_email = normalize_email(email)
    except ValueError as error:
        raise ValueError("email") from error
    return normalized_name, normalized_email


def resolve_booking_customer(workspace_id, account, full_name, request_id, appointment_id):
    """Resolve a verified account's CRM contact under the caller's workspace lock."""
    rows = Customer.objects.filter(workspace_id=workspace_id)
    linked = rows.filter(booking_account_id=account.id).first()
    if linked:
        if not linked.is_active:
            raise CustomerConflict
        return linked.pk

    mode, match_fields = _effective_policy(workspace_id)
    if mode == "reuse_existing" and "email" in match_fields:
        matches = list(rows.filter(normalized_email=account.canonical_email)[:2])
        if matches:
            if len(matches) != 1 or not matches[0].is_active or matches[0].booking_account_id:
                raise CustomerConflict
            customer_id = matches[0].pk
            rows.filter(pk=customer_id).update(booking_account_id=account.id)
            return customer_id

    snapshot = _create_customer_record(
        workspace_id,
        {
            "full_name": full_name,
            "email": account.email,
            "normalized_email": account.canonical_email,
        },
        request_id,
        actor_type="public",
        actor_id=appointment_id,
    )
    customer_id = snapshot.body["id"]
    rows.filter(pk=customer_id).update(booking_account_id=account.id)
    return customer_id
