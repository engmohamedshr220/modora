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
from apps.catalog.models import (
    Location,
    Provider,
    ProviderAssignment,
    ProviderSchedule,
    ScheduleException,
)
from apps.integrations.application.events import record_event
from apps.workspaces.application.permissions import scope_location_filter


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
    scope = authority.require_read(actor, workspace_id)
    authority.ensure_location_in_scope(scope, workspace_id, location_id)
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


def authorized_provider_location_schedules(
    workspace_id, provider_id, start_date, end_date, *, scope, location_id=None
):
    """Fetch bounded O(1) multi-location effective daily schedules for an authorized actor."""
    provider = (
        Provider.objects.filter(workspace_id=workspace_id, pk=provider_id, is_active=True)
        .values("id", "display_name")
        .first()
    )
    if provider is None:
        return None
    loc_qs = Location.objects.filter(
        scope_location_filter(scope),
        workspace_id=workspace_id,
        is_active=True,
        pk__in=ProviderAssignment.objects.filter(
            workspace_id=workspace_id,
            provider_id=provider_id,
            service__workspace_id=workspace_id,
            service__is_active=True,
            service__booking_model="appointment",
        ).values("location_id"),
    )
    if location_id is not None:
        loc_qs = loc_qs.filter(pk=location_id)
    locations = list(loc_qs.order_by("created_at", "id"))
    if not locations:
        if location_id is not None or not scope.is_workspace_wide:
            return None
        return provider, []

    location_ids = [loc.pk for loc in locations]
    schedules_by_loc = {
        row.location_id: row
        for row in ProviderSchedule.objects.filter(
            workspace_id=workspace_id,
            provider_id=provider_id,
            location_id__in=location_ids,
        )
    }
    rules: dict = {}
    for rule in ScheduleException.objects.filter(
        Q(provider_id=provider_id) | Q(provider__isnull=True),
        workspace_id=workspace_id,
        location_id__in=location_ids,
        local_date__range=(start_date, end_date),
    ):
        rules[(rule.location_id, rule.local_date, rule.provider_id)] = rule

    days_count = (end_date - start_date).days + 1
    dates = [start_date + timedelta(days=offset) for offset in range(days_count)]
    entries = []
    for loc in locations:
        week = schedules_by_loc.get(loc.pk)
        weekly_hours = week.weekly_hours if week else []
        weekly_breaks = week.weekly_breaks if week else []
        day_entries = []
        for local_date in dates:
            holiday = rules.get((loc.pk, local_date, None))
            override = rules.get((loc.pk, local_date, provider_id))
            hours = effective_hours(
                local_date.isoweekday(),
                weekly_hours,
                weekly_breaks,
                holiday.mode if holiday else "inherit",
                override.mode if override else "inherit",
                override.hours if override else [],
            )
            day_entries.append({"local_date": local_date, "effective_hours": hours})
        entries.append({"location": loc, "days": day_entries})
    return provider, entries
