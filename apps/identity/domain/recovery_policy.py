import re
from datetime import timedelta

RECOVERY_LIFETIME = timedelta(minutes=15)
NOTICE_LIFETIME = timedelta(hours=24)
LEASE_LIFETIME = timedelta(seconds=30)
RETENTION = timedelta(hours=1)
RETRY_DELAYS = (timedelta(seconds=15), timedelta(seconds=45))


def recovery_code_valid(code):
    return bool(re.fullmatch(r"r_[A-Za-z0-9_-]{24}", code))


def recovery_live(expires_at, consumed_at, now):
    return consumed_at is None and now < expires_at


def next_delivery(attempts, now, deadline):
    if attempts >= 3:
        return None
    retry = now + RETRY_DELAYS[attempts - 1]
    return retry if retry < deadline else None
