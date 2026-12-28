"""Pure domain rules for exclusive resource reservation (P7.02)."""

from __future__ import annotations

import heapq
from uuid import UUID

MAX_APPOINTMENT_RESOURCES = 10


def _parse_canonical_uuid(raw) -> UUID:
    if not isinstance(raw, str):
        raise ValueError("resource_ids")
    try:
        parsed = UUID(raw)
    except ValueError as err:
        raise ValueError("resource_ids") from err
    if str(parsed) != raw:
        raise ValueError("resource_ids")
    return parsed


def validate_resource_id_list(raw) -> tuple[UUID, ...]:
    """Validate a JSON array of 0..10 distinct canonical UUID strings.

    Returns a deterministically sorted tuple[UUID, ...] ordered by str(uid).
    """
    if not isinstance(raw, list):
        raise ValueError("resource_ids")
    if len(raw) > MAX_APPOINTMENT_RESOURCES:
        raise ValueError("resource_ids")
    seen: set[UUID] = set()
    parsed_list: list[UUID] = []
    for item in raw:
        uid = _parse_canonical_uuid(item)
        if uid in seen:
            raise ValueError("resource_ids")
        seen.add(uid)
        parsed_list.append(uid)
    parsed_list.sort(key=str)
    return tuple(parsed_list)


def parse_resource_ids_query(raw: str | None) -> tuple[UUID, ...]:
    """Parse an optional comma-separated resource_ids query parameter (1..10 distinct UUIDs)."""
    if raw is None:
        return ()
    if not isinstance(raw, str) or not raw:
        raise ValueError("resource_ids")
    parts = raw.split(",")
    if len(parts) > MAX_APPOINTMENT_RESOURCES:
        raise ValueError("resource_ids")
    seen: set[UUID] = set()
    parsed_list: list[UUID] = []
    for part in parts:
        if not part:
            raise ValueError("resource_ids")
        uid = _parse_canonical_uuid(part)
        if uid in seen:
            raise ValueError("resource_ids")
        seen.add(uid)
        parsed_list.append(uid)
    parsed_list.sort(key=str)
    return tuple(parsed_list)


def merge_occupied_intervals(*streams):
    """Merge and coalesce start-ordered half-open (start, end) iterables into disjoint sorted pairs."""
    merged = heapq.merge(*streams, key=lambda pair: (pair[0], pair[1]))
    current = next(merged, None)
    if current is None:
        return
    cur_start, cur_end = current
    for next_start, next_end in merged:
        if next_start <= cur_end:
            if next_end > cur_end:
                cur_end = next_end
        else:
            yield (cur_start, cur_end)
            cur_start, cur_end = next_start, next_end
    yield (cur_start, cur_end)
