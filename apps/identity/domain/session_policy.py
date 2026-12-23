from datetime import datetime, timedelta

IDLE_LIFETIME = timedelta(minutes=15)
ABSOLUTE_LIFETIME = timedelta(hours=8)


def idle_deadline(activity: datetime, absolute: datetime) -> datetime:
    return min(activity + IDLE_LIFETIME, absolute)


def session_live(idle: datetime, absolute: datetime, now: datetime) -> bool:
    return now < idle and now < absolute
