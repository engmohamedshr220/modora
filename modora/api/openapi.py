def _ref(section, name):
    return {"$ref": f"#/components/{section}/{name}"}


def _json_content(schema):
    return {"application/json": {"schema": schema}}


def _problem_response(description, headers=None):
    spec = {
        "description": description,
        "content": {"application/problem+json": {"schema": _ref("schemas", "ProblemDetail")}},
    }
    if headers:
        spec["headers"] = headers
    return spec


def _op(
    operation_id,
    summary,
    tag,
    responses,
    *,
    parameters=(),
    request_body=None,
    security=None,
):
    data = {
        "operationId": operation_id,
        "summary": summary,
        "tags": [tag],
        "parameters": [
            _ref("parameters", "ModoraRequestId"),
            _ref("parameters", "AcceptLanguage"),
            *parameters,
        ],
        "responses": responses,
    }
    if request_body is not None:
        data["requestBody"] = {
            "required": True,
            "content": _json_content(request_body),
        }
    if security is not None:
        data["security"] = security
    return data


def _common_error_responses():
    return {
        "400": _ref("responses", "ValidationError"),
        "403": _ref("responses", "PermissionDenied"),
        "405": _ref("responses", "MethodNotAllowed"),
        "429": _ref("responses", "RateLimited"),
        "500": _ref("responses", "InternalError"),
        "503": _ref("responses", "ServiceUnavailable"),
    }


def _mutation_error_responses():
    return {
        **_common_error_responses(),
        "413": _ref("responses", "PayloadTooLarge"),
        "415": _ref("responses", "UnsupportedMediaType"),
    }


def _session_security():
    return [{"platformSession": []}]


def _session_csrf_security():
    return [{"platformSession": [], "csrfToken": []}]


def _path_id_param(name="id"):
    return {
        "name": name,
        "in": "path",
        "required": True,
        "description": "Resource UUID identifier.",
        "schema": {"type": "string", "format": "uuid"},
    }


def _versioned_resource_operations(
    suffix, resource, schema, patch_schema, parameters, *, tag="catalog"
):
    snapshot = {
        "200": {
            "description": f"Current {resource}.",
            "headers": {
                "Modora-Request-Id": _ref("headers", "ModoraRequestId"),
                "ETag": _ref("headers", "ETag"),
            },
            "content": _json_content(_ref("schemas", schema)),
        },
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
    }
    return {
        "get": _op(
            f"get{suffix}",
            f"Read {resource}.",
            tag,
            {**snapshot, **_common_error_responses()},
            parameters=parameters,
            security=[{"platformSession": []}, {"workspaceCredential": []}],
        ),
        "patch": _op(
            f"update{suffix}",
            f"Replace {resource} with an exact ETag precondition.",
            tag,
            {
                **snapshot,
                "412": _ref("responses", "PreconditionFailed"),
                "428": _ref("responses", "PreconditionRequired"),
                **_mutation_error_responses(),
            },
            parameters=(*parameters, _ref("parameters", "IfMatch")),
            request_body=_ref("schemas", patch_schema),
            security=[*_session_csrf_security(), {"workspaceCredential": []}],
        ),
    }


