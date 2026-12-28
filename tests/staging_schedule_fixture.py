"""Seed synthetic catalog records in the staging verifier's disposable database."""

from datetime import UTC, datetime, time, timedelta
from time import monotonic, sleep
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.booking.models import Appointment, BookingPolicy, CapacityBooking, Occurrence
from apps.catalog.models import (
    BookableResource,
    Location,
    ProfessionalProfile,
    Provider,
    ProviderAssignment,
    ProviderSchedule,
    Service,
)
from apps.customers.models import Customer, CustomerIdentityPolicy
from apps.identity.models import PlatformAccount
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import (
    grant_appointment_booking,
    grant_resource_management,
)
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE, SERVICE_CATALOG
from apps.workspaces.models import Membership, Workspace, WorkspaceAuditEntry, WorkspaceEntitlement


def create_account(email, password, now):
    user = get_user_model().objects.create_user(username=email, password=password)
    return PlatformAccount.objects.create(
        credential=user,
        email=email,
        canonical_email=email,
        verified_at=now,
        created_at=now,
        updated_at=now,
    )


def enable_public_booking(workspace, slug, *, guests, approval, now):
    for module, limit in ((PROFESSIONAL_PROFILE, None), (SERVICE_CATALOG, 25)):
        WorkspaceEntitlement.objects.create(
            workspace=workspace, module_code=module, is_enabled=True, unit_limit=limit
        )
    ProfessionalProfile.objects.create(
        workspace=workspace,
        slug=slug,
        display_name={"en": workspace.name, "ar": "عيادة المواعيد"},
        status="published",
        published_at=now,
        created_at=now,
        updated_at=now,
    )
    BookingPolicy.objects.create(
        workspace=workspace,
        public_booking_enabled=True,
        approval_required=approval,
        approval_timeout_minutes=45 if approval else None,
        public_change_cutoff_minutes=30,
        updated_at=now,
    )
    CustomerIdentityPolicy.objects.create(
        workspace=workspace,
        mode="reuse_existing",
        match_fields=["email", "phone"],
        allow_guest_booking=guests,
        created_at=now,
        updated_at=now,
    )


def seed(email, password, visitor_email, visitor_password):
    now = timezone.now()
    with transaction.atomic():
        account = create_account(email, password, now)
        workspace = Workspace.objects.create(
            owner=account,
            name="Schedule Test Clinic",
            default_locale="en",
            currency="EGP",
            time_zone="Africa/Cairo",
        )
        Membership.objects.create(workspace=workspace, user=account, role="owner", status="active")
        grant_appointment_booking(workspace.id)
        grant_resource_management(workspace.id)
        timestamps = {"created_at": now, "updated_at": now}
        provider = Provider.objects.create(
            workspace=workspace,
            display_name={"en": "Test Provider", "ar": "مقدم الخدمة"},
            **timestamps,
        )
        location = Location.objects.create(
            workspace=workspace,
            name={"en": "Test Location", "ar": "موقع الاختبار"},
            kind="virtual",
            time_zone="Africa/Cairo",
            **timestamps,
        )
        service = Service.objects.create(
            workspace=workspace,
            name={"en": "Consultation", "ar": "استشارة"},
            duration_minutes=30,
            currency="EGP",
            **timestamps,
        )
        ProviderAssignment.objects.create(
            workspace=workspace,
            provider=provider,
            location=location,
            service=service,
            created_at=now,
        )
        availability_provider = Provider.objects.create(
            workspace=workspace,
            display_name={"en": "Availability Provider", "ar": "مقدم خدمة التوافر"},
            **timestamps,
        )
        availability_location = Location.objects.create(
            workspace=workspace,
            name={"en": "Availability Location", "ar": "موقع التوافر"},
            kind="virtual",
            time_zone=location.time_zone,
            **timestamps,
        )
        room = BookableResource.objects.create(
            workspace=workspace,
            location=availability_location,
            name={"en": "Test Room", "ar": "غرفة الاختبار"},
            code="test-room",
            resource_type="room",
            status="active",
            **timestamps,
        )
        ProviderAssignment.objects.create(
            workspace=workspace,
            provider=availability_provider,
            location=availability_location,
            service=service,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace=workspace,
            provider=availability_provider,
            location=availability_location,
            weekly_hours=[{"weekday": 1, "start_minute": 540, "end_minute": 720}],
            updated_at=now,
        )
        customer = Customer.objects.create(
            workspace=workspace, full_name="Synthetic Appointment Customer", **timestamps
        )
        visitor = create_account(visitor_email, visitor_password, now)
        account_owner = create_account("account-clinic-owner@example.invalid", None, now)
        account_workspace = Workspace.objects.create(
            owner=account_owner,
            name="Account Test Clinic",
            default_locale="en",
            currency="EGP",
            time_zone=workspace.time_zone,
        )
        grant_appointment_booking(account_workspace.id)
        account_slug = "staging-account-clinic"
        enable_public_booking(account_workspace, account_slug, guests=False, approval=True, now=now)
        account_provider = Provider.objects.create(
            workspace=account_workspace,
            display_name=availability_provider.display_name,
            **timestamps,
        )
        account_location = Location.objects.create(
            workspace=account_workspace,
            name=availability_location.name,
            kind=availability_location.kind,
            time_zone=availability_location.time_zone,
            **timestamps,
        )
        account_service = Service.objects.create(
            workspace=account_workspace,
            name=service.name,
            duration_minutes=service.duration_minutes,
            currency=service.currency,
            **timestamps,
        )
        ProviderAssignment.objects.create(
            workspace=account_workspace,
            provider=account_provider,
            service=account_service,
            location=account_location,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace=account_workspace,
            provider=account_provider,
            location=account_location,
            weekly_hours=[{"weekday": 1, "start_minute": 540, "end_minute": 720}],
            updated_at=now,
        )
        Customer.objects.create(
            workspace=account_workspace,
            full_name="Existing public appointment contact",
            email=visitor.email,
            normalized_email=visitor.canonical_email,
            **timestamps,
        )

        guest_owner = create_account("guest-clinic-owner@example.invalid", None, now)
        guest_workspace = Workspace.objects.create(
            owner=guest_owner,
            name="Guest Test Clinic",
            default_locale="en",
            currency="EGP",
            time_zone=workspace.time_zone,
        )
        grant_appointment_booking(guest_workspace.id)
        guest_slug = "staging-guest-clinic"
        enable_public_booking(guest_workspace, guest_slug, guests=True, approval=False, now=now)
        guest_provider = Provider.objects.create(
            workspace=guest_workspace, display_name=availability_provider.display_name, **timestamps
        )
        guest_location = Location.objects.create(
            workspace=guest_workspace,
            name=availability_location.name,
            kind=availability_location.kind,
            time_zone=availability_location.time_zone,
            **timestamps,
        )
        guest_service = Service.objects.create(
            workspace=guest_workspace,
            name=service.name,
            duration_minutes=service.duration_minutes,
            currency=service.currency,
            **timestamps,
        )
        ProviderAssignment.objects.create(
            workspace=guest_workspace,
            provider=guest_provider,
            service=guest_service,
            location=guest_location,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace=guest_workspace,
            provider=guest_provider,
            location=guest_location,
            weekly_hours=[{"weekday": 1, "start_minute": 540, "end_minute": 720}],
            updated_at=now,
        )
    zone = ZoneInfo(availability_location.time_zone)
    today = now.astimezone(zone).date()
    monday = today + timedelta(days=(-today.weekday()) % 7 or 7)
    start = datetime.combine(monday, time(10), zone)
    end = start + timedelta(minutes=30)
    return {
        "workspace_id": str(workspace.id),
        "customer_id": str(customer.id),
        "provider_id": str(provider.id),
        "location_id": str(location.id),
        "service_id": str(service.id),
        "availability_provider_id": str(availability_provider.id),
        "availability_location_id": str(availability_location.id),
        "room_id": str(room.id),
        "availability_date": monday.isoformat(),
        "guest_profile_slug": guest_slug,
        "account_profile_slug": account_slug,
        "availability_slot": {
            "starts_at": start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "ends_at": end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "local_starts_at": start.isoformat(),
            "local_ends_at": end.isoformat(),
        },
    }


