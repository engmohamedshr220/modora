from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Count, Q

from apps.booking.application.authority import (
    BookingAuthority,
    BookingCredential,
    BookingNotFound,
    BookingSession,
    map_booking_dependencies,
)
from apps.booking.domain.daily_summary import (
    CHECK_IN_WINDOW,
    MAX_DAILY_APPOINTMENTS,
    SummaryCounts,
    compute_next_actions,
    day_range_utc,
)
from apps.booking.models import Appointment
from apps.catalog.models import ProfessionalProfile, ProviderSchedule
from apps.workspaces.application.permissions import scope_location_filter
from apps.workspaces.models import Workspace


def _localized_name(value) -> dict[str, str]:
    if isinstance(value, dict):
        return {
            "ar": str(value.get("ar") or ""),
            "en": str(value.get("en") or ""),
        }
    text = str(value or "")
    return {"ar": text, "en": text}


def _local_iso(dt: datetime, time_zone: str) -> str:
    try:
        tz = ZoneInfo(time_zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = UTC
    return dt.astimezone(tz).isoformat()


@dataclass(frozen=True)
class DailySummaryService:
    authority: BookingAuthority

    def get_summary(
        self,
        *,
        actor: BookingSession | BookingCredential,
        workspace_id: UUID,
        target_date: date | None = None,
        now: datetime | None = None,
    ) -> dict:
        with map_booking_dependencies():
            _, _, auth_scope = self.authority.authorize_scoped(
                actor, workspace_id, "appointments:read", write=False, lock=False
            )

            workspace = Workspace.objects.filter(id=workspace_id).only("id", "time_zone").first()
            if workspace is None:
                raise BookingNotFound()

            time_zone = workspace.time_zone or "UTC"
            current_time = (now or datetime.now(UTC)).astimezone(UTC)
            try:
                tz = ZoneInfo(time_zone)
            except (ZoneInfoNotFoundError, ValueError):
                tz = UTC
            resolved_date = target_date or current_time.astimezone(tz).date()
            range_start, range_end = day_range_utc(resolved_date, time_zone)

            day_qs = Appointment.objects.filter(
                scope_location_filter(auth_scope, prefix="location__"),
                workspace_id=workspace_id,
                starts_at__gte=range_start,
                starts_at__lt=range_end,
            )

            agg = day_qs.aggregate(
                requested=Count("id", filter=Q(status=Appointment.Status.REQUESTED)),
                confirmed=Count("id", filter=Q(status=Appointment.Status.CONFIRMED)),
                checked_in=Count("id", filter=Q(status=Appointment.Status.CHECKED_IN)),
                completed=Count("id", filter=Q(status=Appointment.Status.COMPLETED)),
                no_show=Count("id", filter=Q(status=Appointment.Status.NO_SHOW)),
                cancelled=Count("id", filter=Q(status=Appointment.Status.CANCELLED)),
                declined=Count("id", filter=Q(status=Appointment.Status.DECLINED)),
                expired=Count("id", filter=Q(status=Appointment.Status.EXPIRED)),
                check_in_due=Count(
                    "id",
                    filter=Q(
                        status=Appointment.Status.CONFIRMED,
                        starts_at__gte=current_time,
                        starts_at__lte=current_time + CHECK_IN_WINDOW,
                    ),
                ),
                no_show_candidates=Count(
                    "id",
                    filter=Q(
                        status=Appointment.Status.CONFIRMED,
                        ends_at__lte=current_time,
                    ),
                ),
            )

            counts = SummaryCounts(
                requested=agg["requested"] or 0,
                confirmed=agg["confirmed"] or 0,
                checked_in=agg["checked_in"] or 0,
                completed=agg["completed"] or 0,
                no_show=agg["no_show"] or 0,
                cancelled=agg["cancelled"] or 0,
                declined=agg["declined"] or 0,
                expired=agg["expired"] or 0,
            )

            profile = (
                ProfessionalProfile.objects.filter(workspace_id=workspace_id).only("status").first()
            )
            profile_published = bool(profile and profile.status == "published")
            has_availability = ProviderSchedule.objects.filter(workspace_id=workspace_id).exists()

            next_actions = compute_next_actions(
                counts=counts,
                check_in_due_count=agg["check_in_due"] or 0,
                no_show_candidate_count=agg["no_show_candidates"] or 0,
                profile_published=profile_published,
                has_availability=has_availability,
            )

            rows = list(
                day_qs.select_related("service", "provider", "location", "customer").order_by(
                    "starts_at", "id"
                )[:MAX_DAILY_APPOINTMENTS]
            )

        appointments = [
            {
                "id": str(row.id),
                "service_id": str(row.service_id),
                "service_name": _localized_name(getattr(row.service, "name", {})),
                "provider_id": str(row.provider_id),
                "provider_name": _localized_name(getattr(row.provider, "display_name", {})),
                "location_id": str(row.location_id),
                "location_name": _localized_name(getattr(row.location, "name", {})),
                "customer_id": str(row.customer_id) if row.customer_id else None,
                "customer_name": (
                    row.customer.full_name if row.customer_id else row.guest_full_name
                ),
                "starts_at": row.starts_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "ends_at": row.ends_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "local_starts_at": _local_iso(row.starts_at, row.time_zone or time_zone),
                "local_ends_at": _local_iso(row.ends_at, row.time_zone or time_zone),
                "time_zone": row.time_zone or time_zone,
                "status": row.status,
                "source": row.source,
                "version": row.version,
            }
            for row in rows
        ]

        return {
            "date": resolved_date.isoformat(),
            "time_zone": time_zone,
            "range_start_utc": range_start.isoformat().replace("+00:00", "Z"),
            "range_end_utc": range_end.isoformat().replace("+00:00", "Z"),
            "counts": counts.as_dict(),
            "next_actions": [action.as_dict() for action in next_actions],
            "appointments": appointments,
            "truncated": counts.total > MAX_DAILY_APPOINTMENTS,
        }
