import re
import unicodedata

_CODE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
_TOKEN = re.compile(r"mdc_[A-Za-z0-9_-]{43}", re.ASCII)
_ETAG = re.compile(r'^"v(0|[1-9][0-9]*)"$', re.ASCII)
_FIELDS = {"code", "label_en", "label_ar", "state", "position"}


def default_stages():
    rows = (
        ("qualified", "Qualified", "مؤهلة", "open", 0),
        ("proposal", "Proposal", "عرض", "open", 1),
        ("negotiation", "Negotiation", "تفاوض", "open", 2),
        ("won", "Won", "رابحة", "won", None),
        ("lost", "Lost", "خاسرة", "lost", None),
    )
    return [
        dict(code=c, label_en=en, label_ar=ar, kind=k, state="active", position=p)
        for c, en, ar, k, p in rows
    ]


def parse_etag(value):
    match = _ETAG.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("if_match")
    return int(match.group(1))


def normalize_code(value):
    if not isinstance(value, str) or len(value) > 48 or not _CODE.fullmatch(value):
        raise ValueError("code")
    return value


def normalize_label(value):
    if not isinstance(value, str):
        raise ValueError("label")
    normalized = unicodedata.normalize("NFC", value)
    label = normalized.strip()
    if (
        not 1 <= len(label) <= 80
        or _TOKEN.search(label)
        or any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in normalized)
    ):
        raise ValueError("label")
    return label


def validate_stages(raw, existing):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 50:
        raise ValueError("stages")
    old = {s["code"]: s for s in existing if s.get("kind", "open") == "open"}
    result = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or set(item) != _FIELDS:
            raise ValueError("stages")
        code = normalize_code(item["code"])
        if code in seen or code in {"won", "lost"}:
            raise ValueError("code")
        seen.add(code)
        state, position = item["state"], item["position"]
        if state not in {"active", "archived"} or (code not in old and state != "active"):
            raise ValueError("state")
        if state == "archived" and position is not None:
            raise ValueError("position")
        if state == "active" and (type(position) is not int or position < 0):
            raise ValueError("position")
        en, ar = normalize_label(item["label_en"]), normalize_label(item["label_ar"])
        if (
            state == "archived"
            and code in old
            and (en, ar) != (old[code]["label_en"], old[code]["label_ar"])
        ):
            raise ValueError("label")
        result.append(dict(code=code, label_en=en, label_ar=ar, state=state, position=position))
    positions = [s["position"] for s in result if s["state"] == "active"]
    if not old.keys() <= seen or not positions or sorted(positions) != list(range(len(positions))):
        raise ValueError("stages")
    return result
