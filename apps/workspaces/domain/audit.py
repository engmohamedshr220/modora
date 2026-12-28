WORKSPACE_CREATED = "workspace.created"
WORKSPACE_SETTINGS_UPDATED = "workspace.settings_updated"
MEMBERSHIP_INVITED = "membership.invited"
MEMBERSHIP_INVITATION_REVOKED = "membership.invitation_revoked"
MEMBERSHIP_ACCEPTED = "membership.accepted"
MEMBERSHIP_REVOKED = "membership.revoked"
MEMBERSHIP_SCOPE_UPDATED = "membership.scope_updated"
BRANCH_CREATED = "branch.created"
BRANCH_UPDATED = "branch.updated"
BRANCH_ARCHIVED = "branch.archived"
DEPARTMENT_CREATED = "department.created"
DEPARTMENT_UPDATED = "department.updated"
DEPARTMENT_ARCHIVED = "department.archived"
RESOURCE_CREATED = "resource.created"
RESOURCE_UPDATED = "resource.updated"
RESOURCE_ACTIVATED = "resource.activated"
RESOURCE_DEACTIVATED = "resource.deactivated"
RESOURCE_ARCHIVED = "resource.archived"
OCCURRENCE_CREATED = "occurrence.created"
OCCURRENCE_UPDATED = "occurrence.updated"
OCCURRENCE_CAPACITY_CHANGED = "occurrence.capacity_changed"
OCCURRENCE_CLOSED = "occurrence.closed"
OCCURRENCE_REOPENED = "occurrence.reopened"
OCCURRENCE_CANCELLED = "occurrence.cancelled"
CAPACITY_BOOKING_HELD = "capacity_booking.held"
CAPACITY_BOOKING_CONFIRMED = "capacity_booking.confirmed"
CAPACITY_BOOKING_CANCELLED = "capacity_booking.cancelled"
CAPACITY_BOOKING_EXPIRED = "capacity_booking.expired"
LEAD_CREATED = "lead.created"
LEAD_UPDATED = "lead.updated"
DEAL_CREATED = "deal.created"
DEAL_STAGE_CHANGED = "deal.stage_changed"
PIPELINE_UPDATED = "pipeline.updated"
BILLING_RECORD_CREATED = "billing_record.created"
BILLING_RECORD_UPDATED = "billing_record.updated"
BILLING_RECORD_ISSUED = "billing_record.issued"
BILLING_RECORD_VOIDED = "billing_record.voided"
BILLING_RECORD_SETTLED = "billing_record.settled"
PAYMENT_GATEWAY_CONFIGURED = "payment_gateway.configured"
PAYMENT_INITIATED = "payment.initiated"
PAYMENT_SUCCEEDED = "payment.succeeded"
PAYMENT_FAILED = "payment.failed"
PAYMENT_RECONCILED = "payment.reconciled"
PAYMENT_LATE_FLAGGED = "payment.late_flagged"
PAYMENT_REFUNDED = "payment.refunded"
MENU_ITEM_CREATED = "menu.item_created"
MENU_ITEM_UPDATED = "menu.item_updated"
MENU_ITEM_PUBLISHED = "menu.item_published"
MENU_ITEM_UNPUBLISHED = "menu.item_unpublished"
MENU_ITEM_ARCHIVED = "menu.item_archived"
ORDER_SUBMITTED = "order.submitted"
ORDER_CONFIRMED = "order.confirmed"
ORDER_PREPARING = "order.preparing"
ORDER_READY = "order.ready"
ORDER_COMPLETED = "order.completed"
ORDER_CANCELLED = "order.cancelled"
CASE_CREATED = "case.created"
CASE_UPDATED = "case.updated"
CASE_STATUS_CHANGED = "case.status_changed"
CASE_ARCHIVED = "case.archived"
CASE_PARTY_ADDED = "case_party.added"
CASE_PARTY_UPDATED = "case_party.updated"
CASE_PARTY_REMOVED = "case_party.removed"
CASE_DOCUMENT_UPLOADED = "case_document.uploaded"
CASE_DOCUMENT_UPDATED = "case_document.updated"
CASE_DOCUMENT_ARCHIVED = "case_document.archived"
CASE_DOCUMENT_ACCESS_GRANTED = "case_document.access_granted"
CASE_DOCUMENT_ACCESS_REVOKED = "case_document.access_revoked"
CASE_TASK_CREATED = "case_task.created"
CASE_TASK_UPDATED = "case_task.updated"
CASE_TASK_COMPLETED = "case_task.completed"
CASE_TASK_CANCELLED = "case_task.cancelled"
ASSIGNMENT_CHANGED = "assignment.changed"
ORG_ASSIGNMENT_AUDIT_ACTIONS = frozenset({ASSIGNMENT_CHANGED})
FREE_BUSY_GRANT_CREATED = "free_busy_grant.created"
FREE_BUSY_GRANT_ACCEPTED = "free_busy_grant.accepted"
FREE_BUSY_GRANT_REVOKED = "free_busy_grant.revoked"
APPOINTMENT_TRANSFERRED = "appointment.transferred"
WAITLIST_UPDATED = "waitlist.updated"
ORG_COORDINATION_AUDIT_ACTIONS = frozenset({APPOINTMENT_TRANSFERRED, WAITLIST_UPDATED})
FREE_BUSY_AUDIT_ACTIONS = frozenset(
    {
        FREE_BUSY_GRANT_CREATED,
        FREE_BUSY_GRANT_ACCEPTED,
        FREE_BUSY_GRANT_REVOKED,
    }
)
DEAL_PIPELINE_AUDIT_ACTIONS = frozenset({DEAL_CREATED, DEAL_STAGE_CHANGED, PIPELINE_UPDATED})
LEGAL_CASE_AUDIT_ACTIONS = frozenset(
    {
        CASE_CREATED,
        CASE_UPDATED,
        CASE_STATUS_CHANGED,
        CASE_ARCHIVED,
        CASE_PARTY_ADDED,
        CASE_PARTY_UPDATED,
        CASE_PARTY_REMOVED,
    }
)
LEGAL_DOCUMENT_AUDIT_ACTIONS = frozenset(
    {
        CASE_DOCUMENT_UPLOADED,
        CASE_DOCUMENT_UPDATED,
        CASE_DOCUMENT_ARCHIVED,
        CASE_DOCUMENT_ACCESS_GRANTED,
        CASE_DOCUMENT_ACCESS_REVOKED,
    }
)
LEGAL_TASK_AUDIT_ACTIONS = frozenset(
    {
        CASE_TASK_CREATED,
        CASE_TASK_UPDATED,
        CASE_TASK_COMPLETED,
        CASE_TASK_CANCELLED,
    }
)
LEGAL_AUDIT_ACTIONS = (
    LEGAL_CASE_AUDIT_ACTIONS | LEGAL_DOCUMENT_AUDIT_ACTIONS | LEGAL_TASK_AUDIT_ACTIONS
)
MENU_AUDIT_ACTIONS = frozenset(
    {
        MENU_ITEM_CREATED,
        MENU_ITEM_UPDATED,
        MENU_ITEM_PUBLISHED,
        MENU_ITEM_UNPUBLISHED,
        MENU_ITEM_ARCHIVED,
    }
)
ORDER_AUDIT_ACTIONS = frozenset(
    {
        ORDER_SUBMITTED,
        ORDER_CONFIRMED,
        ORDER_PREPARING,
        ORDER_READY,
        ORDER_COMPLETED,
        ORDER_CANCELLED,
    }
)
ORDERS_AUDIT_ACTIONS = MENU_AUDIT_ACTIONS | ORDER_AUDIT_ACTIONS
BILLING_AUDIT_ACTIONS = frozenset(
    {
        BILLING_RECORD_CREATED,
        BILLING_RECORD_UPDATED,
        BILLING_RECORD_ISSUED,
        BILLING_RECORD_VOIDED,
        BILLING_RECORD_SETTLED,
    }
)
PAYMENT_AUDIT_ACTIONS = frozenset(
    {
        PAYMENT_GATEWAY_CONFIGURED,
        PAYMENT_INITIATED,
        PAYMENT_SUCCEEDED,
        PAYMENT_FAILED,
        PAYMENT_RECONCILED,
        PAYMENT_LATE_FLAGGED,
        PAYMENT_REFUNDED,
    }
)
STAFF_AUDIT_ACTIONS = frozenset(
    {
        MEMBERSHIP_INVITED,
        MEMBERSHIP_INVITATION_REVOKED,
        MEMBERSHIP_ACCEPTED,
        MEMBERSHIP_REVOKED,
        MEMBERSHIP_SCOPE_UPDATED,
    }
)
ORG_AUDIT_ACTIONS = frozenset(
    {
        BRANCH_CREATED,
        BRANCH_UPDATED,
        BRANCH_ARCHIVED,
        DEPARTMENT_CREATED,
        DEPARTMENT_UPDATED,
        DEPARTMENT_ARCHIVED,
    }
)
RESOURCE_AUDIT_ACTIONS = frozenset(
    {
        RESOURCE_CREATED,
        RESOURCE_UPDATED,
        RESOURCE_ACTIVATED,
        RESOURCE_DEACTIVATED,
        RESOURCE_ARCHIVED,
    }
)
OCCURRENCE_AUDIT_ACTIONS = frozenset(
    {
        OCCURRENCE_CREATED,
        OCCURRENCE_UPDATED,
        OCCURRENCE_CAPACITY_CHANGED,
        OCCURRENCE_CLOSED,
        OCCURRENCE_REOPENED,
        OCCURRENCE_CANCELLED,
    }
)
CAPACITY_BOOKING_AUDIT_ACTIONS = frozenset(
    {
        CAPACITY_BOOKING_HELD,
        CAPACITY_BOOKING_CONFIRMED,
        CAPACITY_BOOKING_CANCELLED,
        CAPACITY_BOOKING_EXPIRED,
    }
)
LEAD_AUDIT_ACTIONS = frozenset({LEAD_CREATED, LEAD_UPDATED})
AUDITED_SETTINGS = frozenset({"currency", "default_locale", "time_zone"})


def normalize_changed_fields(changed_fields):
    try:
        fields = iter(changed_fields)
    except TypeError as error:
        raise ValueError("Invalid changed fields.") from error
    names = set()
    for field in fields:
        if not isinstance(field, str) or field not in AUDITED_SETTINGS:
            raise ValueError("Invalid changed fields.")
        names.add(field)
    if not names:
        raise ValueError("Invalid changed fields.")
    return sorted(names)
