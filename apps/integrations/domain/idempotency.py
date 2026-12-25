import hashlib
import json
import re

KEY_PATTERN = re.compile(r"^[!-~]{1,255}$", re.ASCII)
CALLER_TYPES = ("member", "api_credential", "public_guest", "public_account")
STATUSES = ("in_progress", "completed")
DEFAULT_RETENTION_HOURS = 24


def validate_key(raw_key):
    if not isinstance(raw_key, str) or not KEY_PATTERN.fullmatch(raw_key):
        raise ValueError("Invalid idempotency key.")
    return raw_key


def hash_key(raw_key):
    validated = validate_key(raw_key)
    return hashlib.sha256(validated.encode("ascii")).hexdigest()


def request_fingerprint(method, route, payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    material = f"{method.upper()}\n{route}\n{canonical}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
