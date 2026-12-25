from operator import itemgetter


def normalize_weekly_hours(payload, *, field="weekly_hours"):
    if not isinstance(payload, dict) or payload.keys() != {field}:
        raise ValueError("body")
    hours = payload[field]
    if not isinstance(hours, list) or len(hours) > 7 * 8:
        raise ValueError(field)
    counts = [0] * 8
    for interval in hours:
        if not isinstance(interval, dict) or interval.keys() != {
            "weekday",
            "start_minute",
            "end_minute",
        }:
            raise ValueError(field)
        if any(type(value) is not int for value in interval.values()):
            raise ValueError(field)
        day, start, end = interval["weekday"], interval["start_minute"], interval["end_minute"]
        if not 1 <= day <= 7 or not 0 <= start < end <= 1440:
            raise ValueError(field)
        counts[day] += 1
        if counts[day] > 8:
            raise ValueError(field)
    ordered = sorted(hours, key=itemgetter("weekday", "start_minute"))
    for previous, current in zip(ordered, ordered[1:], strict=False):
        if (
            previous["weekday"] == current["weekday"]
            and previous["end_minute"] > current["start_minute"]
        ):
            raise ValueError(field)
    return ordered