def _components():
    req_id_header = {"Modora-Request-Id": _ref("headers", "ModoraRequestId")}
    weekly_hours = {
        "type": "array",
        "maxItems": 56,
        "items": _ref("schemas", "ScheduleInterval"),
        "description": "Up to eight non-overlapping half-open intervals per ISO weekday.",
    }
    date_hours = {
        "type": "array",
        "maxItems": 8,
        "items": _ref("schemas", "ScheduleDateInterval"),
    }
    date_mode = {"type": "string", "enum": ["inherit", "closed", "custom"]}
    buffer_minutes = {"type": "integer", "minimum": 0, "maximum": 1440}
    nullable_buffer = {**buffer_minutes, "type": ["integer", "null"]}
    buffer_fields = {
        "buffer_before_minutes": nullable_buffer,
        "buffer_after_minutes": nullable_buffer,
    }
    booking_policy = {
        "buffer_before_minutes": buffer_minutes,
        "buffer_after_minutes": buffer_minutes,
        "public_booking_enabled": {"type": "boolean"},
        "approval_required": {"type": "boolean"},
        "approval_timeout_minutes": {"type": ["integer", "null"], "minimum": 1, "maximum": 10080},
        "public_change_cutoff_minutes": {
            "type": ["integer", "null"],
            "minimum": 0,
            "maximum": 10080,
        },
    }
    version = {"type": "integer", "minimum": 0}

    public_reservation = {
        **{
            name: {"type": "string", "format": "uuid"}
            for name in ("service_id", "provider_id", "location_id")
        },
        "starts_at": {"type": "string", "format": "date-time"},
        "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
    }
    public_receipt = {
        **{
            name: {"type": "string", "format": "uuid"}
            for name in ("id", "service_id", "provider_id", "location_id")
        },
        "starts_at": {"type": "string", "format": "date-time"},
        "ends_at": {"type": "string", "format": "date-time"},
        "time_zone": {"type": "string"},
        "status": {"type": "string", "enum": ["requested", "confirmed"]},
        "approval_expires_at": {"type": ["string", "null"], "format": "date-time"},
        "version": {"type": "integer", "minimum": 1},
    }
    public_config = {
        "allow_guest_booking": {"type": "boolean"},
        "approval_required": {"type": "boolean"},
    }

    return {
        "securitySchemes": {
            "platformSession": {
                "type": "apiKey",
                "in": "cookie",
                "name": "modora_session",
                "description": "Server-side platform session cookie.",
            },
            "workspaceCredential": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "mdc_<token>",
                "description": "Workspace-scoped API credential bearer token.",
            },
            "csrfToken": {
                "type": "apiKey",
                "in": "header",
                "name": "X-CSRFToken",
                "description": "CSRF protection token for browser-originated mutations.",
            },
        },
        "parameters": {
            "ModoraRequestId": {
                "name": "Modora-Request-Id",
                "in": "header",
                "required": False,
                "description": "Optional canonical lowercase UUID correlation identifier.",
                "schema": {"type": "string", "format": "uuid"},
            },
            "AcceptLanguage": {
                "name": "Accept-Language",
                "in": "header",
                "required": False,
                "description": "Preferred response language (en or ar).",
                "schema": {"type": "string", "enum": ["en", "ar"]},
            },
            "ModoraWorkspace": {
                "name": "Modora-Workspace",
                "in": "header",
                "required": True,
                "description": "Target workspace UUID.",
                "schema": {"type": "string", "format": "uuid"},
            },
            "IdempotencyKey": {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "description": "Client-supplied idempotency key for safe retries.",
                "schema": {"type": "string", "minLength": 1, "maxLength": 128},
            },
            "IfMatch": {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Entity tag from the last read to prevent lost updates.",
                "schema": {"type": "string"},
            },
            "IfMatchOptional": {
                "name": "If-Match",
                "in": "header",
                "required": False,
                "description": "Entity tag from the last read (required when updating an existing resource; optional on initial creation).",
                "schema": {"type": "string"},
            },
            "IdempotencyKeyOptional": {
                "name": "Idempotency-Key",
                "in": "header",
                "required": False,
                "description": "Optional client-supplied idempotency key for safe retries.",
                "schema": {"type": "string", "minLength": 1, "maxLength": 255},
            },
            "PaginationLimit": {
                "name": "limit",
                "in": "query",
                "required": False,
                "description": "Maximum number of items to return (1-100, default 25).",
                "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
            },
            "PaginationCursor": {
                "name": "cursor",
                "in": "query",
                "required": False,
                "description": "Opaque signed pagination cursor.",
                "schema": {"type": "string", "maxLength": 1024},
            },
        },
        "headers": {
            "ModoraRequestId": {
                "description": "Canonical lowercase UUID identifying the request.",
                "schema": {"type": "string", "format": "uuid"},
            },
            "ETag": {
                "description": "Current version tag of the resource.",
                "schema": {"type": "string"},
            },
            "RetryAfter": {
                "description": "Seconds to wait before retrying.",
                "schema": {"type": "string"},
            },
            "IdempotentReplayed": {
                "description": "Present with value true when returning a replayed response.",
                "schema": {"type": "string", "enum": ["true"]},
            },
            "Allow": {
                "description": "Comma-separated list of allowed HTTP methods.",
                "schema": {"type": "string"},
            },
            "WwwAuthenticate": {
                "description": "Authentication challenge scheme.",
                "schema": {"type": "string"},
            },
        },
        "schemas": {
            "FieldError": {
                "type": "object",
                "required": ["field", "code", "message"],
                "properties": {
                    "field": {"type": "string"},
                    "code": {"type": "string"},
                    "message": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "ProblemDetail": {
                "type": "object",
                "required": [
                    "type",
                    "title",
                    "status",
                    "code",
                    "detail",
                    "request_id",
                    "errors",
                ],
                "properties": {
                    "type": {"type": "string"},
                    "title": {"type": "string"},
                    "status": {"type": "integer", "minimum": 400, "maximum": 599},
                    "code": {"type": "string"},
                    "detail": {"type": "string"},
                    "request_id": {"type": "string", "format": "uuid"},
                    "errors": {
                        "type": "array",
                        "items": _ref("schemas", "FieldError"),
                    },
                },
                "additionalProperties": False,
            },
            "CursorPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": {}},
                },
                "additionalProperties": False,
            },
            "StatusResponse": {
                "type": "object",
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
                "additionalProperties": False,
            },
            "SessionInfo": {
                "type": "object",
                "required": ["authenticated"],
                "properties": {
                    "authenticated": {"type": "boolean"},
                    "account": {
                        "type": ["object", "null"],
                        "properties": {
                            "id": {"type": "string", "format": "uuid"},
                            "email": {"type": "string", "format": "email"},
                        },
                    },
                    "expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "idle_expires_at": {"type": ["string", "null"], "format": "date-time"},
                },
            },
            "Workspace": {
                "type": "object",
                "required": ["id", "name", "default_language", "currency", "time_zone"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "name": {"type": "string"},
                    "default_language": {"type": "string", "enum": ["en", "ar"]},
                    "currency": {"type": "string"},
                    "time_zone": {"type": "string"},
                },
            },
            "WorkspaceSettings": {
                "type": "object",
                "required": ["id", "name", "default_language", "currency", "time_zone"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "name": {"type": "string"},
                    "default_language": {"type": "string", "enum": ["en", "ar"]},
                    "currency": {"type": "string"},
                    "time_zone": {"type": "string"},
                },
            },
            "ApiCredential": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "label",
                    "scopes",
                    "status",
                    "created_at",
                    "updated_at",
                    "expires_at",
                    "revoked_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "label": {"type": "string"},
                    "scopes": {"type": "array", "items": {"type": "string"}},
                    "status": {"type": "string", "enum": ["active", "revoked", "expired"]},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                    "expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "revoked_at": {"type": ["string", "null"], "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "ApiCredentialIssued": {
                "type": "object",
                "required": ["credential", "token"],
                "properties": {
                    "credential": _ref("schemas", "ApiCredential"),
                    "token": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "ApiCredentialPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "ApiCredential"),
                    },
                },
                "additionalProperties": False,
            },
            "RegistrationRequest": {
                "type": "object",
                "required": ["email"],
                "properties": {"email": {"type": "string", "format": "email"}},
                "additionalProperties": False,
            },
            "RegistrationCompleteRequest": {
                "type": "object",
                "required": ["email", "code", "password"],
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "code": {"type": "string"},
                    "password": {"type": "string", "format": "password"},
                },
                "additionalProperties": False,
            },
            "RecoveryRequest": {
                "type": "object",
                "required": ["email"],
                "properties": {"email": {"type": "string", "format": "email"}},
                "additionalProperties": False,
            },
            "RecoveryCompleteRequest": {
                "type": "object",
                "required": ["email", "code", "password", "password_confirmation"],
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "code": {"type": "string"},
                    "password": {"type": "string", "format": "password"},
                    "password_confirmation": {"type": "string", "format": "password"},
                },
                "additionalProperties": False,
            },
            "SessionCreateRequest": {
                "type": "object",
                "required": ["email", "password"],
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "password": {"type": "string", "format": "password"},
                },
                "additionalProperties": False,
            },
            "WorkspaceCreateRequest": {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "minLength": 1, "maxLength": 120},
                },
                "additionalProperties": False,
            },
            "WorkspaceSettingsUpdateRequest": {
                "type": "object",
                "properties": {
                    "default_language": {"type": "string", "enum": ["en", "ar"]},
                    "currency": {"type": "string"},
                    "time_zone": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "BilingualText": {
                "type": "object",
                "properties": {
                    "ar": {"type": "string"},
                    "en": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "ProfessionalProfile": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "slug",
                    "display_name",
                    "headline",
                    "bio",
                    "status",
                    "published_at",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "slug": {"type": "string", "minLength": 3, "maxLength": 64},
                    "display_name": _ref("schemas", "BilingualText"),
                    "headline": _ref("schemas", "BilingualText"),
                    "bio": _ref("schemas", "BilingualText"),
                    "status": {"type": "string", "enum": ["draft", "published"]},
                    "published_at": {"type": ["string", "null"], "format": "date-time"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "ProfessionalProfilePatchRequest": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "minLength": 3, "maxLength": 64},
                    "display_name": _ref("schemas", "BilingualText"),
                    "headline": _ref("schemas", "BilingualText"),
                    "bio": _ref("schemas", "BilingualText"),
                },
                "additionalProperties": False,
            },
            "Location": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "name",
                    "kind",
                    "time_zone",
                    "address",
                    "meeting_instructions",
                    "is_active",
                    "is_public",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "name": _ref("schemas", "BilingualText"),
                    "kind": {"type": "string", "enum": ["physical", "virtual"]},
                    "time_zone": {"type": "string", "maxLength": 64},
                    "address": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "meeting_instructions": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "LocationCreateRequest": {
                "type": "object",
                "required": ["name", "kind", "time_zone"],
                "properties": {
                    "name": _ref("schemas", "BilingualText"),
                    "kind": {"type": "string", "enum": ["physical", "virtual"]},
                    "time_zone": {"type": "string", "maxLength": 64},
                    "address": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "meeting_instructions": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "LocationPatchRequest": {
                "type": "object",
                "properties": {
                    "name": _ref("schemas", "BilingualText"),
                    "kind": {"type": "string", "enum": ["physical", "virtual"]},
                    "time_zone": {"type": "string", "maxLength": 64},
                    "address": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "meeting_instructions": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}],
                    },
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "LocationPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Location"),
                    },
                },
                "additionalProperties": False,
            },
            "Service": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "name",
                    "description",
                    "booking_model",
                    "duration_minutes",
                    "price_amount",
                    "currency",
                    "is_active",
                    "is_public",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "name": _ref("schemas", "BilingualText"),
                    "description": _ref("schemas", "BilingualText"),
                    "booking_model": {"type": "string", "enum": ["appointment", "capacity"]},
                    "duration_minutes": {"type": "integer", "minimum": 5, "maximum": 1440},
                    "price_amount": {"type": ["string", "null"]},
                    "currency": {"type": "string", "minLength": 3, "maxLength": 3},
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "ServiceCreateRequest": {
                "type": "object",
                "required": ["name", "duration_minutes", "currency"],
                "properties": {
                    "name": _ref("schemas", "BilingualText"),
                    "description": _ref("schemas", "BilingualText"),
                    "booking_model": {"type": "string", "enum": ["appointment", "capacity"]},
                    "duration_minutes": {"type": "integer", "minimum": 5, "maximum": 1440},
                    "price_amount": {"type": ["string", "null"]},
                    "currency": {"type": "string", "minLength": 3, "maxLength": 3},
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "ServicePatchRequest": {
                "type": "object",
                "properties": {
                    "name": _ref("schemas", "BilingualText"),
                    "description": _ref("schemas", "BilingualText"),
                    "booking_model": {"type": "string", "enum": ["appointment", "capacity"]},
                    "duration_minutes": {"type": "integer", "minimum": 5, "maximum": 1440},
                    "price_amount": {"type": ["string", "null"]},
                    "currency": {"type": "string", "minLength": 3, "maxLength": 3},
                    "is_active": {"type": "boolean"},
                    "is_public": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "ServicePage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Service"),
                    },
                },
                "additionalProperties": False,
            },
            "Provider": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "membership_id",
                    "display_name",
                    "is_active",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "display_name": _ref("schemas", "BilingualText"),
                    "is_active": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "ProviderCreateRequest": {
                "type": "object",
                "required": ["display_name"],
                "properties": {
                    "display_name": _ref("schemas", "BilingualText"),
                    "membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "link_current_member": {"type": "boolean"},
                    "is_active": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "ProviderPatchRequest": {
                "type": "object",
                "properties": {
                    "display_name": _ref("schemas", "BilingualText"),
                    "is_active": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "ProviderPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Provider"),
                    },
                },
                "additionalProperties": False,
            },
            "ScheduleInterval": {
                "type": "object",
                "required": ["weekday", "start_minute", "end_minute"],
                "properties": {
                    "weekday": {"type": "integer", "minimum": 1, "maximum": 7},
                    "start_minute": {"type": "integer", "minimum": 0, "maximum": 1439},
                    "end_minute": {"type": "integer", "minimum": 1, "maximum": 1440},
                },
                "additionalProperties": False,
            },
            "ProviderSchedule": {
                "type": "object",
                "required": ["provider_id", "location_id", "time_zone", "version", "weekly_hours"],
                "properties": {
                    "provider_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                    "time_zone": {"type": "string", "description": "IANA location time zone."},
                    "version": {"type": "integer", "minimum": 0},
                    "weekly_hours": weekly_hours,
                },
                "additionalProperties": False,
            },
            "ProviderSchedulePatch": {
                "type": "object",
                "required": ["weekly_hours"],
                "properties": {"weekly_hours": weekly_hours},
                "additionalProperties": False,
            },
            "ProviderBreaks": {
                "type": "object",
                "required": ["provider_id", "location_id", "time_zone", "version", "weekly_breaks"],
                "properties": {
                    "provider_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                    "time_zone": {"type": "string"},
                    "version": {"type": "integer", "minimum": 0},
                    "weekly_breaks": weekly_hours,
                },
                "additionalProperties": False,
            },
            "ProviderBreaksPatch": {
                "type": "object",
                "required": ["weekly_breaks"],
                "properties": {"weekly_breaks": weekly_hours},
                "additionalProperties": False,
            },
            "ScheduleDateInterval": {
                "type": "object",
                "required": ["start_minute", "end_minute"],
                "properties": {
                    "start_minute": {"type": "integer", "minimum": 0, "maximum": 1439},
                    "end_minute": {"type": "integer", "minimum": 1, "maximum": 1440},
                },
                "additionalProperties": False,
            },
            "ScheduleException": {
                "type": "object",
                "required": [
                    "location_id",
                    "provider_id",
                    "local_date",
                    "time_zone",
                    "mode",
                    "hours",
                    "version",
                    "effective_hours",
                ],
                "properties": {
                    "location_id": {"type": "string", "format": "uuid"},
                    "provider_id": {"type": ["string", "null"], "format": "uuid"},
                    "local_date": {"type": "string", "format": "date"},
                    "time_zone": {"type": "string"},
                    "mode": date_mode,
                    "hours": date_hours,
                    "version": {"type": "integer", "minimum": 0},
                    "effective_hours": {**date_hours, "type": ["array", "null"], "maxItems": 16},
                },
                "additionalProperties": False,
            },
            "ScheduleExceptionPatch": {
                "type": "object",
                "required": ["mode", "hours"],
                "properties": {"mode": date_mode, "hours": date_hours},
                "additionalProperties": False,
            },
            "BookingPolicy": {
                "type": "object",
                "required": [*booking_policy, "version"],
                "properties": {**booking_policy, "version": version},
                "additionalProperties": False,
            },
            "BookingPolicyPatch": {
                "type": "object",
                "required": list(booking_policy),
                "properties": booking_policy,
                "additionalProperties": False,
                "description": "Public booking requires a change cutoff and, with manual approval, a deadline.",
            },
            "AppointmentBuffer": {
                "type": "object",
                "required": [
                    *buffer_fields,
                    "version",
                    "service_id",
                    "effective_buffer_before_minutes",
                    "effective_buffer_after_minutes",
                ],
                "properties": {
                    **buffer_fields,
                    "version": version,
                    "service_id": {"type": "string", "format": "uuid"},
                    "effective_buffer_before_minutes": buffer_minutes,
                    "effective_buffer_after_minutes": buffer_minutes,
                },
                "additionalProperties": False,
            },
            "AppointmentBufferPatch": {
                "type": "object",
                "required": list(buffer_fields),
                "properties": buffer_fields,
                "additionalProperties": False,
                "description": "Supply two minute values or two nulls to inherit the workspace buffers.",
            },
            "AppointmentOffering": {
                "type": "object",
                "required": [
                    "service_id",
                    "provider_id",
                    "location_id",
                    "time_zone",
                    "service_name",
                    "provider_name",
                    "location_name",
                ],
                "properties": {
                    **{
                        key: {"type": "string", "format": "uuid"}
                        for key in ("service_id", "provider_id", "location_id")
                    },
                    **{
                        key: _ref("schemas", "BilingualText")
                        for key in ("service_name", "provider_name", "location_name")
                    },
                    "time_zone": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "AppointmentOfferingPage": {
                "type": "object",
                "required": ["results", "next", "previous"],
                "properties": {
                    "results": {
                        "type": "array",
                        "maxItems": 25,
                        "items": _ref("schemas", "AppointmentOffering"),
                    },
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                },
                "additionalProperties": False,
            },
            "AppointmentSlot": {
                "type": "object",
                "required": ["starts_at", "ends_at", "local_starts_at", "local_ends_at"],
                "properties": {
                    key: {"type": "string", "format": "date-time"}
                    for key in ("starts_at", "ends_at", "local_starts_at", "local_ends_at")
                },
                "additionalProperties": False,
            },
            "AppointmentAvailability": {
                "type": "object",
                "required": [
                    "service_id",
                    "provider_id",
                    "location_id",
                    "date",
                    "time_zone",
                    "duration_minutes",
                    "slots",
                ],
                "properties": {
                    **{
                        key: {"type": "string", "format": "uuid"}
                        for key in ("service_id", "provider_id", "location_id")
                    },
                    "date": {"type": "string", "format": "date"},
                    "time_zone": {"type": "string"},
                    "duration_minutes": {"type": "integer", "minimum": 5, "maximum": 1440},
                    "slots": {"type": "array", "items": _ref("schemas", "AppointmentSlot")},
                },
                "additionalProperties": False,
            },
            "AppointmentCreateRequest": {
                "type": "object",
                "required": [
                    "service_id",
                    "provider_id",
                    "location_id",
                    "customer_id",
                    "starts_at",
                ],
                "properties": {
                    **{
                        field: {"type": "string", "format": "uuid"}
                        for field in ("service_id", "provider_id", "location_id", "customer_id")
                    },
                    "starts_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "RescheduleAppointmentRequest": {
                "type": "object",
                "required": ["starts_at"],
                "properties": {
                    "starts_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "PublicCancelRequest": {
                "oneOf": [
                    {
                        "type": "object",
                        "required": ["identity"],
                        "properties": {
                            "identity": {"const": "account"},
                        },
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "required": ["identity", "management_code"],
                        "properties": {
                            "identity": {"const": "guest"},
                            "management_code": {
                                "type": "string",
                                "pattern": "^[0-9a-f]{64}$",
                                "writeOnly": True,
                            },
                        },
                        "additionalProperties": False,
                    },
                ],
            },
            "PublicRescheduleRequest": {
                "oneOf": [
                    {
                        "type": "object",
                        "required": ["starts_at", "identity"],
                        "properties": {
                            "starts_at": {"type": "string", "format": "date-time"},
                            "identity": {"const": "account"},
                        },
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "required": ["starts_at", "identity", "management_code"],
                        "properties": {
                            "starts_at": {"type": "string", "format": "date-time"},
                            "identity": {"const": "guest"},
                            "management_code": {
                                "type": "string",
                                "pattern": "^[0-9a-f]{64}$",
                                "writeOnly": True,
                            },
                        },
                        "additionalProperties": False,
                    },
                ],
            },
            "PublicBookingConfiguration": {
                "type": "object",
                "required": list(public_config),
                "properties": public_config,
                "additionalProperties": False,
            },
            "PublicAppointmentCreateRequest": {
                "oneOf": [
                    {
                        "type": "object",
                        "required": [*public_reservation, "identity"],
                        "properties": {
                            **public_reservation,
                            "identity": {"const": "account"},
                        },
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "required": [*public_reservation, "identity", "management_code"],
                        "properties": {
                            **public_reservation,
                            "identity": {"const": "guest"},
                            "email": {
                                "type": ["string", "null"],
                                "format": "email",
                                "maxLength": 254,
                            },
                            "management_code": {
                                "type": "string",
                                "pattern": "^[0-9a-f]{64}$",
                                "writeOnly": True,
                                "description": "Keep a separate securely generated code for this booking.",
                            },
                        },
                        "additionalProperties": False,
                    },
                ],
            },
            "PublicAppointmentReceipt": {
                "type": "object",
                "required": list(public_receipt),
                "properties": public_receipt,
                "additionalProperties": False,
            },
            "Appointment": {
                "type": "object",
                "required": [
                    "id",
                    "service_id",
                    "provider_id",
                    "location_id",
                    "customer_id",
                    "starts_at",
                    "ends_at",
                    "time_zone",
                    "status",
                    "approval_expires_at",
                    "source",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    **{
                        field: {"type": "string", "format": "uuid"}
                        for field in ("id", "service_id", "provider_id", "location_id")
                    },
                    "customer_id": {"type": ["string", "null"], "format": "uuid"},
                    **{
                        field: {"type": "string", "format": "date-time"}
                        for field in ("starts_at", "ends_at", "created_at", "updated_at")
                    },
                    "approval_expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "time_zone": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": [
                            "requested",
                            "confirmed",
                            "checked_in",
                            "completed",
                            "no_show",
                            "cancelled",
                            "declined",
                            "expired",
                        ],
                    },
                    "source": {"type": "string", "enum": ["dashboard", "api", "legacy", "public"]},
                    "version": {"type": "integer", "minimum": 1},
                },
                "additionalProperties": False,
            },
            "AppointmentPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Appointment"),
                    },
                },
                "additionalProperties": False,
            },
            "AppointmentCalendarItem": {
                "type": "object",
                "required": [
                    "id",
                    "service_id",
                    "service_name",
                    "provider_id",
                    "provider_name",
                    "location_id",
                    "location_name",
                    "customer_id",
                    "customer_name",
                    "starts_at",
                    "ends_at",
                    "local_starts_at",
                    "local_ends_at",
                    "time_zone",
                    "status",
                    "approval_expires_at",
                    "source",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    **{
                        field: {"type": "string", "format": "uuid"}
                        for field in ("id", "service_id", "provider_id", "location_id")
                    },
                    "service_name": {"type": "object"},
                    "provider_name": {"type": "object"},
                    "location_name": {"type": "object"},
                    "customer_id": {"type": ["string", "null"], "format": "uuid"},
                    "customer_name": {"type": ["string", "null"]},
                    **{
                        field: {"type": "string", "format": "date-time"}
                        for field in (
                            "starts_at",
                            "ends_at",
                            "local_starts_at",
                            "local_ends_at",
                            "created_at",
                            "updated_at",
                        )
                    },
                    "approval_expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "time_zone": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": [
                            "requested",
                            "confirmed",
                            "checked_in",
                            "completed",
                            "no_show",
                            "cancelled",
                            "declined",
                            "expired",
                        ],
                    },
                    "source": {"type": "string", "enum": ["dashboard", "api", "legacy", "public"]},
                    "version": {"type": "integer", "minimum": 1},
                },
                "additionalProperties": False,
            },
            "AppointmentCalendarPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "AppointmentCalendarItem"),
                    },
                },
                "additionalProperties": False,
            },
            "AppointmentNotification": {
                "type": "object",
                "required": [
                    "id",
                    "appointment_id",
                    "kind",
                    "channel",
                    "locale",
                    "status",
                    "attempt_count",
                    "next_retry_at",
                    "last_attempt_at",
                    "sent_at",
                    "last_error_code",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "appointment_id": {"type": "string", "format": "uuid"},
                    "kind": {
                        "type": "string",
                        "enum": [
                            "created_confirmed",
                            "created_requested",
                            "confirmed",
                            "declined",
                            "rescheduled",
                            "cancelled",
                        ],
                    },
                    "channel": {"type": "string", "enum": ["email"]},
                    "locale": {"type": "string", "enum": ["ar", "en"]},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "sending", "sent", "exhausted"],
                    },
                    "attempt_count": {"type": "integer", "minimum": 0},
                    "next_retry_at": {"type": ["string", "null"], "format": "date-time"},
                    "last_attempt_at": {"type": ["string", "null"], "format": "date-time"},
                    "sent_at": {"type": ["string", "null"], "format": "date-time"},
                    "last_error_code": {"type": ["string", "null"]},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "AppointmentNotificationPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "AppointmentNotification"),
                    },
                },
                "additionalProperties": False,
            },
            "ProviderAssignment": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "provider_id",
                    "service_id",
                    "location_id",
                    "created_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "provider_id": {"type": "string", "format": "uuid"},
                    "service_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                    "created_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "ProviderAssignmentCreateRequest": {
                "type": "object",
                "required": ["provider_id", "service_id", "location_id"],
                "properties": {
                    "provider_id": {"type": "string", "format": "uuid"},
                    "service_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "ProviderAssignmentPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "ProviderAssignment"),
                    },
                },
                "additionalProperties": False,
            },
            "CustomerIdentityPolicy": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "mode",
                    "match_fields",
                    "allow_guest_booking",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": ["string", "null"], "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "mode": {"type": "string", "enum": ["reuse_existing", "allow_distinct"]},
                    "match_fields": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["email", "phone"]},
                    },
                    "allow_guest_booking": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 0},
                    "created_at": {"type": ["string", "null"], "format": "date-time"},
                    "updated_at": {"type": ["string", "null"], "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "CustomerIdentityPolicyPatchRequest": {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["reuse_existing", "allow_distinct"]},
                    "match_fields": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["email", "phone"]},
                    },
                    "allow_guest_booking": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "Customer": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "full_name",
                    "email",
                    "phone",
                    "preferred_locale",
                    "notes",
                    "is_active",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "format": "email"},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "preferred_locale": {"type": ["string", "null"], "enum": ["ar", "en", None]},
                    "notes": {"type": "string", "maxLength": 2000},
                    "is_active": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "CustomerCreateRequest": {
                "type": "object",
                "required": ["full_name"],
                "properties": {
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "format": "email"},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "preferred_locale": {"type": ["string", "null"], "enum": ["ar", "en", None]},
                    "notes": {"type": "string", "maxLength": 2000},
                    "is_active": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "CustomerPatchRequest": {
                "type": "object",
                "properties": {
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "format": "email"},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "preferred_locale": {"type": ["string", "null"], "enum": ["ar", "en", None]},
                    "notes": {"type": "string", "maxLength": 2000},
                    "is_active": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "CustomerPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Customer"),
                    },
                },
                "additionalProperties": False,
            },
            "WorkspaceOnboarding": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "status",
                    "current_step",
                    "selected_modules",
                    "draft_payload",
                    "confirmed_at",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": ["string", "null"], "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "status": {"type": "string", "enum": ["in_progress", "confirmed"]},
                    "current_step": {"type": "string"},
                    "selected_modules": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "draft_payload": {"type": "object"},
                    "confirmed_at": {"type": ["string", "null"], "format": "date-time"},
                    "version": {"type": "integer", "minimum": 0},
                    "created_at": {"type": ["string", "null"], "format": "date-time"},
                    "updated_at": {"type": ["string", "null"], "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "WorkspaceOnboardingPatchRequest": {
                "type": "object",
                "properties": {
                    "current_step": {"type": "string"},
                    "selected_modules": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "draft_payload": {"type": "object"},
                },
                "additionalProperties": False,
            },
            "WorkspaceOnboardingConfirmRequest": {
                "type": "object",
                "properties": {
                    "selected_modules": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "additionalProperties": False,
            },
            "ProfileOffering": {
                "type": "object",
                "required": ["profile", "locations", "services", "providers"],
                "properties": {
                    "profile": {"type": "object"},
                    "locations": {"type": "array", "items": {"type": "object"}},
                    "services": {"type": "array", "items": {"type": "object"}},
                    "providers": {"type": "array", "items": {"type": "object"}},
                },
                "additionalProperties": False,
            },
            "ApiCredentialCreateRequest": {
                "type": "object",
                "required": ["label", "scopes"],
                "properties": {
                    "label": {"type": "string", "minLength": 1, "maxLength": 120},
                    "scopes": {"type": "array", "items": {"type": "string"}},
                },
                "additionalProperties": False,
            },
            "EmptyObject": {
                "type": "object",
                "additionalProperties": False,
            },
            "WebhookEndpoint": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "label",
                    "url",
                    "event_types",
                    "status",
                    "signing_secret_prefix",
                    "signing_secret_overlap_until",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "label": {"type": "string"},
                    "url": {"type": "string", "format": "uri"},
                    "event_types": {"type": "array", "items": {"type": "string"}},
                    "status": {"type": "string", "enum": ["active", "disabled"]},
                    "signing_secret_prefix": {"type": "string"},
                    "signing_secret_overlap_until": {
                        "type": ["string", "null"],
                        "format": "date-time",
                    },
                    "signing_secret": {"type": "string"},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "WebhookEndpointPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "WebhookEndpoint"),
                    },
                },
                "additionalProperties": False,
            },
            "WebhookEndpointCreateRequest": {
                "type": "object",
                "required": ["label", "url", "event_types"],
                "properties": {
                    "label": {"type": "string", "minLength": 1, "maxLength": 80},
                    "url": {"type": "string", "format": "uri", "maxLength": 2048},
                    "event_types": {"type": "array", "items": {"type": "string"}},
                },
                "additionalProperties": False,
            },
            "WebhookEndpointUpdateRequest": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "minLength": 1, "maxLength": 80},
                    "url": {"type": "string", "format": "uri", "maxLength": 2048},
                    "event_types": {"type": "array", "items": {"type": "string"}},
                },
                "additionalProperties": False,
            },
            "WebhookDeliveryAttempt": {
                "type": "object",
                "required": [
                    "attempt_number",
                    "started_at",
                    "finished_at",
                    "response_status",
                    "error_code",
                    "duration_ms",
                    "request_id",
                ],
                "properties": {
                    "attempt_number": {"type": "integer", "minimum": 1},
                    "started_at": {"type": "string", "format": "date-time"},
                    "finished_at": {"type": "string", "format": "date-time"},
                    "response_status": {"type": ["integer", "null"]},
                    "error_code": {"type": ["string", "null"]},
                    "duration_ms": {"type": "integer", "minimum": 0},
                    "request_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "WebhookDeliverySummary": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "event_id",
                    "event_type",
                    "endpoint_id",
                    "endpoint_label",
                    "status",
                    "attempt_count",
                    "next_retry_at",
                    "last_attempt_at",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "event_id": {"type": "string", "format": "uuid"},
                    "event_type": {"type": "string"},
                    "endpoint_id": {"type": "string", "format": "uuid"},
                    "endpoint_label": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "delivering", "succeeded", "exhausted"],
                    },
                    "attempt_count": {"type": "integer", "minimum": 0},
                    "next_retry_at": {"type": ["string", "null"], "format": "date-time"},
                    "last_attempt_at": {"type": ["string", "null"], "format": "date-time"},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "WebhookDeliveryDetail": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "event_id",
                    "event_type",
                    "endpoint_id",
                    "endpoint_label",
                    "status",
                    "attempt_count",
                    "next_retry_at",
                    "last_attempt_at",
                    "created_at",
                    "updated_at",
                    "attempts",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "event_id": {"type": "string", "format": "uuid"},
                    "event_type": {"type": "string"},
                    "endpoint_id": {"type": "string", "format": "uuid"},
                    "endpoint_label": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "delivering", "succeeded", "exhausted"],
                    },
                    "attempt_count": {"type": "integer", "minimum": 0},
                    "next_retry_at": {"type": ["string", "null"], "format": "date-time"},
                    "last_attempt_at": {"type": ["string", "null"], "format": "date-time"},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                    "attempts": {
                        "type": "array",
                        "items": _ref("schemas", "WebhookDeliveryAttempt"),
                    },
                },
                "additionalProperties": False,
            },
            "WebhookDeliveryPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "WebhookDeliverySummary"),
                    },
                },
                "additionalProperties": False,
            },
        },
        "responses": {
            "ValidationError": _problem_response("Validation error.", req_id_header),
            "AuthenticationRequired": _problem_response(
                "Authentication required.",
                {
                    **req_id_header,
                    "WWW-Authenticate": _ref("headers", "WwwAuthenticate"),
                },
            ),
            "PermissionDenied": _problem_response("Permission denied.", req_id_header),
            "NotFound": _problem_response("Resource not found.", req_id_header),
            "MethodNotAllowed": _problem_response(
                "Method not allowed.",
                {**req_id_header, "Allow": _ref("headers", "Allow")},
            ),
            "Conflict": _problem_response("Conflict or invalid state transition.", req_id_header),
            "PreconditionFailed": _problem_response("Precondition failed.", req_id_header),
            "PayloadTooLarge": _problem_response("Payload too large.", req_id_header),
            "UnsupportedMediaType": _problem_response("Unsupported media type.", req_id_header),
            "PreconditionRequired": _problem_response("Precondition required.", req_id_header),
            "RateLimited": _problem_response(
                "Rate limit exceeded.",
                {**req_id_header, "Retry-After": _ref("headers", "RetryAfter")},
            ),
            "InternalError": _problem_response("Internal server error.", req_id_header),
            "ServiceUnavailable": _problem_response(
                "Service temporarily unavailable.",
                {**req_id_header, "Retry-After": _ref("headers", "RetryAfter")},
            ),
        },
    }