def verify_public_bookings():
    guest_workspace = ProfessionalProfile.objects.get(slug="staging-guest-clinic").workspace_id
    guest = Appointment.objects.get(workspace_id=guest_workspace, source="public")
    if (
        guest.status != Appointment.Status.CONFIRMED
        or guest.customer_id is not None
        or guest.booked_by_account_id is not None
        or not guest.guest_access_digest
        or Customer.objects.filter(workspace_id=guest_workspace).exists()
    ):
        raise ValueError("Guest reservation persistence differs from policy")

    account_workspace = ProfessionalProfile.objects.get(slug="staging-account-clinic").workspace_id
    request = Appointment.objects.get(workspace_id=account_workspace, source="public")
    if (
        request.status != Appointment.Status.REQUESTED
        or request.approval_expires_at is None
        or request.customer is None
        or request.booked_by_account_id is None
        or request.customer.booking_account_id != request.booked_by_account_id
        or request.customer.full_name != "Existing public appointment contact"
    ):
        raise ValueError("Verified public booking did not reuse the expected CRM contact")


def verify_scheduled_capacity_expiry():
    workspace = Workspace.objects.get(name="Schedule Test Clinic")
    customer = Customer.objects.get(workspace=workspace)
    location = Location.objects.get(workspace=workspace, name__en="Availability Location")
    now = timezone.now()
    with transaction.atomic():
        service = Service.objects.create(
            workspace=workspace,
            name={"en": "Synthetic training session"},
            booking_model="capacity",
            duration_minutes=60,
            currency="EGP",
            created_at=now,
            updated_at=now,
        )
        occurrence = Occurrence.objects.create(
            workspace=workspace,
            service_id=service.pk,
            location_id=location.pk,
            time_zone=location.time_zone,
            starts_at=now + timedelta(hours=1),
            ends_at=now + timedelta(hours=2),
            total_capacity=2,
            reserved_quantity=2,
            created_at=now,
            updated_at=now,
        )
        held_at = now - timedelta(minutes=5)
        hold = CapacityBooking.objects.create(
            workspace=workspace,
            occurrence=occurrence,
            customer_id=customer.pk,
            quantity=2,
            source=CapacityBooking.Source.DASHBOARD,
            hold_expires_at=now,
            created_at=held_at,
            updated_at=held_at,
        )
    deadline = monotonic() + 50
    while monotonic() < deadline:
        hold.refresh_from_db()
        if hold.status == CapacityBooking.Status.EXPIRED:
            occurrence.refresh_from_db()
            action = "capacity_booking.expired"
            if (
                occurrence.reserved_quantity != 0
                or Event.objects.filter(workspace=workspace, type=action).count() != 1
                or WorkspaceAuditEntry.objects.filter(workspace=workspace, action=action).count()
                != 1
            ):
                raise ValueError("Scheduled expiry did not restore seats and record one transition")
            return
        sleep(1)
    raise ValueError("Celery Beat did not expire the staged hold within 50 seconds")
