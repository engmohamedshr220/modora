WORKSPACE_CREATED = "workspace.created"
WORKSPACE_SETTINGS_UPDATED = "workspace.settings_updated"
AUDITED_SETTINGS = frozenset({"currency", "default_locale", "time_zone"})


def normalize_changed_fields(changed_fields):
    try:
        fields = list(changed_fields)
    except TypeError as error:
        raise ValueError("Invalid changed fields.") from error
    if not fields or any(
        not isinstance(field, str) or field not in AUDITED_SETTINGS for field in fields
    ):
        raise ValueError("Invalid changed fields.")
    return sorted(set(fields))
