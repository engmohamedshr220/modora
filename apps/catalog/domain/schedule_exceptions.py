from apps.catalog.domain.schedules import normalize_weekly_hours


def daily_intervals(week, weekday):
    return [
        {"start_minute": item["start_minute"], "end_minute": item["end_minute"]}
        for item in week
        if item["weekday"] == weekday
    ]


def normalize_date_rule(payload, *, provider_selected):
    if not isinstance(payload, dict) or payload.keys() != {"mode", "hours"}:
        raise ValueError("body")
    mode, hours = payload["mode"], payload["hours"]
    if mode in ("closed", "inherit"):
        if hours != []:
            raise ValueError("hours")
        return mode, []
    if mode != "custom" or not provider_selected:
        raise ValueError("mode")
    if not isinstance(hours, list) or not 1 <= len(hours) <= 8:
        raise ValueError("hours")
    if any(
        not isinstance(item, dict) or item.keys() != {"start_minute", "end_minute"}
        for item in hours
    ):
        raise ValueError("hours")
    day = [{"weekday": 1, **item} for item in hours]
    return mode, daily_intervals(normalize_weekly_hours({"hours": day}, field="hours"), 1)


def effective_hours(
    weekday, weekly_hours, weekly_breaks, location_mode, provider_mode, custom_hours
):
    if location_mode == "closed" or provider_mode == "closed":
        return []
    if provider_mode == "custom":
        return custom_hours
    breaks = daily_intervals(weekly_breaks, weekday)
    available = []
    for interval in daily_intervals(weekly_hours, weekday):
        start, end = interval["start_minute"], interval["end_minute"]
        for pause in breaks:
            if pause["end_minute"] <= start:
                continue
            if pause["start_minute"] >= end:
                break
            if start < pause["start_minute"]:
                available.append({"start_minute": start, "end_minute": pause["start_minute"]})
            start = max(start, pause["end_minute"])
        if start < end:
            available.append({"start_minute": start, "end_minute": end})
    return available
