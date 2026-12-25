from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.catalog.application.schedules import (
    ScheduleNotFound,
    ScheduleValidation,
    map_schedule_dependencies,
    require_version,
    weekly_schedule_context,
)
from apps.catalog.domain.schedule_exceptions import effective_hours, normalize_date_rule
from apps.catalog.models import Location, ScheduleException
from apps.integrations.application.events import record_event


def _day_snapshot(workspace_id, location_id, local_date, provider_id):
    query = ScheduleException.objects.filter(
        workspace_id=workspace_id, location_id=location_id, local_date=local_date
    )
    if provider_id is None:
        zone = (
            Location.objects.filter(workspace_id=workspace_id, pk=location_id, is_active=True)
            .values_list("time_zone", flat=True)
            .first()
        )
        if zone is None:
            raise ScheduleNotFound
        row = query.filter(provider__isnull=True).first()
        effective = None
    else:
        zone, week = weekly_schedule_context(workspace_id, provider_id, location_id)
        scoped = {
            rule.provider_id: rule
            for rule in query.filter(Q(provider_id=provider_id) | Q(provider__isnull=True))
        }
        holiday, row = scoped.get(None), scoped.get(provider_id)
        effective = effective_hours(
            local_date.isoweekday(),
            week.weekly_hours if week else [],
            week.weekly_breaks if week else [],
            holiday.mode if holiday else "inherit",
            row.mode if row else "inherit",
            row.hours if row else [],
        )
    return {
        "provider_id": str(provider_id) if provider_id is not None else None,
        "location_id": str(location_id),
        "local_date": local_date.isoformat(),
        "time_zone": zone,
        "mode": row.mode if row else "inherit",
        "hours": row.hours if row else [],
        "version": row.version if row else 0,
        "effective_hours": effective,
    }


def effective_provider_hours(workspace_id, provider_id, location_id, local_date):
    """Resolve one eligible provider's local day for an already-authorized scheduling use case."""
    snapshot = _day_snapshot(workspace_id, location_id, local_date, provider_id)
    return snapshot["time_zone"], snapshot["effective_hours"]


def effective_provider_schedule_days(workspace_id, provider_id, location_id, start_date, end_date):
    """Return a bounded range of local effective intervals for an authorized booking query."""
    days = (end_date - start_date).days + 1
    if not 1 <= days <= 7:
        raise ValueError("date")
    _, week = weekly_schedule_context(workspace_id, provider_id, location_id)
    rules = {
        (row.local_date, row.provider_id): row
        for row in ScheduleException.objects.filter(
            Q(provider_id=provider_id) | Q(provider__isnull=True),
            workspace_id=workspace_id,
            location_id=location_id,
            local_date__range=(start_date, end_date),
        )
    }
    effective = {}
    for offset in range(days):
        local_date = start_date + timedelta(days=offset)
        holiday = rules.get((local_date, None))
        override = rules.get((local_date, provider_id))
        effective[local_date] = effective_hours(
            local_date.isoweekday(),
            week.weekly_hours if week else [],
            week.weekly_breaks if week else [],
            holiday.mode if holiday else "inherit",
            override.mode if override else "inherit",
            override.hours if override else [],
        )
    return effective


@map_schedule_dependencies()
def read_date_rule(authority, actor, workspace_id, location_id, local_date, provider_id):
    authority.require_read(actor, workspace_id)
    return _day_snapshot(workspace_id, location_id, local_date, provider_id)


@map_schedule_dependencies()
def replace_date_rule(
    authority,
    actor,
    workspace_id,
    location_id,
    local_date,
    provider_id,
    payload,
    expected_etag,
    request_id,
):
    with authority.locked_write(actor, workspace_id) as (actor_type, actor_id):
        previous = _day_snapshot(workspace_id, location_id, local_date, provider_id)
        require_version(expected_etag, previous["version"])
        try:
            mode, hours = normalize_date_rule(payload, provider_selected=provider_id is not None)
        except ValueError as error:
            raise ScheduleValidation(str(error)) from error
        if mode == previous["mode"] and hours == previous["hours"]:
            return previous
        now = timezone.now()
        row, created = ScheduleException.objects.update_or_create(
            workspace_id=workspace_id,
            location_id=location_id,
            provider_id=provider_id,
            local_date=local_date,
            defaults={
                "mode": mode,
                "hours": hours,
                "updated_at": now,
                "version": previous["version"] + 1,
            },
        )
        record_event(
            workspace_id=workspace_id,
            event_type="schedule_exception.created" if created else "schedule_exception.updated",
            occurred_at=now,
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
            data={
                "object": "schedule_exception",
                "id": str(row.pk),
                "provider_id": previous["provider_id"],
                "location_id": str(location_id),
                "local_date": local_date.isoformat(),
                "mode": mode,
                "version": row.version,
                "updated_at": now.isoformat().replace("+00:00", "Z"),
            },
        )
        return _day_snapshot(workspace_id, location_id, local_date, provider_id)