def _paths():
    req_id = {"Modora-Request-Id": _ref("headers", "ModoraRequestId")}
    csrf_only = [{"csrfToken": []}]
    workspace_param = (_ref("parameters", "ModoraWorkspace"),)
    schedule_parameters = (
        _path_id_param("provider_id"),
        _path_id_param("location_id"),
        *workspace_param,
    )

    idempotency_param = (_ref("parameters", "IdempotencyKey"),)
    public_slug = {
        "name": "slug",
        "in": "path",
        "required": True,
        "description": "Published profile slug.",
        "schema": {"type": "string", "minLength": 3, "maxLength": 64},
    }
    availability_query = tuple(
        {
            "name": name,
            "in": "query",
            "required": True,
            "schema": {"type": "string", "format": value_format},
        }
        for name, value_format in (
            ("service_id", "uuid"),
            ("provider_id", "uuid"),
            ("location_id", "uuid"),
            ("date", "date"),
        )
    )
    public_headers = {
        **req_id,
        "Cache-Control": {"schema": {"type": "string", "const": "no-store"}},
    }
    return {
        "/v1/openapi.json": {
            "get": _op(
                "getOpenApiDocument",
                "Retrieve the versioned OpenAPI 3.1 contract document.",
                "meta",
                {
                    "200": {
                        "description": "OpenAPI 3.1.0 document.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "400": _ref("responses", "ValidationError"),
                    "405": _ref("responses", "MethodNotAllowed"),
                },
                security=[],
            ),
        },
        "/v1/identity/registrations/request": {
            "post": _op(
                "requestRegistration",
                "Request a registration verification code.",
                "identity",
                {
                    "202": {
                        "description": "Registration request accepted.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RegistrationRequest"),
                security=[],
            ),
        },
        "/v1/identity/registrations/resend": {
            "post": _op(
                "resendRegistration",
                "Resend a registration verification code.",
                "identity",
                {
                    "202": {
                        "description": "Registration resend accepted.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RegistrationRequest"),
                security=[],
            ),
        },
        "/v1/identity/registrations/complete": {
            "post": _op(
                "completeRegistration",
                "Complete account registration with a verification code and password.",
                "identity",
                {
                    "201": {
                        "description": "Account verified and created.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RegistrationCompleteRequest"),
                security=[],
            ),
        },
        "/v1/identity/recovery/request": {
            "post": _op(
                "requestRecovery",
                "Request a password recovery verification code.",
                "identity",
                {
                    "202": {
                        "description": "Recovery request accepted.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RecoveryRequest"),
                security=csrf_only,
            ),
        },
        "/v1/identity/recovery/resend": {
            "post": _op(
                "resendRecovery",
                "Resend a password recovery verification code.",
                "identity",
                {
                    "202": {
                        "description": "Recovery resend accepted.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RecoveryRequest"),
                security=csrf_only,
            ),
        },
        "/v1/identity/recovery/complete": {
            "post": _op(
                "completeRecovery",
                "Complete password recovery and revoke existing sessions.",
                "identity",
                {
                    "200": {
                        "description": "Password updated.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StatusResponse")),
                    },
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "RecoveryCompleteRequest"),
                security=csrf_only,
            ),
        },
        "/v1/identity/sessions/csrf": {
            "get": _op(
                "getSessionCsrf",
                "Issue a CSRF token for browser session mutations.",
                "identity",
                {
                    "200": {
                        "description": "CSRF token issued.",
                        "headers": req_id,
                        "content": _json_content(
                            {
                                "type": "object",
                                "required": ["csrf_token"],
                                "properties": {"csrf_token": {"type": "string"}},
                            }
                        ),
                    },
                    **_common_error_responses(),
                },
                security=[],
            ),
        },
        "/v1/identity/sessions": {
            "post": _op(
                "createSession",
                "Sign in and establish a server-side platform session.",
                "identity",
                {
                    "200": {
                        "description": "Session established.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "SessionInfo")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "SessionCreateRequest"),
                security=csrf_only,
            ),
        },
        "/v1/identity/sessions/current": {
            "get": _op(
                "getCurrentSession",
                "Inspect the current platform session.",
                "identity",
                {
                    "200": {
                        "description": "Current session metadata.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "SessionInfo")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                security=_session_security(),
            ),
        },
        "/v1/identity/sessions/current/activity": {
            "post": _op(
                "touchCurrentSession",
                "Record activity on the current platform session.",
                "identity",
                {
                    "200": {
                        "description": "Session activity recorded.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "SessionInfo")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/identity/sessions/current/revoke": {
            "post": _op(
                "revokeCurrentSession",
                "Revoke the current platform session.",
                "identity",
                {
                    "204": {"description": "Current session revoked.", "headers": req_id},
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/identity/sessions/revoke-all": {
            "post": _op(
                "revokeAllSessions",
                "Revoke all platform sessions for the signed-in account.",
                "identity",
                {
                    "204": {"description": "All sessions revoked.", "headers": req_id},
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_mutation_error_responses(),
                },
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/workspaces": {
            "post": _op(
                "createWorkspace",
                "Provision an owned workspace for the signed-in account.",
                "workspaces",
                {
                    "201": {
                        "description": "Workspace created.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Workspace")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=idempotency_param,
                request_body=_ref("schemas", "WorkspaceCreateRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/workspaces/owned": {
            "get": _op(
                "getOwnedWorkspace",
                "Discover the workspace owned by the signed-in account.",
                "workspaces",
                {
                    "200": {
                        "description": "Owned workspace lookup result.",
                        "headers": req_id,
                        "content": _json_content(
                            {
                                "type": "object",
                                "properties": {
                                    "workspace": _ref("schemas", "Workspace"),
                                },
                            }
                        ),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                security=_session_security(),
            ),
        },
        "/v1/workspaces/current": {
            "get": _op(
                "getCurrentWorkspaceSettings",
                "Read settings for the scoped workspace (session or Bearer credential).",
                "workspaces",
                {
                    "200": {
                        "description": "Workspace settings.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "WorkspaceSettings")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=workspace_param,
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateCurrentWorkspaceSettings",
                "Update settings for the scoped workspace with ETag concurrency control.",
                "workspaces",
                {
                    "200": {
                        "description": "Updated workspace settings.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WorkspaceSettings")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IfMatch")),
                request_body=_ref("schemas", "WorkspaceSettingsUpdateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/api_credentials": {
            "get": _op(
                "listApiCredentials",
                "List workspace API credentials with cursor pagination.",
                "api_credentials",
                {
                    "200": {
                        "description": "Paginated API credentials.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ApiCredentialPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=_session_security(),
            ),
            "post": _op(
                "issueApiCredential",
                "Issue a new scoped API credential for the workspace.",
                "api_credentials",
                {
                    "201": {
                        "description": "API credential issued.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ApiCredentialIssued")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, *idempotency_param),
                request_body=_ref("schemas", "ApiCredentialCreateRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/api_credentials/self": {
            "get": _op(
                "inspectSelfApiCredential",
                "Inspect the metadata of the authenticated bearer API credential.",
                "api_credentials",
                {
                    "200": {
                        "description": "Authenticated credential metadata.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ApiCredential")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                security=[{"workspaceCredential": []}],
            ),
        },
        "/v1/api_credentials/{id}/rotate": {
            "post": _op(
                "rotateApiCredential",
                "Rotate an active workspace API credential.",
                "api_credentials",
                {
                    "200": {
                        "description": "API credential rotated.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ApiCredentialIssued")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param, *idempotency_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/api_credentials/{id}/revoke": {
            "post": _op(
                "revokeApiCredential",
                "Revoke an active workspace API credential.",
                "api_credentials",
                {
                    "200": {
                        "description": "API credential revoked.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ApiCredential")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_endpoints": {
            "get": _op(
                "listWebhookEndpoints",
                "List workspace webhook endpoints with cursor pagination.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Paginated webhook endpoints.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookEndpointPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=_session_security(),
            ),
            "post": _op(
                "createWebhookEndpoint",
                "Create a webhook endpoint and its initial signing secret.",
                "webhook_endpoints",
                {
                    "201": {
                        "description": "Webhook endpoint created.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, *idempotency_param),
                request_body=_ref("schemas", "WebhookEndpointCreateRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_endpoints/{id}": {
            "get": _op(
                "getWebhookEndpoint",
                "Read a workspace webhook endpoint.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Webhook endpoint metadata.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=_session_security(),
            ),
            "patch": _op(
                "updateWebhookEndpoint",
                "Update a workspace webhook endpoint label, URL, or event types.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Webhook endpoint updated.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                request_body=_ref("schemas", "WebhookEndpointUpdateRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_endpoints/{id}/rotate_secret": {
            "post": _op(
                "rotateWebhookSigningSecret",
                "Rotate a webhook endpoint signing secret with a 24-hour overlap window.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Signing secret rotated.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param, *idempotency_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_endpoints/{id}/disable": {
            "post": _op(
                "disableWebhookEndpoint",
                "Disable a workspace webhook endpoint.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Webhook endpoint disabled.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_endpoints/{id}/enable": {
            "post": _op(
                "enableWebhookEndpoint",
                "Enable a workspace webhook endpoint.",
                "webhook_endpoints",
                {
                    "200": {
                        "description": "Webhook endpoint enabled.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookEndpoint")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/webhook_deliveries": {
            "get": _op(
                "listWebhookDeliveries",
                "List workspace webhook deliveries with cursor pagination and filters.",
                "webhook_deliveries",
                {
                    "200": {
                        "description": "Paginated webhook deliveries.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookDeliveryPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=_session_security(),
            ),
        },
        "/v1/webhook_deliveries/{id}": {
            "get": _op(
                "getWebhookDelivery",
                "Inspect a webhook delivery and its sanitized attempt history.",
                "webhook_deliveries",
                {
                    "200": {
                        "description": "Webhook delivery detail.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "WebhookDeliveryDetail")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=_session_security(),
            ),
        },
        "/v1/webhook_deliveries/{id}/replay": {
            "post": _op(
                "replayWebhookDelivery",
                "Schedule an idempotent replay of an exhausted or succeeded webhook delivery.",
                "webhook_deliveries",
                {
                    "202": {
                        "description": "Replay scheduled.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WebhookDeliverySummary")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param, *idempotency_param),
                request_body=_ref("schemas", "EmptyObject"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/profile": {
            "get": _op(
                "getProfessionalProfile",
                "Read the workspace's professional profile (session or Bearer credential).",
                "catalog",
                {
                    "200": {
                        "description": "Workspace professional profile.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "ProfessionalProfile")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=workspace_param,
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "upsertProfessionalProfile",
                "Create or update the workspace's professional profile with ETag concurrency control.",
                "catalog",
                {
                    "200": {
                        "description": "Created or updated professional profile.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ProfessionalProfile")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "ProfessionalProfilePatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/locations": {
            "get": _op(
                "listLocations",
                "List workspace service locations with cursor pagination and filters.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of locations.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "LocationPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createLocation",
                "Create a service location in the workspace.",
                "catalog",
                {
                    "201": {
                        "description": "Location created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Location")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "LocationCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/locations/{id}": {
            "get": _op(
                "getLocation",
                "Read a workspace service location.",
                "catalog",
                {
                    "200": {
                        "description": "Service location details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Location")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateLocation",
                "Update a workspace service location with ETag concurrency control.",
                "catalog",
                {
                    "200": {
                        "description": "Updated service location.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Location")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "LocationPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/services": {
            "get": _op(
                "listServices",
                "List workspace catalog services with cursor pagination and filters.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of services.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ServicePage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createService",
                "Create a catalog service in the workspace (enforcing service_catalog capacity).",
                "catalog",
                {
                    "201": {
                        "description": "Service created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Service")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "ServiceCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/services/{id}": {
            "get": _op(
                "getService",
                "Read a workspace catalog service.",
                "catalog",
                {
                    "200": {
                        "description": "Catalog service details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Service")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateService",
                "Update a workspace catalog service with ETag concurrency control.",
                "catalog",
                {
                    "200": {
                        "description": "Updated catalog service.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Service")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "ServicePatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/schedules/{provider_id}/{location_id}": _versioned_resource_operations(
            "ProviderSchedule",
            "weekly provider hours",
            "ProviderSchedule",
            "ProviderSchedulePatch",
            schedule_parameters,
        ),
        "/v1/schedules/{provider_id}/{location_id}/breaks": _versioned_resource_operations(
            "ProviderBreaks",
            "recurring provider breaks",
            "ProviderBreaks",
            "ProviderBreaksPatch",
            schedule_parameters,
        ),
        "/v1/schedule_exceptions/{location_id}/{local_date}": _versioned_resource_operations(
            "ScheduleException",
            "a dated schedule rule",
            "ScheduleException",
            "ScheduleExceptionPatch",
            (
                _path_id_param("location_id"),
                {
                    "name": "local_date",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string", "format": "date"},
                },
                {
                    "name": "provider_id",
                    "in": "query",
                    "required": False,
                    "description": "Omit to select the location-wide holiday rule.",
                    "schema": {"type": "string", "format": "uuid"},
                },
                *workspace_param,
            ),
        ),
        "/v1/appointments": {
            "get": _op(
                "listAppointments",
                "List workspace appointments with cursor pagination and optional status filter.",
                "booking",
                {
                    "200": {
                        "description": "Paginated workspace appointments.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "description": "Optional appointment status filter.",
                        "schema": {
                            "type": "string",
                            "enum": [
                                "requested",
                                "confirmed",
                                "checked_in",
                                "completed",
                                "no_show",
                                "cancelled",
                                "declined",
                                "expired",
                            ],
                        },
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "reserveAppointment",
                "Reserve a future appointment and record the result atomically.",
                "booking",
                {
                    "201": {
                        "description": "Confirmed appointment or an exact replay of a prior reservation.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                            "Location": {"schema": {"type": "string", "format": "uri-reference"}},
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, *idempotency_param),
                request_body=_ref("schemas", "AppointmentCreateRequest"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/appointments/{id}/check_in": {
            "post": _op(
                "checkInAppointment",
                "Mark a confirmed appointment as checked in.",
                "booking",
                {
                    "200": {
                        "description": "Checked-in appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/complete": {
            "post": _op(
                "completeAppointment",
                "Mark a checked-in appointment as completed.",
                "booking",
                {
                    "200": {
                        "description": "Completed appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/notifications": {
            "get": _op(
                "listAppointmentNotifications",
                "List privacy-safe transactional notification delivery records for an appointment.",
                "booking",
                {
                    "200": {
                        "description": "Paginated notification delivery history.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentNotificationPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/no_show": {
            "post": _op(
                "markAppointmentNoShow",
                "Mark a confirmed appointment as a no-show at or after its start time.",
                "booking",
                {
                    "200": {
                        "description": "No-show appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/cancel": {
            "post": _op(
                "cancelAppointment",
                "Cancel an eligible appointment and release its availability once.",
                "booking",
                {
                    "200": {
                        "description": "Cancelled appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/reschedule": {
            "post": _op(
                "rescheduleAppointment",
                "Reschedule an eligible appointment without losing the original slot on failure.",
                "booking",
                {
                    "200": {
                        "description": "Rescheduled appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "RescheduleAppointmentRequest"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/confirm": {
            "post": _op(
                "confirmAppointment",
                "Confirm an eligible pending appointment request before its approval deadline.",
                "booking",
                {
                    "200": {
                        "description": "Confirmed appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}/decline": {
            "post": _op(
                "declineAppointment",
                "Decline an eligible pending appointment request before its approval deadline.",
                "booking",
                {
                    "200": {
                        "description": "Declined appointment or exact replay.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointments/{id}": {
            "get": _op(
                "getAppointment",
                "Read a workspace appointment snapshot.",
                "booking",
                {
                    "200": {
                        "description": "Stored appointment.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Appointment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[*_session_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointment_calendar": {
            "get": _op(
                "getAppointmentCalendar",
                "List workspace appointments chronologically within a bounded date range.",
                "booking",
                {
                    "200": {
                        "description": "Paginated appointment calendar.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentCalendarPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                    {
                        "name": "starts_from",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date-time"},
                    },
                    {
                        "name": "starts_to",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date-time"},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": [
                                "requested",
                                "confirmed",
                                "checked_in",
                                "completed",
                                "no_show",
                                "cancelled",
                                "declined",
                                "expired",
                            ],
                        },
                    },
                    *(
                        {
                            "name": field,
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "format": "uuid"},
                        }
                        for field in ("provider_id", "location_id", "service_id", "customer_id")
                    ),
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointment_offerings": {
            "get": _op(
                "listAppointmentOfferings",
                "List eligible appointment assignments with a workspace-scoped cursor.",
                "booking",
                {
                    "200": {
                        "description": "Eligible appointment offerings.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentOfferingPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "PaginationCursor")),
                security=[*_session_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/appointment_availability": {
            "get": _op(
                "getAppointmentAvailability",
                "Read advisory appointment availability for a single location-local date.",
                "booking",
                {
                    "200": {
                        "description": "Available instants with UTC and offset-bearing local timestamps.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentAvailability")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(*workspace_param, *availability_query),
                security=[*_session_security(), {"workspaceCredential": []}],
            )
        },
        "/v1/booking_policy": _versioned_resource_operations(
            "BookingPolicy",
            "appointment booking policy",
            "BookingPolicy",
            "BookingPolicyPatch",
            workspace_param,
            tag="booking",
        ),
        "/v1/appointment_buffers/{service_id}": _versioned_resource_operations(
            "AppointmentBuffer",
            "appointment service buffers",
            "AppointmentBuffer",
            "AppointmentBufferPatch",
            (_path_id_param("service_id"), *workspace_param),
            tag="booking",
        ),
        "/v1/providers": {
            "get": _op(
                "listProviders",
                "List workspace providers with cursor pagination.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of providers.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ProviderPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createProvider",
                "Create a provider in the workspace.",
                "catalog",
                {
                    "201": {
                        "description": "Provider created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Provider")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "ProviderCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/providers/{id}": {
            "get": _op(
                "getProvider",
                "Read a workspace provider.",
                "catalog",
                {
                    "200": {
                        "description": "Provider details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Provider")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateProvider",
                "Update a workspace provider with ETag concurrency control.",
                "catalog",
                {
                    "200": {
                        "description": "Updated provider.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Provider")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "ProviderPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/provider_assignments": {
            "get": _op(
                "listProviderAssignments",
                "List workspace provider assignments with cursor pagination and filters.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of provider assignments.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ProviderAssignmentPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createProviderAssignment",
                "Assign a workspace provider to a service and location.",
                "catalog",
                {
                    "201": {
                        "description": "Provider assignment created.",
                        "headers": {
                            **req_id,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ProviderAssignment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "ProviderAssignmentCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/provider_assignments/{id}": {
            "delete": _op(
                "deleteProviderAssignment",
                "Remove a workspace provider assignment.",
                "catalog",
                {
                    "204": {
                        "description": "Provider assignment deleted.",
                        "headers": req_id,
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/customer_identity_policy": {
            "get": _op(
                "getCustomerIdentityPolicy",
                "Read the workspace customer identity policy (or default v0 policy).",
                "customers",
                {
                    "200": {
                        "description": "Customer identity policy.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "CustomerIdentityPolicy")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=workspace_param,
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateCustomerIdentityPolicy",
                "Create or update the workspace customer identity policy with ETag concurrency.",
                "customers",
                {
                    "200": {
                        "description": "Updated customer identity policy.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "CustomerIdentityPolicy")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "CustomerIdentityPolicyPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/customers": {
            "get": _op(
                "listCustomers",
                "List workspace customers with cursor pagination and filters.",
                "customers",
                {
                    "200": {
                        "description": "Paginated list of customers.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "CustomerPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createCustomer",
                "Create a scoped customer contact (enforcing identity policy uniqueness).",
                "customers",
                {
                    "201": {
                        "description": "Customer created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Customer")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "CustomerCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/customers/{id}": {
            "get": _op(
                "getCustomer",
                "Read a scoped customer contact.",
                "customers",
                {
                    "200": {
                        "description": "Customer contact details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Customer")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateCustomer",
                "Update a scoped customer contact with ETag concurrency control.",
                "customers",
                {
                    "200": {
                        "description": "Updated customer contact.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Customer")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "CustomerPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/onboarding": {
            "get": _op(
                "getWorkspaceOnboarding",
                "Read workspace onboarding state (or default v0 draft).",
                "workspaces",
                {
                    "200": {
                        "description": "Workspace onboarding state.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "WorkspaceOnboarding")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=workspace_param,
                security=_session_security(),
            ),
            "patch": _op(
                "saveWorkspaceOnboardingDraft",
                "Save or resume workspace onboarding draft.",
                "workspaces",
                {
                    "200": {
                        "description": "Saved onboarding draft.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WorkspaceOnboarding")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "WorkspaceOnboardingPatchRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/onboarding/confirm": {
            "post": _op(
                "confirmWorkspaceOnboarding",
                "Confirm workspace onboarding and grant selected module entitlements.",
                "workspaces",
                {
                    "200": {
                        "description": "Onboarding confirmed.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "WorkspaceOnboarding")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "WorkspaceOnboardingConfirmRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/profile/preview": {
            "get": _op(
                "previewProfessionalProfile",
                "Preview the workspace's professional profile offering.",
                "catalog",
                {
                    "200": {
                        "description": "Assembled offering preview.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ProfileOffering")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=workspace_param,
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/profile/publish": {
            "post": _op(
                "publishProfessionalProfile",
                "Publish the workspace's professional profile.",
                "catalog",
                {
                    "200": {
                        "description": "Published professional profile.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ProfessionalProfile")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/profile/unpublish": {
            "post": _op(
                "unpublishProfessionalProfile",
                "Unpublish the workspace's professional profile back to draft.",
                "catalog",
                {
                    "200": {
                        "description": "Unpublished professional profile.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "ProfessionalProfile")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/public/profiles/{slug}/appointment_booking": {
            "get": _op(
                "getPublicBookingConfiguration",
                "Read enabled booking options for a published profile.",
                "booking",
                {
                    "200": {
                        "description": "Workspace public booking configuration.",
                        "headers": public_headers,
                        "content": _json_content(_ref("schemas", "PublicBookingConfiguration")),
                    },
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(public_slug,),
                security=[],
            )
        },
        "/v1/public/profiles/{slug}/appointment_availability": {
            "get": _op(
                "getPublicAppointmentAvailability",
                "Read advisory availability for a published offering.",
                "booking",
                {
                    "200": {
                        "description": "Available instants with their location offsets.",
                        "headers": public_headers,
                        "content": _json_content(_ref("schemas", "AppointmentAvailability")),
                    },
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(public_slug, *availability_query),
                security=[],
            )
        },
        "/v1/public/profiles/{slug}/appointments": {
            "post": _op(
                "reservePublicAppointment",
                "Reserve an appointment as a guest or as the verified account in the session.",
                "booking",
                {
                    "201": {
                        "description": "New public appointment receipt or an exact replay.",
                        "headers": {
                            **public_headers,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "PublicAppointmentReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    public_slug,
                    {
                        "name": "Idempotency-Key",
                        "in": "header",
                        "required": True,
                        "description": "Canonical UUID4 tied to one booking attempt.",
                        "schema": {
                            "type": "string",
                            "format": "uuid",
                            "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
                        },
                    },
                ),
                request_body=_ref("schemas", "PublicAppointmentCreateRequest"),
                security=[*_session_csrf_security(), *csrf_only],
            )
        },
        "/v1/public/profiles/{slug}/appointments/{id}/cancel": {
            "post": _op(
                "cancelPublicAppointment",
                "Cancel an eligible public appointment with account session or guest management code.",
                "booking",
                {
                    "200": {
                        "description": "Cancelled public appointment receipt or exact replay.",
                        "headers": {
                            **public_headers,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "PublicAppointmentReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    public_slug,
                    _path_id_param(),
                    {
                        "name": "Idempotency-Key",
                        "in": "header",
                        "required": True,
                        "description": "Canonical UUID4 tied to one cancellation attempt.",
                        "schema": {
                            "type": "string",
                            "format": "uuid",
                            "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
                        },
                    },
                ),
                request_body=_ref("schemas", "PublicCancelRequest"),
                security=[*_session_csrf_security(), *csrf_only],
            )
        },
        "/v1/public/profiles/{slug}/appointments/{id}/reschedule": {
            "post": _op(
                "reschedulePublicAppointment",
                "Reschedule an eligible public appointment with account session or guest management code.",
                "booking",
                {
                    "200": {
                        "description": "Rescheduled public appointment receipt or exact replay.",
                        "headers": {
                            **public_headers,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "PublicAppointmentReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    public_slug,
                    _path_id_param(),
                    {
                        "name": "Idempotency-Key",
                        "in": "header",
                        "required": True,
                        "description": "Canonical UUID4 tied to one reschedule attempt.",
                        "schema": {
                            "type": "string",
                            "format": "uuid",
                            "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
                        },
                    },
                ),
                request_body=_ref("schemas", "PublicRescheduleRequest"),
                security=[*_session_csrf_security(), *csrf_only],
            )
        },
        "/v1/public/profiles/{id}": {
            "get": _op(
                "getPublicProfile",
                "Unauthenticated public read of a published professional profile.",
                "catalog",
                {
                    "200": {
                        "description": "Published public profile offering.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ProfileOffering")),
                    },
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    {
                        "name": "id",
                        "in": "path",
                        "required": True,
                        "description": "Public profile slug.",
                        "schema": {"type": "string", "minLength": 3, "maxLength": 64},
                    },
                ),
            ),
        },
        "/v1/workspace_plan_access": {
            "get": _op(
                "getWorkspacePlanAccess",
                "Read workspace module entitlements and current usage limits.",
                "workspaces",
                {
                    "200": {
                        "description": "Current workspace plan access snapshot.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"),),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateWorkspacePlanAccess",
                "Update enabled status for an entitled workspace module with ETag precondition.",
                "workspaces",
                {
                    "200": {
                        "description": "Updated workspace plan access snapshot.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IfMatch"),
                ),
                request_body={"type": "object"},
                security=_session_csrf_security(),
            ),
        },
        "/v1/workspace_audit_entries": {
            "get": _op(
                "listWorkspaceAuditEntries",
                "List redacted workspace audit entries for the owning workspace session.",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated, redacted workspace audit history.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "action",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": [
                                "workspace.created",
                                "workspace.settings_updated",
                                "workspace.support_inspected",
                            ],
                        },
                    },
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                ),
                security=_session_security(),
            ),
        },
        "/v1/workspace_support_access/inspect": {
            "post": _op(
                "inspectWorkspaceSupport",
                "Execute an audited read-only support inspection with an explicit reason.",
                "workspaces",
                {
                    "200": {
                        "description": "Redacted read-only inspection summary and audit entry ID.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"),),
                request_body={
                    "type": "object",
                    "required": ["scope", "reason"],
                    "properties": {
                        "scope": {
                            "type": "string",
                            "enum": [
                                "workspace_settings",
                                "entitlements",
                                "audit_history",
                                "onboarding_status",
                            ],
                        },
                        "reason": {"type": "string", "minLength": 8, "maxLength": 500},
                    },
                    "additionalProperties": False,
                },
                security=_session_csrf_security(),
            ),
        },
        "/v1/public/offerings": {
            "get": _op(
                "listPublicOfferings",
                "Unauthenticated read of bilingual platform offerings availability.",
                "workspaces",
                {
                    "200": {
                        "description": "Public offerings with availability labels.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    **_common_error_responses(),
                },
            ),
        },
        "/v1/public/waitlist": {
            "post": _op(
                "joinPublicWaitlist",
                "Opt-in public waitlist registration for planned offerings.",
                "workspaces",
                {
                    "200": {
                        "description": "Already registered (idempotent).",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "201": {
                        "description": "Registered on waitlist.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                request_body={
                    "type": "object",
                    "required": ["email", "offering_slug", "consent"],
                    "properties": {
                        "email": {"type": "string", "format": "email"},
                        "locale": {"type": "string", "enum": ["en", "ar"]},
                        "offering_slug": {"type": "string"},
                        "consent": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
            ),
        },
        "/v1/appointments/daily_summary": {
            "get": _op(
                "getDailyAppointmentSummary",
                "Read bounded daily booking summary counts and next actions for a workspace.",
                "booking",
                {
                    "200": {
                        "description": "Daily booking counts and next actions.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "date",
                        "in": "query",
                        "required": False,
                        "description": "Local date (YYYY-MM-DD).",
                        "schema": {"type": "string", "format": "date"},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/workspace_metrics": {
            "get": _op(
                "getWorkspaceMetrics",
                "Read aggregate onboarding and first completed booking funnel metrics (zero PII).",
                "booking",
                {
                    "200": {
                        "description": "Aggregate workspace funnel metrics.",
                        "headers": req_id,
                        "content": _json_content({"type": "object"}),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"),),
                security=_session_security(),
            ),
        },
    }


def build_openapi_document():
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Modora API",
            "version": "1.0.0",
            "description": "Versioned Modora platform API contract.",
        },
        "servers": [{"url": "/"}],
        "tags": [
            {"name": "identity", "description": "Account registration, recovery, and sessions."},
            {"name": "workspaces", "description": "Workspace provisioning and settings."},
            {"name": "catalog", "description": "Professional profile and catalog management."},
            {"name": "booking", "description": "Appointment scheduling and policies."},
            {"name": "customers", "description": "Scoped customer contacts and identity rules."},
            {"name": "api_credentials", "description": "Workspace-scoped API credentials."},
            {
                "name": "webhook_endpoints",
                "description": "Workspace webhook endpoint subscriptions.",
            },
            {
                "name": "webhook_deliveries",
                "description": "Webhook delivery inspection and authorized replay.",
            },
            {"name": "meta", "description": "API contract metadata."},
        ],
        "paths": _paths(),
        "components": _components(),
    }
