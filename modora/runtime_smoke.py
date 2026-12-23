import os
import secrets
import sys
import time

import django
from celery.exceptions import CeleryError
from django.core.cache import cache
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "modora.settings")


def main():
    django.setup()
    from modora.tasks import read_runtime_probe

    key = f"runtime:probe:{secrets.token_hex(16)}"
    value = secrets.token_hex(32)
    deadline = time.monotonic() + 22
    result = None
    success = False
    try:
        cache.set(key, value, timeout=60)
        result = read_runtime_probe.apply_async(args=[key], expires=25, retry=False)
        remaining = max(0.1, deadline - time.monotonic())
        success = result.get(timeout=remaining, interval=0.5) == value
    except (CeleryError, OperationalError, RedisError, OSError):
        success = False
    finally:
        try:
            cache.delete(key)
            if result is not None:
                result.forget()
        except (CeleryError, OperationalError, RedisError, OSError):
            pass
    print("Worker probe passed." if success else "Worker completion could not be verified.")
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
