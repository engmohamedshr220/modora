import hashlib
import hmac
import json
from datetime import UTC, timedelta

STATUSES = ("pending", "delivering", "succeeded", "exhausted")
DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_BACKOFF_SECONDS = (60, 300, 1800, 7200)


def format_utc_timestamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def build_event_envelope(
    *,
    event_id,
    event_type,
    version,
    occurred_at,
    workspace_id,
    request_id,
    actor_type,
    actor_id,
    data,
):
    payload = {
        "id": str(event_id),
        "type": event_type,
        "version": int(version),
        "occurred_at": format_utc_timestamp(occurred_at),
        "workspace_id": str(workspace_id),
        "request_id": str(request_id) if request_id is not None else None,
        "actor": {"type": actor_type, "id": str(actor_id)},
        "data": data,
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_payload(raw_body: bytes, secrets, timestamp: int) -> str:
    if not secrets:
        raise ValueError("At least one signing secret is required.")
    prefix = f"{int(timestamp)}.".encode("ascii")
    signed_input = prefix + raw_body
    parts = [f"t={int(timestamp)}"]
    for secret in secrets:
        digest = hmac.new(secret.encode("utf-8"), signed_input, hashlib.sha256).hexdigest()
        parts.append(f"v1={digest}")
    return ",".join(parts)


def next_outcome(*, attempt_number, succeeded, max_attempts, backoff_seconds, now):
    if succeeded:
        return "succeeded", None
    if attempt_number >= max_attempts:
        return "exhausted", None
    idx = min(attempt_number - 1, len(backoff_seconds) - 1)
    delay = backoff_seconds[idx]
    return "pending", now + timedelta(seconds=delay)
