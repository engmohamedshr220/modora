"""Application service for coordinated multi-location provider schedules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.coordination import (
    day_has_conflict,
    local_day_utc_windows,
    merge_half_open_intervals,
    validate_coordination_range,
)
from apps.booking.models import Appointment
from apps.catalog.application.providers import shared_provider_context
from apps.catalog.application.schedule_exceptions import authorized_provider_location_schedules
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import READ_APPOINTMENTS


class CoordinationValidation(Exception):
    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


@dataclass(frozen=True)
class ScheduleCoordinationQuery:
    provider_id: UUID
    start_date: date
    end_date: date
    location_id: UUID | None = None


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ScheduleCoordinationService:
    def __init__(self, authority, clock=None):
        self.authority = authority
        self.clock = clock or timezone.now

    @map_booking_dependencies()
    def read(self, actor, workspace_id: UUID, query: ScheduleCoordinationQuery) -> dict:
        try:
            start_date, end_date = validate_coordination_range(query.start_date, query.end_date)
        except ValueError as error:
            raise CoordinationValidation("date_range") from error

        _, _, scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)

        resolved = authorized_provider_location_schedules(
            workspace_id,
            query.provider_id,
            start_date,
            end_date,
            scope=scope,
            location_id=query.location_id,
        )
        if resolved is None:
            raise BookingNotFound
        provider, location_entries = resolved

        if location_entries:
            env_starts = []
            env_ends = []
            for entry in location_entries:
                zone = ZoneInfo(entry["location"].time_zone)
                env_starts.append(
                    datetime.combine(start_date, time(0, 0), tzinfo=zone).astimezone(UTC)
                )
                env_ends.append(
                    datetime.combine(
                        end_date + timedelta(days=1), time(0, 0), tzinfo=zone
                    ).astimezone(UTC)
                )
            env_start = min(env_starts) - timedelta(days=1)
            env_end = max(env_ends) + timedelta(days=1)
        else:
            env_start = datetime.combine(start_date, time(0, 0), tzinfo=UTC)
            env_end = datetime.combine(end_date + timedelta(days=1), time(0, 0), tzinfo=UTC)

        now = self.clock()
        active_status_q = Q(
            status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN)
        ) | Q(status=Appointment.Status.REQUESTED, approval_expires_at__gt=now)

        authorized_loc_ids = [entry["location"].pk for entry in location_entries]
        authorized_appts = (
            list(
                Appointment.objects.filter(
                    active_status_q,
                    workspace_id=workspace_id,
                    provider_id=query.provider_id,
                    location_id__in=authorized_loc_ids,
                    occupied_start__lt=env_end,
                    occupied_end__gt=env_start,
                ).order_by("starts_at", "id")
            )
            if authorized_loc_ids
            else []
        )
        authorized_appt_ids = [appt.pk for appt in authorized_appts]
        appts_by_loc: dict[UUID, list[Appointment]] = {}
        for appt in authorized_appts:
            appts_by_loc.setdefault(appt.location_id, []).append(appt)

        # Fetch ONLY (occupied_start, occupied_end) for commitments outside authorized locations.
        _, shared_ids = shared_provider_context(workspace_id, query.provider_id)
        opaque_raw = list(
            Appointment.objects.filter(
                active_status_q,
                provider_id__in=shared_ids,
                occupied_start__lt=env_end,
                occupied_end__gt=env_start,
            )
            .exclude(pk__in=authorized_appt_ids)
            .values_list("occupied_start", "occupied_end")
        )
        opaque_merged = merge_half_open_intervals(opaque_raw)

        locations_payload = []
        for entry in location_entries:
            loc = entry["location"]
            zone = ZoneInfo(loc.time_zone)
            loc_appts = appts_by_loc.get(loc.pk, [])
            other_loc_intervals = [
                (appt.occupied_start, appt.occupied_end)
                for other_loc_id, items in appts_by_loc.items()
                if other_loc_id != loc.pk
                for appt in items
            ]
            external_for_loc = [*opaque_merged, *other_loc_intervals]

            days_payload = []
            for day in entry["days"]:
                day_windows = local_day_utc_windows(
                    day["local_date"], day["effective_hours"], loc.time_zone
                )
                days_payload.append(
                    {
                        "local_date": day["local_date"].isoformat(),
                        "effective_hours": day["effective_hours"],
                        "has_conflict": day_has_conflict(day_windows, external_for_loc),
                    }
                )

            appts_payload = [
                {
                    "id": str(appt.pk),
                    "service_id": str(appt.service_id),
                    "status": appt.status,
                    "starts_at": _utc_iso(appt.starts_at),
                    "ends_at": _utc_iso(appt.ends_at),
                    "occupied_start": _utc_iso(appt.occupied_start),
                    "occupied_end": _utc_iso(appt.occupied_end),
                    "local_starts_at": appt.starts_at.astimezone(zone).isoformat(),
                    "local_ends_at": appt.ends_at.astimezone(zone).isoformat(),
                }
                for appt in loc_appts
            ]

            locations_payload.append(
                {
                    "location_id": str(loc.pk),
                    "location_name": dict(loc.name or {}),
                    "branch_id": str(loc.branch_id) if loc.branch_id else None,
                    "department_id": str(loc.department_id) if loc.department_id else None,
                    "time_zone": loc.time_zone,
                    "days": days_payload,
                    "appointments": appts_payload,
                }
            )

        return {
            "provider_id": str(provider["id"]),
            "provider_display_name": dict(provider["display_name"] or {}),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "locations": locations_payload,
            "opaque_busy_intervals": [
                {
                    "occupied_start": _utc_iso(s),
                    "occupied_end": _utc_iso(e),
                    "reason": "unavailable",
                }
                for s, e in opaque_merged
            ],
        }
