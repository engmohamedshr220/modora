from dataclasses import dataclass
from datetime import UTC, datetime

FORBIDDEN_PII_KEYS = frozenset(
    {
        "email",
        "phone",
        "phone_number",
        "full_name",
        "first_name",
        "last_name",
        "customer_name",
        "customer_id",
        "provider_name",
        "address",
        "notes",
        "appointment_id",
    }
)


@dataclass(frozen=True)
class FunnelMilestones:
    workspace_created: datetime | None = None
    onboarding_confirmed: datetime | None = None
    profile_published: datetime | None = None
    first_appointment_created: datetime | None = None
    first_appointment_completed: datetime | None = None
    total_appointments: int = 0
    completed_appointments: int = 0


def _iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return value.isoformat().replace("+00:00", "Z")


def compute_duration_seconds(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    delta = int((end - start).total_seconds())
    return max(0, delta)


def build_onboarding_metrics_summary(
    workspace_id: str,
    milestones: FunnelMilestones,
) -> dict:
    """Return a deterministic, privacy-safe aggregate funnel summary (zero PII)."""
    summary = {
        "workspace_id": str(workspace_id),
        "milestones": {
            "workspace_created": _iso_utc(milestones.workspace_created),
            "onboarding_confirmed": _iso_utc(milestones.onboarding_confirmed),
            "profile_published": _iso_utc(milestones.profile_published),
            "first_appointment_created": _iso_utc(milestones.first_appointment_created),
            "first_appointment_completed": _iso_utc(milestones.first_appointment_completed),
        },
        "funnel_completed": {
            "workspace_created": milestones.workspace_created is not None,
            "onboarding_confirmed": milestones.onboarding_confirmed is not None,
            "profile_published": milestones.profile_published is not None,
            "first_appointment_created": milestones.first_appointment_created is not None,
            "first_appointment_completed": milestones.first_appointment_completed is not None,
        },
        "counts": {
            "total_appointments": max(0, int(milestones.total_appointments)),
            "completed_appointments": max(0, int(milestones.completed_appointments)),
        },
        "durations": {
            "time_to_first_completed_booking_seconds": compute_duration_seconds(
                milestones.workspace_created,
                milestones.first_appointment_completed,
            ),
            "time_to_first_appointment_created_seconds": compute_duration_seconds(
                milestones.workspace_created,
                milestones.first_appointment_created,
            ),
            "time_to_profile_published_seconds": compute_duration_seconds(
                milestones.workspace_created,
                milestones.profile_published,
            ),
        },
    }
    return summary
