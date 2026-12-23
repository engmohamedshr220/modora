WORKSPACE_CREATED = "workspace.created"
WORKSPACE_SETTINGS_UPDATED = "workspace.settings_updated"
AUDITED_SETTINGS = frozenset({"currency", "default_locale", "time_zone"})


def normalize_changed_fields(changed_fields):
    try:
        fields = iter(changed_fields)
    except TypeError as error:
        raise ValueError("Invalid changed fields.") from error
    names = set()
    for field in fields:
        if not isinstance(field, str) or field not in AUDITED_SETTINGS:
            raise ValueError("Invalid changed fields.")
        names.add(field)
    if not names:
        raise ValueError("Invalid changed fields.")
    return sorted(names)
