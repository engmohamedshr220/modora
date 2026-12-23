READ_SETTINGS = "workspace_settings:read"
WRITE_SETTINGS = "workspace_settings:write"

_SETTINGS_ROLES = frozenset({"owner"})
_ROLES_BY_PERMISSION = {
    READ_SETTINGS: _SETTINGS_ROLES,
    WRITE_SETTINGS: _SETTINGS_ROLES,
}


def roles_granting(permission: str) -> frozenset[str]:
    return _ROLES_BY_PERMISSION.get(permission, frozenset())
