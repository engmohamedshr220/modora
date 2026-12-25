import json
import re
from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID

from django.core import signing

LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
MAX_CURSOR_LENGTH = 1024


def parse_pagination(request, *, default=25, maximum=100):
    if set(request.GET) - {"limit", "cursor"} or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        raise ValueError("query")
    raw = request.GET.get("limit", str(default))
    if not LIMIT_PATTERN.fullmatch(raw) or not 1 <= int(raw) <= maximum:
        raise ValueError("limit")
    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        raise ValueError("cursor")
    return int(raw), cursor


def build_page_link(request, base_path, limit, cursor):
    if cursor is None:
        return None
    return request.build_absolute_uri(
        base_path + "?" + urlencode({"limit": limit, "cursor": cursor})
    )


def page_envelope(results, next_url, previous_url):
    return {
        "next": next_url,
        "previous": previous_url,
        "results": list(results),
    }


class SignedCursorCodec:
    def __init__(self, salt):
        self.signer = signing.Signer(salt=salt)

    def encode(self, workspace_id, direction, created_at, item_id):
        data = [str(workspace_id), direction, created_at.isoformat(), str(item_id)]
        return self.signer.sign(json.dumps(data, separators=(",", ":")))

    def decode(self, cursor, workspace_id):
        try:
            if not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH:
                raise ValueError
            scope, direction, timestamp, identifier = json.loads(self.signer.unsign(cursor))
            if scope != str(workspace_id) or direction not in ("next", "previous"):
                raise ValueError
            created_at = datetime.fromisoformat(timestamp)
            item_id = UUID(identifier)
            if created_at.tzinfo is None or str(item_id) != identifier:
                raise ValueError
            return direction, created_at, item_id
        except (ValueError, TypeError, signing.BadSignature) as error:
            raise ValueError("Invalid cursor.") from error
