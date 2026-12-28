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


def _follow_up_schemas():
    identifier = {"type": "string", "format": "uuid"}
    timestamp = {"type": "string", "format": "date-time"}
    title = {"type": "string", "minLength": 1, "maxLength": 160}
    resolution = {"type": "string", "enum": ["completed", "cancelled"]}
    fields = {
        "title": title,
        "assignee_membership_id": identifier,
        "due_local": {
            "type": "string",
            "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$",
        },
        "time_zone": {"type": "string", "minLength": 1, "maxLength": 64},
        "utc_offset_minutes": {"type": "integer", "minimum": -1440, "maximum": 1440},
    }
    properties = {
        "id": identifier,
        "workspace_id": identifier,
        "deal_id": identifier,
        "title": title,
        "assignee_membership_id": identifier,
        "assignee_label": {"type": "string"},
        "assignee_available": {"type": "boolean"},
        "due_at": timestamp,
        "workspace_time_zone": {"type": "string"},
        "status": {"type": "string", "enum": ["open", *resolution["enum"]]},
        "is_overdue": {"type": "boolean"},
        "version": {"type": "integer", "minimum": 1},
        "created_at": timestamp,
        "updated_at": timestamp,
        "resolved_at": {**timestamp, "type": ["string", "null"]},
    }
    due_pair = ["due_local", "time_zone"]
    return {
        "FollowUp": {
            "type": "object",
            "required": list(properties),
            "properties": properties,
            "additionalProperties": False,
        },
        "FollowUpPage": {
            "type": "object",
            "required": ["next", "previous", "results"],
            "properties": {
                "next": {"type": ["string", "null"], "format": "uri"},
                "previous": {"type": ["string", "null"], "format": "uri"},
                "results": {"type": "array", "items": _ref("schemas", "FollowUp")},
            },
            "additionalProperties": False,
        },
        "FollowUpCreateRequest": {
            "type": "object",
            "required": ["title", "assignee_membership_id", *due_pair],
            "properties": fields,
            "additionalProperties": False,
        },
        "FollowUpPatchRequest": {
            "oneOf": [
                {
                    "type": "object",
                    "minProperties": 1,
                    "properties": fields,
                    "dependentRequired": {
                        "due_local": ["time_zone"],
                        "time_zone": ["due_local"],
                        "utc_offset_minutes": due_pair,
                    },
                    "additionalProperties": False,
                },
                {
                    "type": "object",
                    "required": ["status"],
                    "properties": {"status": resolution},
                    "additionalProperties": False,
                },
            ],
        },
    }


def _legal_schemas():
    identifier = {"type": "string", "format": "uuid"}
    nullable_id = {"type": ["string", "null"], "format": "uuid"}
    timestamp = {"type": "string", "format": "date-time"}
    nullable_ts = {"type": ["string", "null"], "format": "date-time"}
    pos_int = {"type": "integer", "minimum": 1}
    case_status = {
        "type": "string",
        "enum": ["open", "in_progress", "on_hold", "closed", "archived"],
    }
    party_role = {
        "type": "string",
        "enum": ["client", "opposing", "witness", "counsel", "other"],
    }
    doc_visibility = {"type": "string", "enum": ["restricted", "case_team"]}
    doc_status = {"type": "string", "enum": ["active", "archived"]}
    grant_perm = {"type": "string", "enum": ["read", "manage"]}
    task_status = {
        "type": "string",
        "enum": ["todo", "in_progress", "completed", "cancelled"],
    }
    task_priority = {"type": "string", "enum": ["low", "normal", "high", "urgent"]}
    return {
        "LegalCase": {
            "type": "object",
            "required": [
                "id",
                "case_number",
                "title",
                "case_type",
                "status",
                "summary",
                "branch_id",
                "department_id",
                "lead_account_id",
                "opened_at",
                "closed_at",
                "version",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "case_number": {"type": "string"},
                "title": {"type": "string"},
                "case_type": {"type": "string"},
                "status": case_status,
                "summary": {"type": "string"},
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "lead_account_id": nullable_id,
                "opened_at": timestamp,
                "closed_at": nullable_ts,
                "version": pos_int,
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "LegalCaseCreateRequest": {
            "type": "object",
            "required": ["title", "case_type"],
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "case_type": {"type": "string", "minLength": 1, "maxLength": 48},
                "summary": {"type": "string", "maxLength": 4000},
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "lead_account_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "LegalCasePatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "case_type": {"type": "string", "minLength": 1, "maxLength": 48},
                "summary": {"type": "string", "maxLength": 4000},
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "lead_account_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "LegalCasePage": {
            "type": "object",
            "required": ["items", "next_cursor"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "LegalCase")},
                "next_cursor": {"type": ["string", "null"]},
            },
            "additionalProperties": False,
        },
        "LegalCaseParty": {
            "type": "object",
            "required": [
                "id",
                "case_id",
                "party_role",
                "display_name",
                "customer_id",
                "contact_email",
                "contact_phone",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "case_id": identifier,
                "party_role": party_role,
                "display_name": {"type": "string"},
                "customer_id": nullable_id,
                "contact_email": {"type": "string"},
                "contact_phone": {"type": "string"},
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "LegalCasePartyCreateRequest": {
            "type": "object",
            "required": ["party_role", "display_name"],
            "properties": {
                "party_role": party_role,
                "display_name": {"type": "string", "minLength": 1, "maxLength": 160},
                "customer_id": nullable_id,
                "contact_email": {"type": "string", "maxLength": 254},
                "contact_phone": {"type": "string", "maxLength": 32},
            },
            "additionalProperties": False,
        },
        "LegalCasePartyPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "party_role": party_role,
                "display_name": {"type": "string", "minLength": 1, "maxLength": 160},
                "customer_id": nullable_id,
                "contact_email": {"type": "string", "maxLength": 254},
                "contact_phone": {"type": "string", "maxLength": 32},
            },
            "additionalProperties": False,
        },
        "LegalCasePartyList": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "LegalCaseParty")},
            },
            "additionalProperties": False,
        },
        "LegalCaseDocument": {
            "type": "object",
            "required": [
                "id",
                "case_id",
                "title",
                "filename",
                "content_type",
                "size_bytes",
                "sha256_digest",
                "visibility",
                "status",
                "uploaded_by_account_id",
                "version",
                "archived_at",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "case_id": identifier,
                "title": {"type": "string"},
                "filename": {"type": "string"},
                "content_type": {"type": "string"},
                "size_bytes": pos_int,
                "sha256_digest": {"type": "string"},
                "visibility": doc_visibility,
                "status": doc_status,
                "uploaded_by_account_id": nullable_id,
                "version": pos_int,
                "archived_at": nullable_ts,
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "LegalCaseDocumentPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 160},
                "visibility": doc_visibility,
            },
            "additionalProperties": False,
        },
        "LegalCaseDocumentPage": {
            "type": "object",
            "required": ["items", "next_cursor"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "LegalCaseDocument")},
                "next_cursor": {"type": ["string", "null"]},
            },
            "additionalProperties": False,
        },
        "LegalDocumentAccessGrant": {
            "type": "object",
            "required": [
                "id",
                "document_id",
                "account_id",
                "permission",
                "granted_by_account_id",
                "created_at",
            ],
            "properties": {
                "id": identifier,
                "document_id": identifier,
                "account_id": identifier,
                "permission": grant_perm,
                "granted_by_account_id": identifier,
                "created_at": timestamp,
            },
            "additionalProperties": False,
        },
        "LegalDocumentAccessGrantCreateRequest": {
            "type": "object",
            "required": ["account_id", "permission"],
            "properties": {
                "account_id": identifier,
                "permission": grant_perm,
            },
            "additionalProperties": False,
        },
        "LegalDocumentAccessGrantList": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "LegalDocumentAccessGrant")},
            },
            "additionalProperties": False,
        },
        "LegalCaseTask": {
            "type": "object",
            "required": [
                "id",
                "case_id",
                "case_number",
                "title",
                "description",
                "priority",
                "status",
                "due_at",
                "assignee_account_id",
                "completed_at",
                "version",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "case_id": identifier,
                "case_number": {"type": "string"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "priority": task_priority,
                "status": task_status,
                "due_at": nullable_ts,
                "assignee_account_id": nullable_id,
                "completed_at": nullable_ts,
                "version": pos_int,
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "LegalCaseTaskCreateRequest": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "description": {"type": "string", "maxLength": 4000},
                "priority": task_priority,
                "due_at": nullable_ts,
                "assignee_account_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "LegalCaseTaskPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "description": {"type": "string", "maxLength": 4000},
                "priority": task_priority,
                "due_at": nullable_ts,
                "assignee_account_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "LegalCaseTaskPage": {
            "type": "object",
            "required": ["items", "next_cursor"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "LegalCaseTask")},
                "next_cursor": {"type": ["string", "null"]},
            },
            "additionalProperties": False,
        },
    }


def _legal_paths(req_id, workspace_param):
    reads = [{"platformSession": []}, {"workspaceCredential": []}]
    writes = [*_session_csrf_security(), {"workspaceCredential": []}]
    paging = (_ref("parameters", "PaginationLimit"), _ref("parameters", "PaginationCursor"))
    read_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "403": _ref("responses", "PermissionDenied"),
        "404": _ref("responses", "NotFound"),
        **_common_error_responses(),
    }
    mutation_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
        "409": _ref("responses", "Conflict"),
        **_mutation_error_responses(),
    }
    etag = {"ETag": _ref("headers", "ETag")}
    receipt = {**etag, "Idempotent-Replayed": _ref("headers", "IdempotentReplayed")}
    created_receipt = {**receipt, "Location": _ref("headers", "Location")}

    def uuid_path(name):
        return {
            "name": name,
            "in": "path",
            "required": True,
            "schema": {"type": "string", "format": "uuid"},
        }

    def query_param(name, schema):
        return {"name": name, "in": "query", "required": False, "schema": schema}

    def result(schema, description, headers=None):
        return {
            "description": description,
            "headers": {**req_id, **(headers or {})},
            "content": _json_content(_ref("schemas", schema)),
        }

    def case_action(op_id, summary):
        return {
            "post": _op(
                op_id,
                f"{summary} Bearer scope: legal_cases:write.",
                "legal",
                {
                    "200": result("LegalCase", "Updated case.", receipt),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=writes,
            ),
        }

    def task_action(op_id, summary):
        return {
            "post": _op(
                op_id,
                f"{summary} Bearer scope: legal_tasks:write.",
                "legal",
                {
                    "200": result("LegalCaseTask", "Updated case task.", receipt),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=writes,
            ),
        }

    case_status_query = query_param(
        "status",
        {"type": "string", "enum": ["open", "in_progress", "on_hold", "closed", "archived"]},
    )
    doc_status_query = query_param("status", {"type": "string", "enum": ["active", "archived"]})
    task_status_query = query_param(
        "status",
        {"type": "string", "enum": ["todo", "in_progress", "completed", "cancelled"]},
    )
    task_priority_query = query_param(
        "priority", {"type": "string", "enum": ["low", "normal", "high", "urgent"]}
    )

    return {
        "/v1/cases": {
            "get": _op(
                "listLegalCases",
                "List scoped legal cases. Bearer scope: legal_cases:read.",
                "legal",
                {"200": result("LegalCasePage", "Page of legal cases."), **read_errors},
                parameters=(
                    *workspace_param,
                    *paging,
                    case_status_query,
                    query_param("case_type", {"type": "string"}),
                    query_param("lead_account_id", {"type": "string", "format": "uuid"}),
                ),
                security=reads,
            ),
            "post": _op(
                "createLegalCase",
                "Create a legal case. Bearer scope: legal_cases:write.",
                "legal",
                {
                    "201": result("LegalCase", "Created legal case.", created_receipt),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "LegalCaseCreateRequest"),
                security=writes,
            ),
        },
        "/v1/cases/{id}": {
            "get": _op(
                "getLegalCase",
                "Read a legal case. Bearer scope: legal_cases:read.",
                "legal",
                {"200": result("LegalCase", "Legal case detail.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
            "patch": _op(
                "updateLegalCase",
                "Update a legal case. Bearer scope: legal_cases:write.",
                "legal",
                {
                    "200": result("LegalCase", "Updated legal case.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param(), _ref("parameters", "IfMatch")),
                request_body=_ref("schemas", "LegalCasePatchRequest"),
                security=writes,
            ),
        },
        "/v1/cases/{id}/start": case_action("startLegalCase", "Move a case to in_progress."),
        "/v1/cases/{id}/hold": case_action("holdLegalCase", "Place a case on hold."),
        "/v1/cases/{id}/close": case_action("closeLegalCase", "Close a case."),
        "/v1/cases/{id}/reopen": case_action("reopenLegalCase", "Reopen a closed case."),
        "/v1/cases/{id}/archive": case_action("archiveLegalCase", "Archive a case."),
        "/v1/cases/{id}/parties": {
            "get": _op(
                "listLegalCaseParties",
                "List parties on a case. Bearer scope: legal_cases:read.",
                "legal",
                {"200": result("LegalCasePartyList", "List of case parties."), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
            "post": _op(
                "addLegalCaseParty",
                "Add a party to a case. Bearer scope: legal_cases:write.",
                "legal",
                {
                    "201": result(
                        "LegalCaseParty",
                        "Created case party.",
                        {"Idempotent-Replayed": _ref("headers", "IdempotentReplayed")},
                    ),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "LegalCasePartyCreateRequest"),
                security=writes,
            ),
        },
        "/v1/cases/{case_id}/parties/{party_id}": {
            "patch": _op(
                "updateLegalCaseParty",
                "Update a case party. Bearer scope: legal_cases:write.",
                "legal",
                {"200": result("LegalCaseParty", "Updated case party."), **mutation_errors},
                parameters=(*workspace_param, uuid_path("case_id"), uuid_path("party_id")),
                request_body=_ref("schemas", "LegalCasePartyPatchRequest"),
                security=writes,
            ),
            "delete": _op(
                "removeLegalCaseParty",
                "Remove a case party. Bearer scope: legal_cases:write.",
                "legal",
                {
                    "204": {"description": "Party removed.", "headers": {**req_id}},
                    **mutation_errors,
                },
                parameters=(*workspace_param, uuid_path("case_id"), uuid_path("party_id")),
                security=writes,
            ),
        },
        "/v1/cases/{id}/documents": {
            "get": _op(
                "listLegalCaseDocuments",
                "List authorized documents for a case. Bearer scope: legal_documents:read.",
                "legal",
                {
                    "200": result("LegalCaseDocumentPage", "Page of document metadata."),
                    **read_errors,
                },
                parameters=(*workspace_param, _path_id_param(), *paging, doc_status_query),
                security=reads,
            ),
            "post": {
                "operationId": "uploadLegalCaseDocument",
                "summary": "Upload a private case document. Bearer scope: legal_documents:write.",
                "tags": ["legal"],
                "security": writes,
                "parameters": [
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "multipart/form-data": {
                            "schema": {
                                "type": "object",
                                "required": ["file", "title"],
                                "properties": {
                                    "file": {"type": "string", "format": "binary"},
                                    "title": {"type": "string", "minLength": 1, "maxLength": 160},
                                    "visibility": {
                                        "type": "string",
                                        "enum": ["restricted", "case_team"],
                                    },
                                },
                                "additionalProperties": False,
                            }
                        }
                    },
                },
                "responses": {
                    "201": result(
                        "LegalCaseDocument", "Uploaded document metadata.", created_receipt
                    ),
                    "413": _ref("responses", "PayloadTooLarge"),
                    **mutation_errors,
                },
            },
        },
        "/v1/cases/{case_id}/documents/{document_id}": {
            "get": _op(
                "getLegalCaseDocument",
                "Read document metadata. Bearer scope: legal_documents:read.",
                "legal",
                {
                    "200": result("LegalCaseDocument", "Document metadata.", etag),
                    **read_errors,
                },
                parameters=(*workspace_param, uuid_path("case_id"), uuid_path("document_id")),
                security=reads,
            ),
            "patch": _op(
                "updateLegalCaseDocument",
                "Update document metadata. Bearer scope: legal_documents:write.",
                "legal",
                {
                    "200": result("LegalCaseDocument", "Updated document metadata.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    uuid_path("case_id"),
                    uuid_path("document_id"),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "LegalCaseDocumentPatchRequest"),
                security=writes,
            ),
        },
        "/v1/cases/{case_id}/documents/{document_id}/download": {
            "get": {
                "operationId": "downloadLegalCaseDocument",
                "summary": "Download authorized private document bytes. Bearer scope: legal_documents:read.",
                "tags": ["legal"],
                "security": reads,
                "parameters": [*workspace_param, uuid_path("case_id"), uuid_path("document_id")],
                "responses": {
                    "200": {
                        "description": "Private document attachment stream.",
                        "headers": {
                            **req_id,
                            "Content-Disposition": {
                                "schema": {"type": "string"},
                                "description": "Attachment disposition with RFC 5987 filename.",
                            },
                            "X-Content-Type-Options": {
                                "schema": {"type": "string", "const": "nosniff"},
                            },
                        },
                        "content": {
                            "application/octet-stream": {
                                "schema": {"type": "string", "format": "binary"}
                            }
                        },
                    },
                    "409": _ref("responses", "Conflict"),
                    **read_errors,
                },
            },
        },
        "/v1/cases/{case_id}/documents/{document_id}/archive": {
            "post": _op(
                "archiveLegalCaseDocument",
                "Archive a private document. Bearer scope: legal_documents:write.",
                "legal",
                {
                    "200": result("LegalCaseDocument", "Archived document metadata.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    uuid_path("case_id"),
                    uuid_path("document_id"),
                    _ref("parameters", "IfMatch"),
                ),
                security=writes,
            ),
        },
        "/v1/cases/{case_id}/documents/{document_id}/grants": {
            "get": _op(
                "listLegalDocumentGrants",
                "List active document access grants. Session only (owner or manage grant).",
                "legal",
                {
                    "200": result("LegalDocumentAccessGrantList", "Active access grants."),
                    **read_errors,
                },
                parameters=(*workspace_param, uuid_path("case_id"), uuid_path("document_id")),
                security=[{"platformSession": []}],
            ),
            "post": _op(
                "createLegalDocumentGrant",
                "Grant document access to an active member. Session only (owner or manage grant).",
                "legal",
                {
                    "201": result("LegalDocumentAccessGrant", "Created access grant."),
                    **mutation_errors,
                },
                parameters=(*workspace_param, uuid_path("case_id"), uuid_path("document_id")),
                request_body=_ref("schemas", "LegalDocumentAccessGrantCreateRequest"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/cases/{case_id}/documents/{document_id}/grants/{grant_id}": {
            "delete": _op(
                "revokeLegalDocumentGrant",
                "Revoke an active document access grant. Session only (owner or manage grant).",
                "legal",
                {
                    "204": {"description": "Grant revoked.", "headers": {**req_id}},
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    uuid_path("case_id"),
                    uuid_path("document_id"),
                    uuid_path("grant_id"),
                ),
                security=_session_csrf_security(),
            ),
        },
        "/v1/cases/{id}/tasks": {
            "get": _op(
                "listLegalCaseTasks",
                "List tasks for a case. Bearer scope: legal_tasks:read.",
                "legal",
                {"200": result("LegalCaseTaskPage", "Page of case tasks."), **read_errors},
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    *paging,
                    task_status_query,
                    task_priority_query,
                ),
                security=reads,
            ),
            "post": _op(
                "createLegalCaseTask",
                "Create a task on a case. Bearer scope: legal_tasks:write.",
                "legal",
                {
                    "201": result("LegalCaseTask", "Created case task.", created_receipt),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "LegalCaseTaskCreateRequest"),
                security=writes,
            ),
        },
        "/v1/case_tasks": {
            "get": _op(
                "listWorkspaceLegalTasks",
                "List workspace legal deadline queue. Bearer scope: legal_tasks:read.",
                "legal",
                {"200": result("LegalCaseTaskPage", "Page of workspace tasks."), **read_errors},
                parameters=(
                    *workspace_param,
                    *paging,
                    task_status_query,
                    task_priority_query,
                    query_param("assigned_to_me", {"type": "boolean"}),
                    query_param("due_before", {"type": "string", "format": "date-time"}),
                    query_param("overdue", {"type": "boolean"}),
                ),
                security=reads,
            ),
        },
        "/v1/case_tasks/{id}": {
            "get": _op(
                "getLegalCaseTask",
                "Read a case task. Bearer scope: legal_tasks:read.",
                "legal",
                {"200": result("LegalCaseTask", "Case task detail.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
            "patch": _op(
                "updateLegalCaseTask",
                "Update a case task. Bearer scope: legal_tasks:write.",
                "legal",
                {
                    "200": result("LegalCaseTask", "Updated case task.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param(), _ref("parameters", "IfMatch")),
                request_body=_ref("schemas", "LegalCaseTaskPatchRequest"),
                security=writes,
            ),
        },
        "/v1/case_tasks/{id}/start": task_action(
            "startLegalCaseTask", "Move a task to in_progress."
        ),
        "/v1/case_tasks/{id}/complete": task_action(
            "completeLegalCaseTask", "Mark a task completed."
        ),
        "/v1/case_tasks/{id}/cancel": task_action("cancelLegalCaseTask", "Cancel a task."),
    }


def _orders_schemas():
    identifier = {"type": "string", "format": "uuid"}
    nullable_id = {"type": ["string", "null"], "format": "uuid"}
    timestamp = {"type": "string", "format": "date-time"}
    nullable_ts = {"type": ["string", "null"], "format": "date-time"}
    currency = {"type": "string", "pattern": "^[A-Z]{3}$"}
    nonneg_int = {"type": "integer", "minimum": 0}
    pos_int = {"type": "integer", "minimum": 1}
    menu_status_enum = {"type": "string", "enum": ["draft", "published", "archived"]}
    order_status_enum = {
        "type": "string",
        "enum": ["submitted", "confirmed", "preparing", "ready", "completed", "cancelled"],
    }
    order_source_enum = {"type": "string", "enum": ["dashboard", "api", "public"]}
    order_item_input = {
        "type": "object",
        "required": ["menu_item_id", "quantity"],
        "properties": {
            "menu_item_id": identifier,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 999},
        },
        "additionalProperties": False,
    }
    order_line_item = {
        "type": "object",
        "required": [
            "id",
            "menu_item_id",
            "name_en_snapshot",
            "name_ar_snapshot",
            "unit_price_minor_snapshot",
            "quantity",
            "line_total_minor",
            "currency",
            "sort_order",
        ],
        "properties": {
            "id": identifier,
            "menu_item_id": identifier,
            "name_en_snapshot": {"type": "string"},
            "name_ar_snapshot": {"type": "string"},
            "unit_price_minor_snapshot": nonneg_int,
            "quantity": pos_int,
            "line_total_minor": nonneg_int,
            "currency": currency,
            "sort_order": nonneg_int,
        },
        "additionalProperties": False,
    }
    return {
        "MenuItem": {
            "type": "object",
            "required": [
                "id",
                "name_en",
                "name_ar",
                "description_en",
                "description_ar",
                "category_en",
                "category_ar",
                "display_order",
                "price_minor",
                "currency",
                "status",
                "is_available",
                "location_id",
                "branch_id",
                "department_id",
                "version",
                "published_at",
                "archived_at",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "name_en": {"type": "string", "minLength": 1, "maxLength": 160},
                "name_ar": {"type": "string", "minLength": 1, "maxLength": 160},
                "description_en": {"type": "string", "maxLength": 1000},
                "description_ar": {"type": "string", "maxLength": 1000},
                "category_en": {"type": "string", "maxLength": 80},
                "category_ar": {"type": "string", "maxLength": 80},
                "display_order": nonneg_int,
                "price_minor": nonneg_int,
                "currency": currency,
                "status": menu_status_enum,
                "is_available": {"type": "boolean"},
                "location_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "version": pos_int,
                "published_at": nullable_ts,
                "archived_at": nullable_ts,
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "MenuItemCreateRequest": {
            "type": "object",
            "required": ["name_en", "name_ar", "price_minor", "currency"],
            "properties": {
                "name_en": {"type": "string", "minLength": 1, "maxLength": 160},
                "name_ar": {"type": "string", "minLength": 1, "maxLength": 160},
                "description_en": {"type": "string", "maxLength": 1000},
                "description_ar": {"type": "string", "maxLength": 1000},
                "category_en": {"type": "string", "maxLength": 80},
                "category_ar": {"type": "string", "maxLength": 80},
                "display_order": nonneg_int,
                "price_minor": nonneg_int,
                "currency": currency,
                "is_available": {"type": "boolean"},
                "location_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "MenuItemPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "name_en": {"type": "string", "minLength": 1, "maxLength": 160},
                "name_ar": {"type": "string", "minLength": 1, "maxLength": 160},
                "description_en": {"type": "string", "maxLength": 1000},
                "description_ar": {"type": "string", "maxLength": 1000},
                "category_en": {"type": "string", "maxLength": 80},
                "category_ar": {"type": "string", "maxLength": 80},
                "display_order": nonneg_int,
                "price_minor": nonneg_int,
                "currency": currency,
                "is_available": {"type": "boolean"},
                "location_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "MenuItemPage": {
            "type": "object",
            "required": ["items", "next_cursor"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "MenuItem")},
                "next_cursor": {"type": ["string", "null"]},
            },
            "additionalProperties": False,
        },
        "PublicMenuItem": {
            "type": "object",
            "required": [
                "id",
                "name_en",
                "name_ar",
                "description_en",
                "description_ar",
                "category_en",
                "category_ar",
                "display_order",
                "price_minor",
                "currency",
                "is_available",
                "location_id",
            ],
            "properties": {
                "id": identifier,
                "name_en": {"type": "string"},
                "name_ar": {"type": "string"},
                "description_en": {"type": "string"},
                "description_ar": {"type": "string"},
                "category_en": {"type": "string"},
                "category_ar": {"type": "string"},
                "display_order": nonneg_int,
                "price_minor": nonneg_int,
                "currency": currency,
                "is_available": {"type": "boolean"},
                "location_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "PublicMenuResponse": {
            "type": "object",
            "required": ["profile_slug", "currency", "items"],
            "properties": {
                "profile_slug": {"type": "string"},
                "currency": currency,
                "items": {"type": "array", "items": _ref("schemas", "PublicMenuItem")},
            },
            "additionalProperties": False,
        },
        "OrderItemInput": order_item_input,
        "OrderLineItem": order_line_item,
        "Order": {
            "type": "object",
            "required": [
                "id",
                "order_number",
                "status",
                "source",
                "currency",
                "subtotal_minor",
                "total_minor",
                "item_count",
                "customer_id",
                "guest_name",
                "guest_phone",
                "guest_email",
                "notes",
                "location_id",
                "branch_id",
                "department_id",
                "billing_record_id",
                "line_items",
                "submitted_at",
                "confirmed_at",
                "preparing_at",
                "ready_at",
                "completed_at",
                "cancelled_at",
                "cancellation_reason",
                "version",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "order_number": {"type": "string"},
                "status": order_status_enum,
                "source": order_source_enum,
                "currency": currency,
                "subtotal_minor": nonneg_int,
                "total_minor": nonneg_int,
                "item_count": pos_int,
                "customer_id": nullable_id,
                "guest_name": {"type": "string"},
                "guest_phone": {"type": "string"},
                "guest_email": {"type": "string"},
                "notes": {"type": "string"},
                "location_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "billing_record_id": nullable_id,
                "line_items": {"type": "array", "items": _ref("schemas", "OrderLineItem")},
                "submitted_at": timestamp,
                "confirmed_at": nullable_ts,
                "preparing_at": nullable_ts,
                "ready_at": nullable_ts,
                "completed_at": nullable_ts,
                "cancelled_at": nullable_ts,
                "cancellation_reason": {"type": "string"},
                "version": pos_int,
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
        "OrderCreateRequest": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 50,
                    "items": _ref("schemas", "OrderItemInput"),
                },
                "customer_id": nullable_id,
                "guest_name": {"type": "string", "maxLength": 120},
                "guest_phone": {"type": "string", "maxLength": 32},
                "guest_email": {"type": "string", "maxLength": 254},
                "notes": {"type": "string", "maxLength": 1000},
                "location_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "billing_record_id": nullable_id,
            },
            "additionalProperties": False,
        },
        "OrderCancelRequest": {
            "type": "object",
            "properties": {"reason": {"type": "string", "maxLength": 200}},
            "additionalProperties": False,
        },
        "OrderPage": {
            "type": "object",
            "required": ["items", "next_cursor"],
            "properties": {
                "items": {"type": "array", "items": _ref("schemas", "Order")},
                "next_cursor": {"type": ["string", "null"]},
            },
            "additionalProperties": False,
        },
        "PublicOrderCreateRequest": {
            "type": "object",
            "required": ["items", "guest_name"],
            "properties": {
                "items": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 50,
                    "items": _ref("schemas", "OrderItemInput"),
                },
                "guest_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "guest_phone": {"type": "string", "maxLength": 32},
                "guest_email": {"type": "string", "maxLength": 254},
                "notes": {"type": "string", "maxLength": 1000},
                "account_recovery": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        "RecoverablePublicOrderSummary": {
            "type": "object",
            "required": ["id", "order_number", "status"],
            "properties": {
                "id": identifier,
                "order_number": {"type": "string"},
                "status": order_status_enum,
            },
            "additionalProperties": False,
        },
        "RecoverablePublicOrdersResponse": {
            "type": "object",
            "required": ["results"],
            "properties": {
                "results": {
                    "type": "array",
                    "items": _ref("schemas", "RecoverablePublicOrderSummary"),
                },
            },
            "additionalProperties": False,
        },
        "PublicOrderSubmissionResponse": {
            "type": "object",
            "required": [
                "id",
                "order_number",
                "status",
                "currency",
                "subtotal_minor",
                "total_minor",
                "item_count",
                "line_items",
                "submitted_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "order_number": {"type": "string"},
                "status": order_status_enum,
                "currency": currency,
                "subtotal_minor": nonneg_int,
                "total_minor": nonneg_int,
                "item_count": pos_int,
                "line_items": {"type": "array", "items": _ref("schemas", "OrderLineItem")},
                "submitted_at": timestamp,
                "updated_at": timestamp,
                "public_status_token": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "PublicOrderStatusResponse": {
            "type": "object",
            "required": [
                "id",
                "order_number",
                "status",
                "currency",
                "subtotal_minor",
                "total_minor",
                "item_count",
                "line_items",
                "submitted_at",
                "confirmed_at",
                "preparing_at",
                "ready_at",
                "completed_at",
                "cancelled_at",
                "updated_at",
            ],
            "properties": {
                "id": identifier,
                "order_number": {"type": "string"},
                "status": order_status_enum,
                "currency": currency,
                "subtotal_minor": nonneg_int,
                "total_minor": nonneg_int,
                "item_count": pos_int,
                "line_items": {"type": "array", "items": _ref("schemas", "OrderLineItem")},
                "submitted_at": timestamp,
                "confirmed_at": nullable_ts,
                "preparing_at": nullable_ts,
                "ready_at": nullable_ts,
                "completed_at": nullable_ts,
                "cancelled_at": nullable_ts,
                "updated_at": timestamp,
            },
            "additionalProperties": False,
        },
    }


def _orders_paths(req_id, workspace_param, public_slug, public_headers):
    reads = [{"platformSession": []}, {"workspaceCredential": []}]
    writes = [*_session_csrf_security(), {"workspaceCredential": []}]
    paging = (_ref("parameters", "PaginationLimit"), _ref("parameters", "PaginationCursor"))
    read_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "403": _ref("responses", "PermissionDenied"),
        "404": _ref("responses", "NotFound"),
        **_common_error_responses(),
    }
    mutation_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
        "409": _ref("responses", "Conflict"),
        **_mutation_error_responses(),
    }
    etag = {"ETag": _ref("headers", "ETag")}
    receipt = {**etag, "Idempotent-Replayed": _ref("headers", "IdempotentReplayed")}
    created_receipt = {**receipt, "Location": _ref("headers", "Location")}
    public_order_id = {
        "name": "order_id",
        "in": "path",
        "required": True,
        "schema": {"type": "string", "format": "uuid"},
    }

    def result(schema, description, headers=None):
        return {
            "description": description,
            "headers": {**req_id, **(headers or {})},
            "content": _json_content(_ref("schemas", schema)),
        }

    def menu_action(op_id, summary):
        return {
            "post": _op(
                op_id,
                f"{summary} Bearer scope: menu:write.",
                "orders",
                {
                    "200": result("MenuItem", "Updated menu item.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param(), _ref("parameters", "IfMatch")),
                security=writes,
            ),
        }

    def order_action(op_id, summary, request_schema=None):
        kwargs = {}
        if request_schema is not None:
            kwargs["request_body"] = _ref("schemas", request_schema)
        return {
            "post": _op(
                op_id,
                f"{summary} Bearer scope: orders:write.",
                "orders",
                {
                    "200": result("Order", "Updated order.", receipt),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=writes,
                **kwargs,
            ),
        }

    return {
        "/v1/menu_items": {
            "get": _op(
                "listMenuItems",
                "List scoped menu items. Bearer scope: menu:read.",
                "orders",
                {"200": result("MenuItemPage", "Paginated menu items."), **read_errors},
                parameters=(
                    *workspace_param,
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["draft", "published", "archived"]},
                    },
                    {
                        "name": "is_available",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "boolean"},
                    },
                    *paging,
                ),
                security=reads,
            ),
            "post": _op(
                "createMenuItem",
                "Create a draft menu item. Bearer scope: menu:write.",
                "orders",
                {
                    "201": result(
                        "MenuItem",
                        "Created menu item.",
                        {**etag, "Location": _ref("headers", "Location")},
                    ),
                    **mutation_errors,
                },
                parameters=workspace_param,
                request_body=_ref("schemas", "MenuItemCreateRequest"),
                security=writes,
            ),
        },
        "/v1/menu_items/{id}": {
            "get": _op(
                "getMenuItem",
                "Read a menu item with its ETag. Bearer scope: menu:read.",
                "orders",
                {"200": result("MenuItem", "Menu item details.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
            "patch": _op(
                "updateMenuItem",
                "Update a draft or published menu item with ETag precondition. Bearer scope: menu:write.",
                "orders",
                {
                    "200": result("MenuItem", "Updated menu item.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param(), _ref("parameters", "IfMatch")),
                request_body=_ref("schemas", "MenuItemPatchRequest"),
                security=writes,
            ),
        },
        "/v1/menu_items/{id}/publish": menu_action("publishMenuItem", "Publish a draft menu item."),
        "/v1/menu_items/{id}/unpublish": menu_action(
            "unpublishMenuItem", "Unpublish a published menu item back to draft."
        ),
        "/v1/menu_items/{id}/archive": menu_action(
            "archiveMenuItem", "Archive a draft or published menu item."
        ),
        "/v1/orders": {
            "get": _op(
                "listOrders",
                "List scoped orders with prefetched snapshot line items. Bearer scope: orders:read.",
                "orders",
                {"200": result("OrderPage", "Paginated orders."), **read_errors},
                parameters=(
                    *workspace_param,
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": [
                                "submitted",
                                "confirmed",
                                "preparing",
                                "ready",
                                "completed",
                                "cancelled",
                            ],
                        },
                    },
                    *paging,
                ),
                security=reads,
            ),
            "post": _op(
                "submitOrder",
                "Submit an order with immutable price snapshots. Bearer scope: orders:write.",
                "orders",
                {
                    "201": result("Order", "Submitted order snapshot.", created_receipt),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "OrderCreateRequest"),
                security=writes,
            ),
        },
        "/v1/orders/{id}": {
            "get": _op(
                "getOrder",
                "Read an order with its snapshot line items and ETag. Bearer scope: orders:read.",
                "orders",
                {"200": result("Order", "Order details.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
        },
        "/v1/orders/{id}/confirm": order_action("confirmOrder", "Confirm a submitted order."),
        "/v1/orders/{id}/prepare": order_action(
            "prepareOrder", "Move a confirmed order to preparing."
        ),
        "/v1/orders/{id}/ready": order_action("readyOrder", "Mark a preparing order ready."),
        "/v1/orders/{id}/complete": order_action("completeOrder", "Complete a ready order."),
        "/v1/orders/{id}/cancel": order_action(
            "cancelOrder", "Cancel an order before completion.", "OrderCancelRequest"
        ),
        "/v1/public/profiles/{slug}/menu": {
            "get": _op(
                "getPublicMenu",
                "Read published menu items for a published profile.",
                "orders",
                {
                    "200": {
                        "description": "Public menu items.",
                        "headers": public_headers,
                        "content": _json_content(_ref("schemas", "PublicMenuResponse")),
                    },
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(public_slug,),
                security=[],
            ),
        },
        "/v1/public/profiles/{slug}/orders": {
            "get": _op(
                "listRecoverablePublicOrders",
                "List recent public orders linked to the signed-in verified Modora account for status recovery.",
                "orders",
                {
                    "200": {
                        "description": "Recent recoverable public orders for the signed-in account.",
                        "headers": public_headers,
                        "content": _json_content(
                            _ref("schemas", "RecoverablePublicOrdersResponse")
                        ),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(public_slug,),
                security=[{"sessionCookie": []}],
            ),
            "post": _op(
                "submitPublicOrder",
                "Submit a public guest order with a one-time status token, optionally bound to a verified Modora account for recovery.",
                "orders",
                {
                    "201": {
                        "description": "Submitted guest order snapshot.",
                        "headers": {
                            **public_headers,
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "PublicOrderSubmissionResponse")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(public_slug, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "PublicOrderCreateRequest"),
                security=[{"csrfToken": []}, {"sessionCookie": [], "csrfToken": []}],
            ),
        },
        "/v1/public/profiles/{slug}/orders/{order_id}": {
            "get": _op(
                "getPublicOrderStatus",
                "Read non-PII public order status using the one-time X-Order-Token proof header.",
                "orders",
                {
                    "200": {
                        "description": "Public order status without PII.",
                        "headers": public_headers,
                        "content": _json_content(_ref("schemas", "PublicOrderStatusResponse")),
                    },
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    public_slug,
                    public_order_id,
                    _ref("parameters", "XOrderToken"),
                ),
                security=[],
            ),
        },
        "/v1/public/profiles/{slug}/orders/{order_id}/recover": {
            "post": _op(
                "recoverPublicOrder",
                "Rotate and reissue a fresh status token for an account-bound public order.",
                "orders",
                {
                    "200": {
                        "description": "Order snapshot with a freshly rotated status token.",
                        "headers": public_headers,
                        "content": _json_content(_ref("schemas", "PublicOrderSubmissionResponse")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(public_slug, public_order_id),
                security=[{"sessionCookie": [], "csrfToken": []}],
            ),
        },
    }


def _billing_payments_schemas():
    identifier = {"type": "string", "format": "uuid"}
    nullable_id = {"type": ["string", "null"], "format": "uuid"}
    timestamp = {"type": "string", "format": "date-time"}
    nullable_ts = {"type": ["string", "null"], "format": "date-time"}
    currency = {"type": "string", "pattern": "^[A-Z]{3}$"}
    nonneg_int = {"type": "integer", "minimum": 0}
    pos_int = {"type": "integer", "minimum": 1}
    provider_enum = {"type": "string", "enum": ["sandbox", "xcash", "easy_cash"]}
    record_type_enum = {"type": "string", "enum": ["invoice", "receipt", "due", "credit_note"]}
    billing_status_enum = {
        "type": "string",
        "enum": ["draft", "issued", "partially_paid", "paid", "void"],
    }
    payable_ref_type_enum = {
        "type": ["string", "null"],
        "enum": ["appointment", "capacity_booking", "manual", None],
    }
    attempt_status_enum = {"type": "string", "enum": ["pending", "succeeded", "failed", "unknown"]}
    reconciliation_status_enum = {
        "type": "string",
        "enum": ["none", "late_payment_review_required", "resolved"],
    }
    refund_reason_enum = {
        "type": "string",
        "enum": ["customer_request", "duplicate", "late_payment", "service_cancelled", "other"],
    }
    refund_status_enum = {"type": "string", "enum": ["pending", "succeeded", "failed", "unknown"]}

    line_item_input = {
        "type": "object",
        "required": ["description", "quantity", "unit_amount_minor"],
        "properties": {
            "description": {"type": "string", "minLength": 1, "maxLength": 200},
            "quantity": pos_int,
            "unit_amount_minor": nonneg_int,
        },
        "additionalProperties": False,
    }
    line_item = {
        "type": "object",
        "required": [
            "id",
            "description",
            "quantity",
            "unit_amount_minor",
            "line_total_minor",
            "sort_order",
        ],
        "properties": {
            "id": identifier,
            "description": {"type": "string"},
            "quantity": pos_int,
            "unit_amount_minor": nonneg_int,
            "line_total_minor": nonneg_int,
            "sort_order": nonneg_int,
        },
        "additionalProperties": False,
    }
    billing_record_props = {
        "id": identifier,
        "record_type": record_type_enum,
        "invoice_number": {"type": ["string", "null"]},
        "status": billing_status_enum,
        "currency": currency,
        "subtotal_minor": nonneg_int,
        "tax_minor": nonneg_int,
        "discount_minor": nonneg_int,
        "total_minor": nonneg_int,
        "paid_minor": nonneg_int,
        "refunded_minor": nonneg_int,
        "balance_due_minor": nonneg_int,
        "customer_id": nullable_id,
        "branch_id": nullable_id,
        "department_id": nullable_id,
        "payable_ref_type": payable_ref_type_enum,
        "payable_ref_id": nullable_id,
        "due_at": nullable_ts,
        "issued_at": nullable_ts,
        "voided_at": nullable_ts,
        "version": pos_int,
        "line_items": {"type": "array", "items": line_item},
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    provider_capability = {
        "type": "object",
        "required": ["provider", "verification_status", "supported_capabilities", "enabled"],
        "properties": {
            "provider": provider_enum,
            "verification_status": {
                "type": "string",
                "enum": ["sandbox_verified", "unverified_pending_official_docs"],
            },
            "supported_capabilities": {"type": "array", "items": {"type": "string"}},
            "enabled": {"type": "boolean"},
        },
        "additionalProperties": False,
    }
    gateway_config_props = {
        "id": identifier,
        "provider": provider_enum,
        "merchant_ref": {"type": "string", "minLength": 1, "maxLength": 128},
        "label": {"type": "string", "minLength": 1, "maxLength": 80},
        "is_active": {"type": "boolean"},
        "is_default": {"type": "boolean"},
        "has_credentials": {"type": "boolean"},
        "webhook_secret_prefix": {"type": "string"},
        "version": pos_int,
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    attempt_props = {
        "id": identifier,
        "billing_record_id": identifier,
        "gateway_config_id": identifier,
        "provider": provider_enum,
        "merchant_ref": {"type": "string"},
        "internal_reference": {"type": "string"},
        "provider_tx_ref": {"type": ["string", "null"]},
        "amount_minor": pos_int,
        "currency": currency,
        "status": attempt_status_enum,
        "reconciliation_status": reconciliation_status_enum,
        "checkout_url": {"type": ["string", "null"], "format": "uri"},
        "failure_code": {"type": ["string", "null"]},
        "version": pos_int,
        "initiated_at": timestamp,
        "settled_at": nullable_ts,
        "failed_at": nullable_ts,
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    refund_props = {
        "id": identifier,
        "payment_attempt_id": identifier,
        "billing_record_id": identifier,
        "provider": provider_enum,
        "merchant_ref": {"type": "string"},
        "internal_reference": {"type": "string"},
        "provider_refund_ref": {"type": ["string", "null"]},
        "amount_minor": pos_int,
        "currency": currency,
        "reason_code": refund_reason_enum,
        "status": refund_status_enum,
        "failure_code": {"type": ["string", "null"]},
        "created_at": timestamp,
        "settled_at": nullable_ts,
        "failed_at": nullable_ts,
        "updated_at": timestamp,
    }
    return {
        "BillingLineItem": line_item,
        "BillingLineItemInput": line_item_input,
        "BillingRecord": {
            "type": "object",
            "required": list(billing_record_props),
            "properties": billing_record_props,
            "additionalProperties": False,
        },
        "BillingRecordPage": {
            "type": "object",
            "required": ["next", "previous", "results"],
            "properties": {
                "next": {"type": ["string", "null"], "format": "uri"},
                "previous": {"type": ["string", "null"], "format": "uri"},
                "results": {"type": "array", "items": _ref("schemas", "BillingRecord")},
            },
            "additionalProperties": False,
        },
        "BillingRecordCreateRequest": {
            "type": "object",
            "required": ["record_type", "currency", "line_items"],
            "properties": {
                "record_type": record_type_enum,
                "currency": currency,
                "tax_minor": nonneg_int,
                "discount_minor": nonneg_int,
                "customer_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "payable_ref_type": payable_ref_type_enum,
                "payable_ref_id": nullable_id,
                "due_at": nullable_ts,
                "line_items": {"type": "array", "items": _ref("schemas", "BillingLineItemInput")},
            },
            "additionalProperties": False,
        },
        "BillingRecordPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "tax_minor": nonneg_int,
                "discount_minor": nonneg_int,
                "customer_id": nullable_id,
                "branch_id": nullable_id,
                "department_id": nullable_id,
                "due_at": nullable_ts,
                "line_items": {"type": "array", "items": _ref("schemas", "BillingLineItemInput")},
            },
            "additionalProperties": False,
        },
        "PaymentProviderCapability": provider_capability,
        "MerchantGatewayConfig": {
            "type": "object",
            "required": list(gateway_config_props),
            "properties": gateway_config_props,
            "additionalProperties": False,
        },
        "PaymentGatewayListResponse": {
            "type": "object",
            "required": ["providers", "items"],
            "properties": {
                "providers": {
                    "type": "array",
                    "items": _ref("schemas", "PaymentProviderCapability"),
                },
                "items": {"type": "array", "items": _ref("schemas", "MerchantGatewayConfig")},
            },
            "additionalProperties": False,
        },
        "MerchantGatewayConfigCreateRequest": {
            "type": "object",
            "required": ["provider", "merchant_ref", "label", "credentials", "webhook_secret"],
            "properties": {
                "provider": provider_enum,
                "merchant_ref": {"type": "string", "minLength": 1, "maxLength": 128},
                "label": {"type": "string", "minLength": 1, "maxLength": 80},
                "credentials": {"type": "object"},
                "webhook_secret": {"type": "string", "minLength": 16},
                "is_default": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        "MerchantGatewayConfigPatchRequest": {
            "type": "object",
            "minProperties": 1,
            "properties": {
                "label": {"type": "string", "minLength": 1, "maxLength": 80},
                "is_active": {"type": "boolean"},
                "is_default": {"type": "boolean"},
                "credentials": {"type": "object"},
                "webhook_secret": {"type": "string", "minLength": 16},
            },
            "additionalProperties": False,
        },
        "PaymentCheckoutRequest": {
            "type": "object",
            "required": ["billing_record_id"],
            "properties": {
                "billing_record_id": identifier,
                "gateway_config_id": identifier,
                "amount_minor": pos_int,
                "return_url": {"type": "string", "format": "uri", "maxLength": 2048},
            },
            "additionalProperties": False,
        },
        "PaymentAttempt": {
            "type": "object",
            "required": list(attempt_props),
            "properties": attempt_props,
            "additionalProperties": False,
        },
        "PaymentAttemptPage": {
            "type": "object",
            "required": ["next", "previous", "results"],
            "properties": {
                "next": {"type": ["string", "null"], "format": "uri"},
                "previous": {"type": ["string", "null"], "format": "uri"},
                "results": {"type": "array", "items": _ref("schemas", "PaymentAttempt")},
            },
            "additionalProperties": False,
        },
        "PaymentWebhookAck": {
            "type": "object",
            "required": ["received", "deduplicated", "outcome"],
            "properties": {
                "received": {"type": "boolean"},
                "deduplicated": {"type": "boolean"},
                "outcome": {
                    "type": "string",
                    "enum": ["applied", "late_payment_flagged", "ignored_terminal"],
                },
            },
            "additionalProperties": False,
        },
        "ResolveReconciliationRequest": {
            "type": "object",
            "properties": {
                "resolution_code": {
                    "type": "string",
                    "enum": ["manual_credit", "refunded", "other"],
                },
            },
            "additionalProperties": False,
        },
        "RefundCreateRequest": {
            "type": "object",
            "required": ["reason_code"],
            "properties": {
                "amount_minor": pos_int,
                "reason_code": refund_reason_enum,
            },
            "additionalProperties": False,
        },
        "Refund": {
            "type": "object",
            "required": list(refund_props),
            "properties": refund_props,
            "additionalProperties": False,
        },
        "RefundPage": {
            "type": "object",
            "required": ["next", "previous", "results"],
            "properties": {
                "next": {"type": ["string", "null"], "format": "uri"},
                "previous": {"type": ["string", "null"], "format": "uri"},
                "results": {"type": "array", "items": _ref("schemas", "Refund")},
            },
            "additionalProperties": False,
        },
    }


def _billing_payments_paths(req_id, workspace_param):
    reads = [*_session_security(), {"workspaceCredential": []}]
    writes = [*_session_csrf_security(), {"workspaceCredential": []}]
    etag = {**req_id, "ETag": _ref("headers", "ETag")}
    receipt = {**etag, "Idempotent-Replayed": _ref("headers", "IdempotentReplayed")}
    read_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
        **_common_error_responses(),
    }
    mutation_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
        "409": _ref("responses", "Conflict"),
        **_mutation_error_responses(),
    }
    paging = (
        {
            "name": "limit",
            "in": "query",
            "required": False,
            "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
        },
        {
            "name": "cursor",
            "in": "query",
            "required": False,
            "schema": {"type": "string"},
        },
    )
    not_implemented = _problem_response(
        "Payment gateway contract unverified pending official docs."
    )

    def result(schema, description, headers=req_id):
        return {
            "description": description,
            "headers": headers,
            "content": _json_content(_ref("schemas", schema)),
        }

    return {
        "/v1/billing_records": {
            "get": _op(
                "listBillingRecords",
                "List scoped billing records. Bearer scope: billing:read.",
                "billing",
                {"200": result("BillingRecordPage", "Paginated billing records."), **read_errors},
                parameters=(
                    *workspace_param,
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["draft", "issued", "partially_paid", "paid", "void"],
                        },
                    },
                    {
                        "name": "record_type",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["invoice", "receipt", "due", "credit_note"],
                        },
                    },
                    {
                        "name": "customer_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    *paging,
                ),
                security=reads,
            ),
            "post": _op(
                "createBillingRecord",
                "Create a draft billing record. Bearer scope: billing:write.",
                "billing",
                {
                    "201": result("BillingRecord", "Created draft billing record.", receipt),
                    "200": result("BillingRecord", "Replayed draft billing record.", receipt),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "BillingRecordCreateRequest"),
                security=writes,
            ),
        },
        "/v1/billing_records/{id}": {
            "get": _op(
                "getBillingRecord",
                "Read a billing record with its ETag. Bearer scope: billing:read.",
                "billing",
                {"200": result("BillingRecord", "Billing record details.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
            "patch": _op(
                "updateBillingRecord",
                "Update a draft billing record with ETag precondition. Bearer scope: billing:write.",
                "billing",
                {
                    "200": result("BillingRecord", "Updated draft billing record.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "BillingRecordPatchRequest"),
                security=writes,
            ),
        },
        "/v1/billing_records/{id}/issue": {
            "post": _op(
                "issueBillingRecord",
                "Issue a draft billing record and assign its sequential invoice number. Bearer scope: billing:write.",
                "billing",
                {
                    "200": result("BillingRecord", "Issued billing record.", receipt),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IdempotencyKey"),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=writes,
            ),
        },
        "/v1/billing_records/{id}/void": {
            "post": _op(
                "voidBillingRecord",
                "Void an unpaid draft or issued billing record. Bearer scope: billing:write.",
                "billing",
                {
                    "200": result("BillingRecord", "Voided billing record.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=writes,
            ),
        },
        "/v1/payment_gateways": {
            "get": _op(
                "listPaymentGateways",
                "List provider capabilities and workspace gateway configs without secrets. Bearer scope: payments:read.",
                "payments",
                {
                    "200": result("PaymentGatewayListResponse", "Providers and merchant configs."),
                    **read_errors,
                },
                parameters=(*workspace_param,),
                security=reads,
            ),
            "post": _op(
                "createPaymentGateway",
                "Create a workspace merchant gateway configuration (owner-only). Bearer scope: payments:write.",
                "payments",
                {
                    "201": result("MerchantGatewayConfig", "Created gateway configuration.", etag),
                    **mutation_errors,
                },
                parameters=(*workspace_param,),
                request_body=_ref("schemas", "MerchantGatewayConfigCreateRequest"),
                security=writes,
            ),
        },
        "/v1/payment_gateways/{id}": {
            "patch": _op(
                "updatePaymentGateway",
                "Update or rotate a workspace merchant gateway configuration (owner-only). Bearer scope: payments:write.",
                "payments",
                {
                    "200": result("MerchantGatewayConfig", "Updated gateway configuration.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "MerchantGatewayConfigPatchRequest"),
                security=writes,
            ),
        },
        "/v1/payments/checkout": {
            "post": _op(
                "initiatePaymentCheckout",
                "Initiate a provider-neutral checkout attempt for an issued billing record. Bearer scope: payments:write.",
                "payments",
                {
                    "201": result("PaymentAttempt", "Created payment attempt.", receipt),
                    "200": result("PaymentAttempt", "Replayed payment attempt.", receipt),
                    "501": not_implemented,
                    **mutation_errors,
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "PaymentCheckoutRequest"),
                security=writes,
            ),
        },
        "/v1/payments/attempts": {
            "get": _op(
                "listPaymentAttempts",
                "List scoped payment attempts. Bearer scope: payments:read.",
                "payments",
                {"200": result("PaymentAttemptPage", "Paginated payment attempts."), **read_errors},
                parameters=(
                    *workspace_param,
                    {
                        "name": "billing_record_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["pending", "succeeded", "failed", "unknown"],
                        },
                    },
                    {
                        "name": "reconciliation_status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["none", "late_payment_review_required", "resolved"],
                        },
                    },
                    *paging,
                ),
                security=reads,
            ),
        },
        "/v1/payments/attempts/{id}": {
            "get": _op(
                "getPaymentAttempt",
                "Read a single payment attempt with its ETag. Bearer scope: payments:read.",
                "payments",
                {"200": result("PaymentAttempt", "Payment attempt details.", etag), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
        },
        "/v1/payments/attempts/{id}/reconcile": {
            "post": _op(
                "reconcilePaymentAttempt",
                "Manually reconcile a pending or unknown payment attempt with its original gateway. Bearer scope: payments:write.",
                "payments",
                {
                    "200": result("PaymentAttempt", "Reconciled payment attempt.", etag),
                    "501": not_implemented,
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param()),
                request_body=_ref("schemas", "EmptyObject"),
                security=writes,
            ),
        },
        "/v1/payments/attempts/{id}/resolve_reconciliation": {
            "post": _op(
                "resolvePaymentReconciliation",
                "Resolve a late-payment reconciliation review flag. Bearer scope: payments:write.",
                "payments",
                {
                    "200": result("PaymentAttempt", "Resolved payment attempt.", etag),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "ResolveReconciliationRequest"),
                security=writes,
            ),
        },
        "/v1/payments/attempts/{id}/refunds": {
            "post": _op(
                "createPaymentRefund",
                "Initiate a full or partial refund bound to the original gateway and merchant (owner-only). Bearer scope: payments:refund.",
                "payments",
                {
                    "201": result("Refund", "Created refund.", receipt),
                    "200": result("Refund", "Replayed refund.", receipt),
                    "501": not_implemented,
                    **mutation_errors,
                },
                parameters=(
                    *workspace_param,
                    _path_id_param(),
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "RefundCreateRequest"),
                security=writes,
            ),
        },
        "/v1/payments/refunds": {
            "get": _op(
                "listPaymentRefunds",
                "List scoped payment refunds. Bearer scope: payments:read.",
                "payments",
                {"200": result("RefundPage", "Paginated refunds."), **read_errors},
                parameters=(
                    *workspace_param,
                    {
                        "name": "payment_attempt_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "billing_record_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["pending", "succeeded", "failed", "unknown"],
                        },
                    },
                    *paging,
                ),
                security=reads,
            ),
        },
        "/v1/payments/refunds/{id}": {
            "get": _op(
                "getPaymentRefund",
                "Read a single payment refund. Bearer scope: payments:read.",
                "payments",
                {"200": result("Refund", "Refund details."), **read_errors},
                parameters=(*workspace_param, _path_id_param()),
                security=reads,
            ),
        },
        "/v1/payments/refunds/{id}/reconcile": {
            "post": _op(
                "reconcilePaymentRefund",
                "Verify a refund with its original payment gateway. Bearer scope: payments:refund.",
                "payments",
                {
                    "200": result("Refund", "Current refund status, including uncertain outcomes."),
                    "501": not_implemented,
                    "504": _problem_response("The gateway timed out while verifying the refund."),
                    **mutation_errors,
                },
                parameters=(*workspace_param, _path_id_param()),
                request_body=_ref("schemas", "EmptyObject"),
                security=writes,
            ),
        },
        "/v1/payment_webhooks/{provider}/{config_id}": {
            "post": _op(
                "receivePaymentWebhook",
                "Public signature-verified inbound payment provider webhook receiver.",
                "payments",
                {
                    "200": result("PaymentWebhookAck", "Webhook accepted or deduplicated."),
                    "400": _ref("responses", "ValidationError"),
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "429": _ref("responses", "RateLimited"),
                    "501": not_implemented,
                },
                parameters=(
                    {
                        "name": "provider",
                        "in": "path",
                        "required": True,
                        "schema": {
                            "type": "string",
                            "enum": ["sandbox", "xcash", "easy_cash"],
                        },
                    },
                    _path_id_param("config_id"),
                ),
                request_body={"type": "object"},
                security=[],
            ),
        },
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
            "XOrderToken": {
                "name": "X-Order-Token",
                "in": "header",
                "required": True,
                "description": "One-time public order status proof token.",
                "schema": {"type": "string", "minLength": 1},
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
            "Location": {
                "description": "URI of the resource created by the request.",
                "schema": {"type": "string", "format": "uri-reference"},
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
            **_follow_up_schemas(),
            **_billing_payments_schemas(),
            **_orders_schemas(),
            **_legal_schemas(),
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
            "BookableResource": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "location_id",
                    "name",
                    "code",
                    "resource_type",
                    "description",
                    "status",
                    "branch_id",
                    "department_id",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                    "name": _ref("schemas", "BilingualText"),
                    "code": {"type": "string", "minLength": 1, "maxLength": 32},
                    "resource_type": {
                        "type": "string",
                        "enum": ["room", "court", "equipment", "chair", "bay", "table", "other"],
                    },
                    "description": _ref("schemas", "BilingualText"),
                    "status": {"type": "string", "enum": ["active", "inactive", "archived"]},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "BookableResourceCreateRequest": {
                "type": "object",
                "required": ["location_id", "name", "code", "resource_type"],
                "properties": {
                    "location_id": {"type": "string", "format": "uuid"},
                    "name": _ref("schemas", "BilingualText"),
                    "code": {"type": "string", "minLength": 1, "maxLength": 32},
                    "resource_type": {
                        "type": "string",
                        "enum": ["room", "court", "equipment", "chair", "bay", "table", "other"],
                    },
                    "description": _ref("schemas", "BilingualText"),
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "BookableResourcePatchRequest": {
                "type": "object",
                "properties": {
                    "location_id": {"type": "string", "format": "uuid"},
                    "name": _ref("schemas", "BilingualText"),
                    "code": {"type": "string", "minLength": 1, "maxLength": 32},
                    "resource_type": {
                        "type": "string",
                        "enum": ["room", "court", "equipment", "chair", "bay", "table", "other"],
                    },
                    "description": _ref("schemas", "BilingualText"),
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "BookableResourcePage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "BookableResource"),
                    },
                },
                "additionalProperties": False,
            },
            "Occurrence": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "service_id",
                    "service_name",
                    "location_id",
                    "location_name",
                    "provider_id",
                    "provider_name",
                    "title",
                    "code",
                    "time_zone",
                    "starts_at",
                    "ends_at",
                    "local_starts_at",
                    "local_ends_at",
                    "total_capacity",
                    "reserved_quantity",
                    "remaining_capacity",
                    "status",
                    "is_public",
                    "branch_id",
                    "department_id",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "service_id": {"type": "string", "format": "uuid"},
                    "service_name": _ref("schemas", "BilingualText"),
                    "location_id": {"type": "string", "format": "uuid"},
                    "location_name": _ref("schemas", "BilingualText"),
                    "provider_id": {"type": ["string", "null"], "format": "uuid"},
                    "provider_name": {
                        "anyOf": [_ref("schemas", "BilingualText"), {"type": "null"}]
                    },
                    "title": _ref("schemas", "BilingualText"),
                    "code": {"type": ["string", "null"], "minLength": 1, "maxLength": 32},
                    "time_zone": {"type": "string", "minLength": 1, "maxLength": 64},
                    "starts_at": {"type": "string", "format": "date-time"},
                    "ends_at": {"type": "string", "format": "date-time"},
                    "local_starts_at": {"type": "string", "format": "date-time"},
                    "local_ends_at": {"type": "string", "format": "date-time"},
                    "total_capacity": {"type": "integer", "minimum": 1, "maximum": 100000},
                    "reserved_quantity": {"type": "integer", "minimum": 0, "maximum": 100000},
                    "remaining_capacity": {"type": "integer", "minimum": 0, "maximum": 100000},
                    "status": {"type": "string", "enum": ["scheduled", "closed", "cancelled"]},
                    "is_public": {"type": "boolean"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "OccurrenceCreateRequest": {
                "type": "object",
                "required": ["service_id", "location_id", "starts_at", "total_capacity"],
                "properties": {
                    "service_id": {"type": "string", "format": "uuid"},
                    "location_id": {"type": "string", "format": "uuid"},
                    "provider_id": {"type": ["string", "null"], "format": "uuid"},
                    "title": _ref("schemas", "BilingualText"),
                    "code": {"type": ["string", "null"], "minLength": 1, "maxLength": 32},
                    "starts_at": {"type": "string", "format": "date-time"},
                    "ends_at": {"type": ["string", "null"], "format": "date-time"},
                    "total_capacity": {"type": "integer", "minimum": 1, "maximum": 100000},
                    "is_public": {"type": "boolean"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "OccurrencePatchRequest": {
                "type": "object",
                "properties": {
                    "location_id": {"type": "string", "format": "uuid"},
                    "provider_id": {"type": ["string", "null"], "format": "uuid"},
                    "title": _ref("schemas", "BilingualText"),
                    "code": {"type": ["string", "null"], "minLength": 1, "maxLength": 32},
                    "starts_at": {"type": "string", "format": "date-time"},
                    "ends_at": {"type": "string", "format": "date-time"},
                    "total_capacity": {"type": "integer", "minimum": 1, "maximum": 100000},
                    "is_public": {"type": "boolean"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "OccurrencePage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "Occurrence"),
                    },
                },
                "additionalProperties": False,
            },
            "CapacityBooking": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "occurrence_id",
                    "service_id",
                    "service_name",
                    "location_id",
                    "location_name",
                    "customer_id",
                    "customer_name",
                    "quantity",
                    "status",
                    "source",
                    "hold_expires_at",
                    "confirmed_at",
                    "cancelled_at",
                    "expired_at",
                    "occurrence_starts_at",
                    "occurrence_ends_at",
                    "occurrence_local_starts_at",
                    "occurrence_local_ends_at",
                    "occurrence_time_zone",
                    "occurrence_status",
                    "occurrence_total_capacity",
                    "occurrence_reserved_quantity",
                    "occurrence_remaining_capacity",
                    "branch_id",
                    "department_id",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "occurrence_id": {"type": "string", "format": "uuid"},
                    "service_id": {"type": "string", "format": "uuid"},
                    "service_name": _ref("schemas", "BilingualText"),
                    "location_id": {"type": "string", "format": "uuid"},
                    "location_name": _ref("schemas", "BilingualText"),
                    "customer_id": {"type": "string", "format": "uuid"},
                    "customer_name": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1, "maximum": 100000},
                    "status": {
                        "type": "string",
                        "enum": ["held", "confirmed", "expired", "cancelled"],
                    },
                    "source": {"type": "string", "enum": ["dashboard", "api", "public"]},
                    "hold_expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "confirmed_at": {"type": ["string", "null"], "format": "date-time"},
                    "cancelled_at": {"type": ["string", "null"], "format": "date-time"},
                    "expired_at": {"type": ["string", "null"], "format": "date-time"},
                    "occurrence_starts_at": {"type": "string", "format": "date-time"},
                    "occurrence_ends_at": {"type": "string", "format": "date-time"},
                    "occurrence_local_starts_at": {"type": "string", "format": "date-time"},
                    "occurrence_local_ends_at": {"type": "string", "format": "date-time"},
                    "occurrence_time_zone": {"type": "string", "minLength": 1, "maxLength": 64},
                    "occurrence_status": {
                        "type": "string",
                        "enum": ["scheduled", "closed", "cancelled"],
                    },
                    "occurrence_total_capacity": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100000,
                    },
                    "occurrence_reserved_quantity": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100000,
                    },
                    "occurrence_remaining_capacity": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100000,
                    },
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "CapacityBookingCreateRequest": {
                "type": "object",
                "required": ["occurrence_id", "customer_id", "quantity"],
                "properties": {
                    "occurrence_id": {"type": "string", "format": "uuid"},
                    "customer_id": {"type": "string", "format": "uuid"},
                    "quantity": {"type": "integer", "minimum": 1, "maximum": 100000},
                    "hold_ttl_minutes": {"type": "integer", "minimum": 1, "maximum": 1440},
                },
                "additionalProperties": False,
            },
            "CapacityBookingPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "CapacityBooking"),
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
                    "resource_ids": {
                        "type": "array",
                        "items": {"type": "string", "format": "uuid"},
                        "maxItems": 10,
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
                    "resource_ids": {
                        "type": "array",
                        "items": {"type": "string", "format": "uuid"},
                        "maxItems": 10,
                        "uniqueItems": True,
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
                    "resource_ids": {
                        "type": "array",
                        "items": {"type": "string", "format": "uuid"},
                        "maxItems": 10,
                        "uniqueItems": True,
                    },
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
            "CalendarResourceSummary": {
                "type": "object",
                "required": ["id", "code", "resource_type", "name"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "code": {"type": "string", "minLength": 1, "maxLength": 32},
                    "resource_type": {
                        "type": "string",
                        "enum": ["room", "court", "equipment", "chair", "bay", "table", "other"],
                    },
                    "name": _ref("schemas", "BilingualText"),
                },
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
                    "resource_ids",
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
                    "resource_ids": {
                        "type": "array",
                        "items": {"type": "string", "format": "uuid"},
                        "maxItems": 10,
                    },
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
                    "resource_ids",
                    "resources",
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
                    "resource_ids": {
                        "type": "array",
                        "items": {"type": "string", "format": "uuid"},
                        "maxItems": 10,
                    },
                    "resources": {
                        "type": "array",
                        "items": _ref("schemas", "CalendarResourceSummary"),
                        "maxItems": 10,
                    },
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
            "DepartmentProviderAssignment": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "provider_id",
                    "branch_id",
                    "department_id",
                    "is_primary",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "provider_id": {"type": "string", "format": "uuid"},
                    "branch_id": {"type": "string", "format": "uuid"},
                    "department_id": {"type": "string", "format": "uuid"},
                    "is_primary": {"type": "boolean"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DepartmentProviderAssignmentCreateRequest": {
                "type": "object",
                "required": ["provider_id", "branch_id", "department_id"],
                "properties": {
                    "provider_id": {"type": "string", "format": "uuid"},
                    "branch_id": {"type": "string", "format": "uuid"},
                    "department_id": {"type": "string", "format": "uuid"},
                    "is_primary": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "DepartmentProviderAssignmentPatchRequest": {
                "type": "object",
                "required": ["is_primary"],
                "properties": {
                    "is_primary": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "DepartmentProviderAssignmentPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "DepartmentProviderAssignment"),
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
            "Lead": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "branch_id",
                    "department_id",
                    "full_name",
                    "email",
                    "phone",
                    "source",
                    "notes",
                    "assignee_membership_id",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "maxLength": 254},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "source": {
                        "type": "string",
                        "enum": ["manual", "referral", "website", "social", "phone", "other"],
                    },
                    "notes": {"type": ["string", "null"], "maxLength": 2000},
                    "assignee_membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "LeadReceipt": {
                "type": "object",
                "required": ["id", "workspace_id", "version", "created_at", "updated_at"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "version": {"type": "integer", "const": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "LeadCreateRequest": {
                "type": "object",
                "required": ["full_name"],
                "properties": {
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "maxLength": 254},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "source": {
                        "type": "string",
                        "enum": ["manual", "referral", "website", "social", "phone", "other"],
                    },
                    "notes": {"type": ["string", "null"], "maxLength": 2000},
                    "assignee_membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "anyOf": [{"required": ["email"]}, {"required": ["phone"]}],
                "additionalProperties": False,
            },
            "LeadPatchRequest": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "full_name": {"type": "string", "minLength": 1, "maxLength": 160},
                    "email": {"type": ["string", "null"], "maxLength": 254},
                    "phone": {"type": ["string", "null"], "maxLength": 32},
                    "source": {
                        "type": "string",
                        "enum": ["manual", "referral", "website", "social", "phone", "other"],
                    },
                    "notes": {"type": ["string", "null"], "maxLength": 2000},
                    "assignee_membership_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "LeadPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "Lead")},
                },
                "additionalProperties": False,
            },
            "Deal": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "lead_id",
                    "branch_id",
                    "department_id",
                    "assignee_membership_id",
                    "title",
                    "stage_code",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "lead_id": {"type": "string", "format": "uuid"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "assignee_membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "title": {"type": "string", "minLength": 1, "maxLength": 160},
                    "stage_code": {"type": "string", "maxLength": 48},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DealReceipt": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "lead_id",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "lead_id": {"type": "string", "format": "uuid"},
                    "version": {"type": "integer", "const": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DealMoveReceipt": {
                "type": "object",
                "required": ["id", "version", "stage_code", "updated_at"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "version": {"type": "integer", "minimum": 1},
                    "stage_code": {"type": "string", "maxLength": 48},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DealActivity": {
                "type": "object",
                "required": [
                    "id",
                    "kind",
                    "from_stage_code",
                    "to_stage_code",
                    "actor_type",
                    "actor_id",
                    "request_id",
                    "occurred_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "kind": {
                        "type": "string",
                        "enum": [
                            "created",
                            "stage_changed",
                            "follow_up_created",
                            "follow_up_updated",
                            "follow_up_completed",
                            "follow_up_cancelled",
                        ],
                    },
                    "follow_up_id": {"type": "string", "format": "uuid"},
                    "from_stage_code": {"type": ["string", "null"], "maxLength": 48},
                    "to_stage_code": {"type": ["string", "null"], "maxLength": 48},
                    "actor_type": {"type": "string", "enum": ["member", "api_credential"]},
                    "actor_id": {"type": "string", "format": "uuid"},
                    "request_id": {"type": "string", "format": "uuid"},
                    "occurred_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DealPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "Deal")},
                },
                "additionalProperties": False,
            },
            "DealActivityPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "DealActivity")},
                },
                "additionalProperties": False,
            },
            "PipelineStage": {
                "type": "object",
                "required": ["code", "label_en", "label_ar", "kind", "state", "position"],
                "properties": {
                    "code": {
                        "type": "string",
                        "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$",
                        "minLength": 1,
                        "maxLength": 48,
                    },
                    "label_en": {"type": "string", "minLength": 1, "maxLength": 80},
                    "label_ar": {"type": "string", "minLength": 1, "maxLength": 80},
                    "kind": {"type": "string", "enum": ["open", "won", "lost"]},
                    "state": {"type": "string", "enum": ["active", "archived"]},
                    "position": {"type": ["integer", "null"], "minimum": 0},
                },
                "additionalProperties": False,
            },
            "Pipeline": {
                "type": "object",
                "required": ["version", "stages"],
                "properties": {
                    "version": {"type": "integer", "minimum": 0},
                    "stages": {
                        "type": "array",
                        "items": _ref("schemas", "PipelineStage"),
                        "maxItems": 100,
                    },
                },
                "additionalProperties": False,
            },
            "PipelineUpdateReceipt": {
                "type": "object",
                "required": ["version"],
                "properties": {"version": {"type": "integer", "minimum": 1}},
                "additionalProperties": False,
            },
            "DealConvertRequest": {
                "type": "object",
                "required": ["title"],
                "properties": {"title": {"type": "string", "minLength": 1, "maxLength": 160}},
                "additionalProperties": False,
            },
            "DealStageRequest": {
                "type": "object",
                "required": ["stage_code"],
                "properties": {"stage_code": {"type": "string", "minLength": 1, "maxLength": 48}},
                "additionalProperties": False,
            },
            "PipelineUpdateRequest": {
                "type": "object",
                "required": ["stages"],
                "properties": {
                    "stages": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 50,
                        "items": {
                            "type": "object",
                            "required": ["code", "label_en", "label_ar", "state", "position"],
                            "properties": {
                                "code": {
                                    "type": "string",
                                    "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$",
                                    "minLength": 1,
                                    "maxLength": 48,
                                },
                                "label_en": {"type": "string", "minLength": 1, "maxLength": 80},
                                "label_ar": {"type": "string", "minLength": 1, "maxLength": 80},
                                "state": {"type": "string", "enum": ["active", "archived"]},
                                "position": {"type": ["integer", "null"], "minimum": 0},
                            },
                            "additionalProperties": False,
                        },
                    },
                },
                "additionalProperties": False,
            },
            "LeadAssignee": {
                "type": "object",
                "required": ["id", "label"],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "label": {"type": "string", "format": "email"},
                },
                "additionalProperties": False,
            },
            "LeadAssigneePage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "LeadAssignee"),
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
            "Membership": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "user_id",
                    "user_email",
                    "role",
                    "status",
                    "revoked_at",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "user_id": {"type": "string", "format": "uuid"},
                    "user_email": {"type": "string", "format": "email"},
                    "role": {"type": "string", "enum": ["owner", "receptionist", "provider"]},
                    "status": {"type": "string", "enum": ["active", "revoked"]},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "revoked_at": {"type": ["string", "null"], "format": "date-time"},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "MembershipPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "Membership")},
                },
                "additionalProperties": False,
            },
            "StaffInvitation": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "email",
                    "role",
                    "locale",
                    "status",
                    "delivery_state",
                    "delivery_attempt_count",
                    "sent_at",
                    "expires_at",
                    "accepted_at",
                    "revoked_at",
                    "membership_id",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "email": {"type": "string", "format": "email"},
                    "role": {"type": "string", "enum": ["receptionist", "provider"]},
                    "locale": {"type": "string", "enum": ["ar", "en"]},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "accepted", "revoked", "expired"],
                    },
                    "delivery_state": {
                        "type": "string",
                        "enum": ["pending", "sending", "sent", "exhausted", "suppressed"],
                    },
                    "delivery_attempt_count": {"type": "integer", "minimum": 0, "maximum": 5},
                    "sent_at": {"type": ["string", "null"], "format": "date-time"},
                    "expires_at": {"type": "string", "format": "date-time"},
                    "accepted_at": {"type": ["string", "null"], "format": "date-time"},
                    "revoked_at": {"type": ["string", "null"], "format": "date-time"},
                    "membership_id": {"type": ["string", "null"], "format": "uuid"},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "StaffInvitationPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "StaffInvitation")},
                },
                "additionalProperties": False,
            },
            "StaffInvitationCreate": {
                "type": "object",
                "required": ["email", "role"],
                "properties": {
                    "email": {"type": "string", "format": "email", "maxLength": 254},
                    "role": {"type": "string", "enum": ["receptionist", "provider"]},
                    "locale": {"type": "string", "enum": ["ar", "en"]},
                },
                "additionalProperties": False,
            },
            "StaffInvitationAccept": {
                "type": "object",
                "required": ["token"],
                "properties": {
                    "token": {"type": "string", "minLength": 47, "maxLength": 47},
                },
                "additionalProperties": False,
            },
            "AcceptedInvitation": {
                "type": "object",
                "required": ["membership", "workspace"],
                "properties": {
                    "membership": _ref("schemas", "Membership"),
                    "workspace": {
                        "type": "object",
                        "required": ["id", "name"],
                        "properties": {
                            "id": {"type": "string", "format": "uuid"},
                            "name": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
            "AccessibleWorkspaceItem": {
                "type": "object",
                "required": ["workspace", "membership"],
                "properties": {
                    "workspace": _ref("schemas", "Workspace"),
                    "membership": {
                        "type": "object",
                        "required": ["id", "role", "status", "created_at", "updated_at"],
                        "properties": {
                            "id": {"type": "string", "format": "uuid"},
                            "role": {
                                "type": "string",
                                "enum": ["owner", "receptionist", "provider"],
                            },
                            "status": {"type": "string", "enum": ["active"]},
                            "created_at": {"type": "string", "format": "date-time"},
                            "updated_at": {"type": "string", "format": "date-time"},
                        },
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
            "AccessibleWorkspacePage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "AccessibleWorkspaceItem"),
                    },
                },
                "additionalProperties": False,
            },
            "MembershipScopePatch": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                },
                "additionalProperties": False,
            },
            "Branch": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "name",
                    "code",
                    "status",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                    "status": {"type": "string", "enum": ["active", "archived"]},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "BranchCreate": {
                "type": "object",
                "required": ["name", "code"],
                "properties": {
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "BranchPatch": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "BranchPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "Branch")},
                },
                "additionalProperties": False,
            },
            "Department": {
                "type": "object",
                "required": [
                    "id",
                    "workspace_id",
                    "branch_id",
                    "name",
                    "code",
                    "status",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "workspace_id": {"type": "string", "format": "uuid"},
                    "branch_id": {"type": "string", "format": "uuid"},
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                    "status": {"type": "string", "enum": ["active", "archived"]},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "DepartmentCreate": {
                "type": "object",
                "required": ["branch_id", "name", "code"],
                "properties": {
                    "branch_id": {"type": "string", "format": "uuid"},
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "DepartmentPatch": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "name": {"type": "object"},
                    "code": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "DepartmentPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {"type": "array", "items": _ref("schemas", "Department")},
                },
                "additionalProperties": False,
            },
            "OpaqueBusyInterval": {
                "type": "object",
                "required": ["occupied_start", "occupied_end", "reason"],
                "properties": {
                    "occupied_start": {"type": "string", "format": "date-time"},
                    "occupied_end": {"type": "string", "format": "date-time"},
                    "reason": {"type": "string", "enum": ["unavailable"]},
                },
                "additionalProperties": False,
            },
            "CoordinatedAppointment": {
                "type": "object",
                "required": [
                    "id",
                    "service_id",
                    "status",
                    "starts_at",
                    "ends_at",
                    "occupied_start",
                    "occupied_end",
                    "local_starts_at",
                    "local_ends_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "service_id": {"type": "string", "format": "uuid"},
                    "status": {"type": "string"},
                    "starts_at": {"type": "string", "format": "date-time"},
                    "ends_at": {"type": "string", "format": "date-time"},
                    "occupied_start": {"type": "string", "format": "date-time"},
                    "occupied_end": {"type": "string", "format": "date-time"},
                    "local_starts_at": {"type": "string"},
                    "local_ends_at": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "CoordinatedDay": {
                "type": "object",
                "required": ["local_date", "effective_hours", "has_conflict"],
                "properties": {
                    "local_date": {"type": "string", "format": "date"},
                    "effective_hours": {"type": "array", "items": {"type": "object"}},
                    "has_conflict": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            "CoordinatedLocation": {
                "type": "object",
                "required": [
                    "location_id",
                    "location_name",
                    "branch_id",
                    "department_id",
                    "time_zone",
                    "days",
                    "appointments",
                ],
                "properties": {
                    "location_id": {"type": "string", "format": "uuid"},
                    "location_name": {"type": "object"},
                    "branch_id": {"type": ["string", "null"], "format": "uuid"},
                    "department_id": {"type": ["string", "null"], "format": "uuid"},
                    "time_zone": {"type": "string"},
                    "days": {"type": "array", "items": _ref("schemas", "CoordinatedDay")},
                    "appointments": {
                        "type": "array",
                        "items": _ref("schemas", "CoordinatedAppointment"),
                    },
                },
                "additionalProperties": False,
            },
            "ScheduleCoordination": {
                "type": "object",
                "required": [
                    "provider_id",
                    "provider_display_name",
                    "start_date",
                    "end_date",
                    "locations",
                    "opaque_busy_intervals",
                ],
                "properties": {
                    "provider_id": {"type": "string", "format": "uuid"},
                    "provider_display_name": {"type": "object"},
                    "start_date": {"type": "string", "format": "date"},
                    "end_date": {"type": "string", "format": "date"},
                    "locations": {
                        "type": "array",
                        "items": _ref("schemas", "CoordinatedLocation"),
                    },
                    "opaque_busy_intervals": {
                        "type": "array",
                        "items": _ref("schemas", "OpaqueBusyInterval"),
                    },
                },
                "additionalProperties": False,
            },
            "FreeBusyGrant": {
                "type": "object",
                "required": [
                    "id",
                    "source_workspace_id",
                    "target_workspace_id",
                    "direction",
                    "subject_type",
                    "subject_id",
                    "status",
                    "expires_at",
                    "accepted_at",
                    "revoked_at",
                    "version",
                    "created_at",
                    "updated_at",
                ],
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "source_workspace_id": {"type": "string", "format": "uuid"},
                    "target_workspace_id": {"type": "string", "format": "uuid"},
                    "direction": {"type": "string", "enum": ["outgoing", "incoming"]},
                    "subject_type": {"type": "string", "enum": ["provider", "resource"]},
                    "subject_id": {"type": "string", "format": "uuid"},
                    "status": {"type": "string", "enum": ["pending", "active", "revoked"]},
                    "expires_at": {"type": ["string", "null"], "format": "date-time"},
                    "accepted_at": {"type": ["string", "null"], "format": "date-time"},
                    "revoked_at": {"type": ["string", "null"], "format": "date-time"},
                    "version": {"type": "integer", "minimum": 1},
                    "created_at": {"type": "string", "format": "date-time"},
                    "updated_at": {"type": "string", "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "FreeBusyGrantCreateRequest": {
                "type": "object",
                "required": ["target_workspace_id", "subject_type", "subject_id"],
                "properties": {
                    "target_workspace_id": {"type": "string", "format": "uuid"},
                    "subject_type": {"type": "string", "enum": ["provider", "resource"]},
                    "subject_id": {"type": "string", "format": "uuid"},
                    "expires_at": {"type": ["string", "null"], "format": "date-time"},
                },
                "additionalProperties": False,
            },
            "FreeBusyGrantPage": {
                "type": "object",
                "required": ["next", "previous", "results"],
                "properties": {
                    "next": {"type": ["string", "null"], "format": "uri"},
                    "previous": {"type": ["string", "null"], "format": "uri"},
                    "results": {
                        "type": "array",
                        "items": _ref("schemas", "FreeBusyGrant"),
                    },
                },
                "additionalProperties": False,
            },
            "CrossWorkspaceFreeBusy": {
                "type": "object",
                "required": [
                    "grant_id",
                    "subject_type",
                    "subject_id",
                    "start_date",
                    "end_date",
                    "opaque_busy_intervals",
                ],
                "properties": {
                    "grant_id": {"type": "string", "format": "uuid"},
                    "subject_type": {"type": "string", "enum": ["provider", "resource"]},
                    "subject_id": {"type": "string", "format": "uuid"},
                    "start_date": {"type": "string", "format": "date"},
                    "end_date": {"type": "string", "format": "date"},
                    "opaque_busy_intervals": {
                        "type": "array",
                        "items": _ref("schemas", "OpaqueBusyInterval"),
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


def _follow_up_paths(req_id, workspace_param):
    reads = [*_session_security(), {"workspaceCredential": []}]
    writes = [*_session_csrf_security(), {"workspaceCredential": []}]
    paging = (_ref("parameters", "PaginationLimit"), _ref("parameters", "PaginationCursor"))
    detail = (_path_id_param(), *workspace_param)
    etag = {"ETag": _ref("headers", "ETag")}
    receipt = {**etag, "Idempotent-Replayed": _ref("headers", "IdempotentReplayed")}
    read_errors = {
        "401": _ref("responses", "AuthenticationRequired"),
        "404": _ref("responses", "NotFound"),
        **_common_error_responses(),
    }
    invalid_assignee = _problem_response(
        "The requested assignment is unavailable or out of scope.", req_id
    )
    invalid_time_or_assignment = {
        "description": "Unavailable assignment, nonexistent local time, or ambiguous local time.",
        "headers": req_id,
        "content": {
            "application/problem+json": {
                "schema": {
                    "anyOf": [
                        _ref("schemas", "ProblemDetail"),
                        {
                            "type": "object",
                            "required": [
                                "type",
                                "title",
                                "status",
                                "code",
                                "detail",
                                "request_id",
                                "errors",
                                "allowed_offsets",
                            ],
                            "properties": {
                                "type": {"type": "string"},
                                "title": {"type": "string"},
                                "status": {"const": 422},
                                "code": {"const": "ambiguous_local_time"},
                                "detail": {"type": "string"},
                                "request_id": {"type": "string", "format": "uuid"},
                                "errors": {"type": "array", "items": _ref("schemas", "FieldError")},
                                "allowed_offsets": {
                                    "type": "array",
                                    "minItems": 2,
                                    "maxItems": 2,
                                    "items": {"type": "integer"},
                                },
                            },
                            "additionalProperties": False,
                        },
                    ],
                },
            },
        },
    }
    mutation_errors = {
        **read_errors,
        **_mutation_error_responses(),
        "409": _ref("responses", "Conflict"),
        "422": invalid_time_or_assignment,
    }

    def result(schema, description, headers=None):
        return {
            "description": description,
            "headers": {**req_id, **(headers or {})},
            "content": _json_content(_ref("schemas", schema)),
        }

    def query(name, schema, description):
        return {"name": name, "in": "query", "schema": schema, "description": description}

    identifier = {"type": "string", "format": "uuid"}
    status = query(
        "status",
        {"type": "string", "enum": ["open", "completed", "cancelled"], "default": "open"},
        "Filter by follow-up status. Open work sorts by due time ascending.",
    )
    return {
        "/v1/follow_ups": {
            "get": _op(
                "listFollowUps",
                "Read the scoped due-work queue. Bearer scope: follow_ups:read.",
                "crm",
                {
                    "200": result("FollowUpPage", "Paginated follow-ups."),
                    **read_errors,
                    "422": invalid_assignee,
                },
                parameters=(
                    *workspace_param,
                    *paging,
                    status,
                    query(
                        "assigned_to",
                        {"type": "string", "const": "me"},
                        "Session callers only. Mutually exclusive with assignee_membership_id.",
                    ),
                    query(
                        "assignee_membership_id",
                        identifier,
                        "Filter by a currently visible and eligible assignee.",
                    ),
                    query("deal_id", identifier, "Filter by a visible deal."),
                ),
                security=reads,
            ),
        },
        "/v1/deals/{id}/follow_ups": {
            "get": _op(
                "listDealFollowUps",
                "Read a visible deal's follow-ups. Bearer scope: follow_ups:read.",
                "crm",
                {"200": result("FollowUpPage", "Paginated deal follow-ups."), **read_errors},
                parameters=(*detail, *paging, status),
                security=reads,
            ),
            "post": _op(
                "createFollowUp",
                "Assign work on a visible deal. Bearer scope: follow_ups:write.",
                "crm",
                {
                    "201": result(
                        "FollowUp",
                        "Follow-up creation receipt.",
                        {**receipt, "Location": _ref("headers", "Location")},
                    ),
                    **mutation_errors,
                },
                parameters=(*detail, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "FollowUpCreateRequest"),
                security=writes,
            ),
        },
        "/v1/deals/{id}/follow_up_assignees": {
            "get": _op(
                "listDealFollowUpAssignees",
                "Read eligible assignees for a visible deal. Bearer scope: follow_ups:write.",
                "crm",
                {
                    "200": result("LeadAssigneePage", "Paginated assignees."),
                    **read_errors,
                    "422": invalid_assignee,
                },
                parameters=(*detail, *paging),
                security=reads,
            ),
        },
        "/v1/follow_ups/{id}": {
            "get": _op(
                "getFollowUp",
                "Read a visible follow-up. Bearer scope: follow_ups:read.",
                "crm",
                {"200": result("FollowUp", "Follow-up details.", etag), **read_errors},
                parameters=detail,
                security=reads,
            ),
            "patch": _op(
                "updateFollowUp",
                "Edit or resolve a visible follow-up. Bearer scope: follow_ups:complete for completion, follow_ups:write for other changes.",
                "crm",
                {
                    "200": result("FollowUp", "Follow-up update receipt.", receipt),
                    **mutation_errors,
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                },
                parameters=(
                    *detail,
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "FollowUpPatchRequest"),
                security=writes,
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
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                        },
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
        "/v1/resources": {
            "get": _op(
                "listResources",
                "List workspace bookable resources with cursor pagination and filters.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of bookable resources.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "BookableResourcePage")),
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
                        "name": "location_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "resource_type",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": [
                                "room",
                                "court",
                                "equipment",
                                "chair",
                                "bay",
                                "table",
                                "other",
                            ],
                        },
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["active", "inactive", "archived"]},
                    },
                    {
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createResource",
                "Register an exclusive bookable resource at an active location.",
                "catalog",
                {
                    "201": {
                        "description": "Bookable resource created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "BookableResource")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "BookableResourceCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/resources/{id}": {
            "get": _op(
                "getResource",
                "Read a workspace bookable resource.",
                "catalog",
                {
                    "200": {
                        "description": "Bookable resource details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "BookableResource")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateResource",
                "Update a workspace bookable resource with ETag concurrency control.",
                "catalog",
                {
                    "200": {
                        "description": "Updated bookable resource.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "BookableResource")),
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
                request_body=_ref("schemas", "BookableResourcePatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/resources/{id}/activate": {
            "post": _op(
                "activateResource",
                "Activate an inactive bookable resource whose location and scope are active.",
                "catalog",
                {
                    "200": {
                        "description": "Activated bookable resource.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "BookableResource")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/resources/{id}/deactivate": {
            "post": _op(
                "deactivateResource",
                "Temporarily deactivate an active bookable resource.",
                "catalog",
                {
                    "200": {
                        "description": "Deactivated bookable resource.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "BookableResource")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/resources/{id}/archive": {
            "post": _op(
                "archiveResource",
                "Permanently archive a bookable resource.",
                "catalog",
                {
                    "200": {
                        "description": "Archived bookable resource.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "BookableResource")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/occurrences": {
            "get": _op(
                "listOccurrences",
                "List workspace capacity occurrences in chronological order with cursor pagination and filters.",
                "booking",
                {
                    "200": {
                        "description": "Paginated capacity occurrences.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "OccurrencePage")),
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
                        "name": "service_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "location_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "provider_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["scheduled", "closed", "cancelled"]},
                    },
                    {
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "starts_from",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "date-time"},
                    },
                    {
                        "name": "starts_to",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "date-time"},
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createOccurrence",
                "Create a scheduled capacity occurrence for a capacity service.",
                "booking",
                {
                    "201": {
                        "description": "Created capacity occurrence.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Occurrence")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "OccurrenceCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/occurrences/{id}": {
            "get": _op(
                "getOccurrence",
                "Read a workspace capacity occurrence.",
                "booking",
                {
                    "200": {
                        "description": "Capacity occurrence details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Occurrence")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateOccurrence",
                "Update a workspace capacity occurrence with ETag concurrency control.",
                "booking",
                {
                    "200": {
                        "description": "Updated capacity occurrence.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Occurrence")),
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
                request_body=_ref("schemas", "OccurrencePatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/occurrences/{id}/close": {
            "post": _op(
                "closeOccurrence",
                "Close a scheduled capacity occurrence to stop new reservations.",
                "booking",
                {
                    "200": {
                        "description": "Closed capacity occurrence.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Occurrence")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/occurrences/{id}/reopen": {
            "post": _op(
                "reopenOccurrence",
                "Reopen a closed capacity occurrence whose service, location, provider, and scope are active.",
                "booking",
                {
                    "200": {
                        "description": "Reopened capacity occurrence.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Occurrence")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/occurrences/{id}/cancel": {
            "post": _op(
                "cancelOccurrence",
                "Permanently cancel an unreserved capacity occurrence.",
                "booking",
                {
                    "200": {
                        "description": "Cancelled capacity occurrence.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "Occurrence")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/capacity_bookings": {
            "get": _op(
                "listCapacityBookings",
                "List workspace capacity bookings with cursor pagination and filters.",
                "booking",
                {
                    "200": {
                        "description": "Paginated capacity bookings.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "CapacityBookingPage")),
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
                        "name": "occurrence_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "customer_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["held", "confirmed", "expired", "cancelled"],
                        },
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createCapacityBooking",
                "Reserve seat quantity on a scheduled occurrence with an expiring hold.",
                "booking",
                {
                    "201": {
                        "description": "Created capacity hold.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "CapacityBooking")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKey")),
                request_body=_ref("schemas", "CapacityBookingCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/capacity_bookings/{id}": {
            "get": _op(
                "getCapacityBooking",
                "Read a workspace capacity booking.",
                "booking",
                {
                    "200": {
                        "description": "Capacity booking details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "CapacityBooking")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/capacity_bookings/{id}/confirm": {
            "post": _op(
                "confirmCapacityBooking",
                "Confirm an active unexpired capacity hold atomically without double-counting seats.",
                "booking",
                {
                    "200": {
                        "description": "Confirmed capacity booking.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "CapacityBooking")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/capacity_bookings/{id}/cancel": {
            "post": _op(
                "cancelCapacityBooking",
                "Release an active capacity hold or cancel a confirmed booking, restoring seats atomically once.",
                "booking",
                {
                    "200": {
                        "description": "Cancelled capacity booking with updated seat counts.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "CapacityBooking")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatchOptional"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "EmptyObject"),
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
                    {
                        "name": "resource_id",
                        "in": "query",
                        "required": False,
                        "description": "Optional bookable resource UUID filter.",
                        "schema": {"type": "string", "format": "uuid"},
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
                        for field in (
                            "provider_id",
                            "location_id",
                            "service_id",
                            "customer_id",
                            "resource_id",
                        )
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
                parameters=(
                    *workspace_param,
                    *availability_query,
                    {
                        "name": "resource_ids",
                        "in": "query",
                        "required": False,
                        "description": "Comma-separated list of 1..10 distinct bookable resource UUIDs.",
                        "schema": {"type": "string"},
                    },
                ),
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
                    {
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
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
                    {
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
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
        "/v1/department_provider_assignments": {
            "get": _op(
                "listDepartmentProviderAssignments",
                "List department-provider assignments with cursor pagination and filters.",
                "catalog",
                {
                    "200": {
                        "description": "Paginated list of department-provider assignments.",
                        "headers": req_id,
                        "content": _json_content(
                            _ref("schemas", "DepartmentProviderAssignmentPage")
                        ),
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
                        "name": "provider_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "is_primary",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "boolean"},
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createDepartmentProviderAssignment",
                "Assign an active provider to an active branch/department pair.",
                "catalog",
                {
                    "201": {
                        "description": "Department-provider assignment created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "DepartmentProviderAssignment")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body=_ref("schemas", "DepartmentProviderAssignmentCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/department_provider_assignments/{id}": {
            "patch": _op(
                "updateDepartmentProviderAssignment",
                "Update primary designation for a department-provider assignment.",
                "catalog",
                {
                    "200": {
                        "description": "Updated department-provider assignment.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "DepartmentProviderAssignment")),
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
                request_body=_ref("schemas", "DepartmentProviderAssignmentPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
            "delete": _op(
                "deleteDepartmentProviderAssignment",
                "Remove a department-provider assignment.",
                "catalog",
                {
                    "204": {
                        "description": "Department-provider assignment deleted.",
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
        "/v1/leads": {
            "get": _op(
                "listLeads",
                "List visible CRM leads with cursor pagination and filters.",
                "crm",
                {
                    "200": {
                        "description": "Paginated CRM leads.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "LeadPage")),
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
                        "name": "source",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["manual", "referral", "website", "social", "phone", "other"],
                        },
                    },
                    {
                        "name": "assignee_membership_id",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "oneOf": [
                                {"type": "string", "format": "uuid"},
                                {"const": "unassigned"},
                            ]
                        },
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "post": _op(
                "createLead",
                "Capture a CRM lead with durable idempotent retries.",
                "crm",
                {
                    "201": {
                        "description": "Lead reference receipt.",
                        "headers": {
                            **req_id,
                            "Location": _ref("headers", "Location"),
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "LeadReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    {
                        "name": "Idempotency-Key",
                        "in": "header",
                        "required": True,
                        "schema": {"type": "string", "minLength": 1, "maxLength": 255},
                    },
                ),
                request_body=_ref("schemas", "LeadCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/leads/{id}": {
            "get": _op(
                "getLead",
                "Read a visible CRM lead.",
                "crm",
                {
                    "200": {
                        "description": "CRM lead details.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Link": {
                                "description": "Related deal when both lead and deal access are authorized.",
                                "schema": {"type": "string"},
                            },
                        },
                        "content": _json_content(_ref("schemas", "Lead")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateLead",
                "Update a CRM lead with an exact ETag precondition.",
                "crm",
                {
                    "200": {
                        "description": "Updated CRM lead.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Lead")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IfMatch"),
                ),
                request_body=_ref("schemas", "LeadPatchRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/lead_assignees": {
            "get": _op(
                "listLeadAssignees",
                "List active assignees visible to the caller for a lead organization scope.",
                "crm",
                {
                    "200": {
                        "description": "Paginated CRM assignees.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "LeadAssigneePage")),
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
                        "name": "branch_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "department_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "visible",
                        "in": "query",
                        "required": False,
                        "description": "Return all assignable memberships visible to the caller for filtering.",
                        "schema": {"type": "string", "enum": ["1"]},
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/leads/{id}/deal": {
            "post": _op(
                "convertLeadToDeal",
                "Convert a visible lead into one deal.",
                "crm",
                {
                    "201": {
                        "description": "Deal reference receipt.",
                        "headers": {
                            **req_id,
                            "Location": _ref("headers", "Location"),
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "DealReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    *workspace_param,
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "DealConvertRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/deals": {
            "get": _op(
                "listDeals",
                "List visible deals with bounded cursor pagination.",
                "crm",
                {
                    "200": {
                        "description": "Paginated CRM deals.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "DealPage")),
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
                        "name": "stage",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "maxLength": 48},
                    },
                ),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/deals/{id}": {
            "get": _op(
                "getDeal",
                "Read one visible deal.",
                "crm",
                {
                    "200": {
                        "description": "Deal details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Deal")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/deals/{id}/stage": {
            "patch": _op(
                "moveDealStage",
                "Move a deal with a current revision and idempotent retry.",
                "crm",
                {
                    "200": {
                        "description": "Deal stage movement receipt.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "DealMoveReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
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
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "DealStageRequest"),
                security=[{"platformSession": [], "csrfToken": []}, {"workspaceCredential": []}],
            ),
        },
        "/v1/deals/{id}/activity": {
            "get": _op(
                "listDealActivity",
                "Read bounded technical activity for a visible deal.",
                "crm",
                {
                    "200": {
                        "description": "Paginated deal activity.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "DealActivityPage")),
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
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
        },
        **_follow_up_paths(req_id, workspace_param),
        **_billing_payments_paths(req_id, workspace_param),
        **_orders_paths(req_id, workspace_param, public_slug, public_headers),
        **_legal_paths(req_id, workspace_param),
        "/v1/pipeline": {
            "get": _op(
                "getPipeline",
                "Read the workspace pipeline or virtual default.",
                "crm",
                {
                    "200": {
                        "description": "Pipeline configuration.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Pipeline")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(*workspace_param,),
                security=[{"platformSession": []}, {"workspaceCredential": []}],
            ),
            "put": _op(
                "updatePipeline",
                "Replace the bilingual open-stage configuration.",
                "crm",
                {
                    "200": {
                        "description": "Pipeline version receipt.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "PipelineUpdateReceipt")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKey"),
                    *workspace_param,
                ),
                request_body=_ref("schemas", "PipelineUpdateRequest"),
                security=[{"platformSession": [], "csrfToken": []}, {"workspaceCredential": []}],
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
                "Read aggregate onboarding and first booking metrics (owner or workspace_metrics:read credential).",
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
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/workspaces/accessible": {
            "get": _op(
                "listAccessibleWorkspaces",
                "List workspaces where the authenticated user holds an active membership.",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated accessible workspaces.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AccessibleWorkspacePage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                parameters=(
                    {
                        "name": "limit",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                    },
                    {
                        "name": "cursor",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ),
                security=_session_security(),
            ),
        },
        "/v1/memberships": {
            "get": _op(
                "listMemberships",
                "List workspace memberships (owner or memberships:read credential).",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated workspace memberships.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "MembershipPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["active", "revoked"]},
                    },
                    {
                        "name": "limit",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                    },
                    {
                        "name": "cursor",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/memberships/{id}": {
            "get": _op(
                "getMembership",
                "Read a single workspace membership with its ETag.",
                "workspaces",
                {
                    "200": {
                        "description": "Workspace membership.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Membership")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"), _path_id_param()),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateMembershipScope",
                "Update branch and department scope for an active non-owner membership.",
                "workspaces",
                {
                    "200": {
                        "description": "Updated workspace membership.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Membership")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _path_id_param(),
                ),
                request_body=_ref("schemas", "MembershipScopePatch"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/memberships/{id}/revoke": {
            "post": _op(
                "revokeMembership",
                "Immediately revoke an active non-owner workspace membership.",
                "workspaces",
                {
                    "200": {
                        "description": "Revoked workspace membership.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Membership")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                    _path_id_param(),
                ),
                request_body={"type": "object", "additionalProperties": False},
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/staff_invitations": {
            "get": _op(
                "listStaffInvitations",
                "List workspace staff invitations (owner or memberships:read credential).",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated staff invitations.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "StaffInvitationPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {
                            "type": "string",
                            "enum": ["pending", "accepted", "revoked", "expired"],
                        },
                    },
                    {
                        "name": "limit",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                    },
                    {
                        "name": "cursor",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "createStaffInvitation",
                "Create a single-use staff invitation for a non-owner operational role.",
                "workspaces",
                {
                    "201": {
                        "description": "Created staff invitation (secret token never returned).",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "StaffInvitation")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "StaffInvitationCreate"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/staff_invitations/{id}/revoke": {
            "post": _op(
                "revokeStaffInvitation",
                "Revoke a pending staff invitation and suppress unsent email delivery.",
                "workspaces",
                {
                    "200": {
                        "description": "Revoked staff invitation.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "StaffInvitation")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                    _path_id_param(),
                ),
                request_body={"type": "object", "additionalProperties": False},
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/staff_invitations/accept": {
            "post": _op(
                "acceptStaffInvitation",
                "Accept a pending staff invitation as the matching verified signed-in account.",
                "workspaces",
                {
                    "200": {
                        "description": "Accepted invitation and active membership.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "AcceptedInvitation")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(_ref("parameters", "IdempotencyKey"),),
                request_body=_ref("schemas", "StaffInvitationAccept"),
                security=_session_csrf_security(),
            ),
        },
        "/v1/branches": {
            "get": _op(
                "listBranches",
                "List workspace branches scoped to the caller's organizational authority.",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated branches.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "BranchPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"),),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "createBranch",
                "Create an active workspace branch.",
                "workspaces",
                {
                    "201": {
                        "description": "Created branch.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Branch")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "BranchCreate"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/branches/{id}": {
            "get": _op(
                "getBranch",
                "Read a single workspace branch with its ETag.",
                "workspaces",
                {
                    "200": {
                        "description": "Workspace branch.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Branch")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"), _path_id_param()),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateBranch",
                "Update an active workspace branch with an exact ETag precondition.",
                "workspaces",
                {
                    "200": {
                        "description": "Updated branch.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Branch")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"), _path_id_param()),
                request_body=_ref("schemas", "BranchPatch"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/branches/{id}/archive": {
            "post": _op(
                "archiveBranch",
                "Archive an active branch that has no active departments.",
                "workspaces",
                {
                    "200": {
                        "description": "Archived branch.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Branch")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                    _path_id_param(),
                ),
                request_body={"type": "object", "additionalProperties": False},
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/departments": {
            "get": _op(
                "listDepartments",
                "List workspace departments scoped to the caller's organizational authority.",
                "workspaces",
                {
                    "200": {
                        "description": "Paginated departments.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "DepartmentPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"),),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "createDepartment",
                "Create an active department inside an active workspace branch.",
                "workspaces",
                {
                    "201": {
                        "description": "Created department.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Department")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                ),
                request_body=_ref("schemas", "DepartmentCreate"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/departments/{id}": {
            "get": _op(
                "getDepartment",
                "Read a single workspace department with its ETag.",
                "workspaces",
                {
                    "200": {
                        "description": "Workspace department.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Department")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"), _path_id_param()),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "patch": _op(
                "updateDepartment",
                "Update an active department with an exact ETag precondition.",
                "workspaces",
                {
                    "200": {
                        "description": "Updated department.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Department")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(_ref("parameters", "ModoraWorkspace"), _path_id_param()),
                request_body=_ref("schemas", "DepartmentPatch"),
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/departments/{id}/archive": {
            "post": _op(
                "archiveDepartment",
                "Archive an active department.",
                "workspaces",
                {
                    "200": {
                        "description": "Archived department.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "Department")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKey"),
                    _path_id_param(),
                ),
                request_body={"type": "object", "additionalProperties": False},
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/appointments/{id}/transfer": {
            "post": _op(
                "transferAppointment",
                "Transfer an appointment atomically.",
                "booking",
                {
                    "200": {
                        "description": "Transferred appointment.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "TransferredAppointment")),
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
                request_body={
                    "type": "object",
                    "required": ["provider_id", "location_id", "starts_at"],
                    "additionalProperties": False,
                    "properties": {
                        "provider_id": {"type": "string", "format": "uuid"},
                        "location_id": {"type": "string", "format": "uuid"},
                        "starts_at": {"type": "string", "format": "date-time"},
                        "resource_ids": {
                            "type": "array",
                            "maxItems": 10,
                            "uniqueItems": True,
                            "items": {"type": "string", "format": "uuid"},
                        },
                    },
                },
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/appointment_waitlist": {
            "get": _op(
                "listAppointmentWaitlist",
                "List scoped waitlist entries.",
                "booking",
                {
                    "200": {
                        "description": "Waitlist page.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "AppointmentWaitlistPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_common_error_responses(),
                },
                parameters=(
                    *workspace_param,
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                    *(
                        {
                            "name": name,
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string"},
                        }
                        for name in (
                            "location_id",
                            "service_id",
                            "provider_id",
                            "status",
                            "priority",
                        )
                    ),
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "createAppointmentWaitlist",
                "Add a customer to the waitlist.",
                "booking",
                {
                    "201": {
                        "description": "Waitlist entry created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "AppointmentWaitlistEntry")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(*workspace_param, _ref("parameters", "IdempotencyKeyOptional")),
                request_body={
                    "type": "object",
                    "required": [
                        "customer_id",
                        "service_id",
                        "location_id",
                        "preferred_start",
                        "preferred_end",
                    ],
                    "additionalProperties": False,
                    "properties": {
                        **{
                            name: {"type": "string", "format": "uuid"}
                            for name in ("customer_id", "service_id", "location_id", "provider_id")
                        },
                        **{
                            name: {"type": "string", "format": "date-time"}
                            for name in ("preferred_start", "preferred_end")
                        },
                        "priority": {"type": "string", "enum": ["normal", "urgent"]},
                    },
                },
                security=[*_session_csrf_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/appointment_waitlist/{id}": {
            "get": _op(
                "getAppointmentWaitlistEntry",
                "Read a scoped waitlist entry.",
                "booking",
                {
                    "200": {
                        "description": "Waitlist entry.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "AppointmentWaitlistEntry")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), *workspace_param),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        **{
            f"/v1/appointment_waitlist/{{id}}/{action}": {
                "post": _op(
                    f"{action}AppointmentWaitlistEntry",
                    f"{action.title()} a waitlist entry.",
                    "booking",
                    {
                        "200": {
                            "description": "Updated entry.",
                            "headers": {
                                **req_id,
                                "ETag": _ref("headers", "ETag"),
                                "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                            },
                            "content": _json_content(
                                _ref(
                                    "schemas",
                                    "AppointmentWaitlistPromotion"
                                    if action == "promote"
                                    else "AppointmentWaitlistEntry",
                                )
                            ),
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
                    request_body=(
                        {
                            "type": "object",
                            "required": ["provider_id", "starts_at"],
                            "additionalProperties": False,
                            "properties": {
                                "provider_id": {"type": "string", "format": "uuid"},
                                "starts_at": {"type": "string", "format": "date-time"},
                                "resource_ids": {
                                    "type": "array",
                                    "maxItems": 10,
                                    "uniqueItems": True,
                                    "items": {"type": "string", "format": "uuid"},
                                },
                            },
                        }
                        if action == "promote"
                        else None
                    ),
                    security=[*_session_csrf_security(), {"workspaceCredential": []}],
                )
            }
            for action in ("promote", "cancel")
        },
        "/v1/room_coordination": {
            "get": _op(
                "getRoomCoordination",
                "Read bounded room occupancy and optional opaque partner intervals.",
                "booking",
                {
                    "200": {
                        "description": "Room schedules, with no partial result on overflow.",
                        "headers": req_id,
                        "content": _json_content(
                            {
                                "type": "object",
                                "required": [
                                    "location_id",
                                    "location_name",
                                    "time_zone",
                                    "start_date",
                                    "end_date",
                                    "rooms",
                                    "opaque_partner_busy_intervals",
                                ],
                                "properties": {
                                    "location_id": {"type": "string", "format": "uuid"},
                                    "location_name": {
                                        "type": "object",
                                        "additionalProperties": {"type": "string"},
                                    },
                                    "time_zone": {"type": "string"},
                                    "start_date": {"type": "string", "format": "date"},
                                    "end_date": {"type": "string", "format": "date"},
                                    "rooms": {
                                        "type": "array",
                                        "maxItems": 100,
                                        "items": {
                                            "type": "object",
                                            "required": [
                                                "resource_id",
                                                "code",
                                                "resource_type",
                                                "name",
                                                "appointments",
                                            ],
                                            "properties": {
                                                "resource_id": {"type": "string", "format": "uuid"},
                                                "code": {"type": "string"},
                                                "resource_type": {"type": "string"},
                                                "name": {
                                                    "type": "object",
                                                    "additionalProperties": {"type": "string"},
                                                },
                                                "appointments": {
                                                    "type": "array",
                                                    "maxItems": 1000,
                                                    "items": {
                                                        "type": "object",
                                                        "required": [
                                                            "id",
                                                            "provider_id",
                                                            "service_id",
                                                            "status",
                                                            "starts_at",
                                                            "ends_at",
                                                            "occupied_start",
                                                            "occupied_end",
                                                            "local_starts_at",
                                                            "local_ends_at",
                                                        ],
                                                        "properties": {
                                                            **{
                                                                name: {
                                                                    "type": "string",
                                                                    "format": "uuid",
                                                                }
                                                                for name in (
                                                                    "id",
                                                                    "provider_id",
                                                                    "service_id",
                                                                )
                                                            },
                                                            "status": {
                                                                "type": "string",
                                                                "enum": [
                                                                    "requested",
                                                                    "confirmed",
                                                                    "checked_in",
                                                                ],
                                                            },
                                                            **{
                                                                name: {
                                                                    "type": "string",
                                                                    "format": "date-time",
                                                                }
                                                                for name in (
                                                                    "starts_at",
                                                                    "ends_at",
                                                                    "occupied_start",
                                                                    "occupied_end",
                                                                    "local_starts_at",
                                                                    "local_ends_at",
                                                                )
                                                            },
                                                        },
                                                        "additionalProperties": False,
                                                    },
                                                },
                                            },
                                            "additionalProperties": False,
                                        },
                                    },
                                    "opaque_partner_busy_intervals": {
                                        "type": "array",
                                        "maxItems": 1000,
                                        "items": {
                                            "type": "object",
                                            "required": [
                                                "occupied_start",
                                                "occupied_end",
                                                "reason",
                                            ],
                                            "properties": {
                                                "occupied_start": {
                                                    "type": "string",
                                                    "format": "date-time",
                                                },
                                                "occupied_end": {
                                                    "type": "string",
                                                    "format": "date-time",
                                                },
                                                "reason": {"const": "unavailable"},
                                            },
                                            "additionalProperties": False,
                                        },
                                    },
                                },
                                "additionalProperties": False,
                            }
                        ),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    *(
                        {
                            "name": name,
                            "in": "query",
                            "required": required,
                            "schema": {"type": "string", "format": fmt},
                        }
                        for name, required, fmt in (
                            ("location_id", True, "uuid"),
                            ("start_date", True, "date"),
                            ("end_date", True, "date"),
                            ("resource_id", False, "uuid"),
                            ("grant_id", False, "uuid"),
                        )
                    ),
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/schedule_coordination": {
            "get": _op(
                "getScheduleCoordination",
                "Read coordinated multi-location effective schedule and opaque busy blocks.",
                "booking",
                {
                    "200": {
                        "description": "Coordinated provider schedule across authorized locations.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "ScheduleCoordination")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "provider_id",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "start_date",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date"},
                    },
                    {
                        "name": "end_date",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date"},
                    },
                    {
                        "name": "location_id",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/free_busy_grants": {
            "get": _op(
                "listFreeBusyGrants",
                "List outgoing and incoming cross-workspace free/busy sharing grants.",
                "booking",
                {
                    "200": {
                        "description": "Paginated list of free/busy grants.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "FreeBusyGrantPage")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "PaginationLimit"),
                    _ref("parameters", "PaginationCursor"),
                    {
                        "name": "direction",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["outgoing", "incoming"]},
                    },
                    {
                        "name": "status",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["pending", "active", "revoked"]},
                    },
                    {
                        "name": "subject_type",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "enum": ["provider", "resource"]},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
            "post": _op(
                "createFreeBusyGrant",
                "Create a pending free/busy sharing grant targeting a partner workspace.",
                "booking",
                {
                    "201": {
                        "description": "Free/busy grant created.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "FreeBusyGrant")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                request_body=_ref("schemas", "FreeBusyGrantCreateRequest"),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/free_busy_grants/{id}": {
            "get": _op(
                "getFreeBusyGrant",
                "Read a free/busy grant belonging to the current workspace.",
                "booking",
                {
                    "200": {
                        "description": "Free/busy grant details.",
                        "headers": {**req_id, "ETag": _ref("headers", "ETag")},
                        "content": _json_content(_ref("schemas", "FreeBusyGrant")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(_path_id_param(), _ref("parameters", "ModoraWorkspace")),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
        "/v1/free_busy_grants/{id}/accept": {
            "post": _op(
                "acceptFreeBusyGrant",
                "Accept a pending incoming free/busy grant (target workspace only).",
                "booking",
                {
                    "200": {
                        "description": "Free/busy grant activated.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "FreeBusyGrant")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/free_busy_grants/{id}/revoke": {
            "post": _op(
                "revokeFreeBusyGrant",
                "Revoke a pending or active free/busy grant from either workspace.",
                "booking",
                {
                    "200": {
                        "description": "Free/busy grant revoked.",
                        "headers": {
                            **req_id,
                            "ETag": _ref("headers", "ETag"),
                            "Idempotent-Replayed": _ref("headers", "IdempotentReplayed"),
                        },
                        "content": _json_content(_ref("schemas", "FreeBusyGrant")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    "409": _ref("responses", "Conflict"),
                    "412": _ref("responses", "PreconditionFailed"),
                    "428": _ref("responses", "PreconditionRequired"),
                    **_mutation_error_responses(),
                },
                parameters=(
                    _path_id_param(),
                    _ref("parameters", "ModoraWorkspace"),
                    _ref("parameters", "IfMatch"),
                    _ref("parameters", "IdempotencyKeyOptional"),
                ),
                security=[
                    {"platformSession": [], "csrfToken": []},
                    {"workspaceCredential": []},
                ],
            ),
        },
        "/v1/cross_workspace_free_busy": {
            "get": _op(
                "getCrossWorkspaceFreeBusy",
                "Query strictly opaque busy UTC intervals for an active incoming grant.",
                "booking",
                {
                    "200": {
                        "description": "Opaque busy intervals for the authorized grant window.",
                        "headers": req_id,
                        "content": _json_content(_ref("schemas", "CrossWorkspaceFreeBusy")),
                    },
                    "401": _ref("responses", "AuthenticationRequired"),
                    "403": _ref("responses", "PermissionDenied"),
                    "404": _ref("responses", "NotFound"),
                    **_common_error_responses(),
                },
                parameters=(
                    _ref("parameters", "ModoraWorkspace"),
                    {
                        "name": "grant_id",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    {
                        "name": "start_date",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date"},
                    },
                    {
                        "name": "end_date",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string", "format": "date"},
                    },
                ),
                security=[*_session_security(), {"workspaceCredential": []}],
            ),
        },
    }


def build_openapi_document():
    components = _components()
    appointment = components["schemas"]["Appointment"]
    components["schemas"]["TransferredAppointment"] = {
        **appointment,
        "required": [*appointment["required"], "occupied_start", "occupied_end"],
        "properties": {
            **appointment["properties"],
            "occupied_start": {"type": "string", "format": "date-time"},
            "occupied_end": {"type": "string", "format": "date-time"},
        },
    }
    components["schemas"]["AppointmentWaitlistEntry"] = {
        "type": "object",
        "required": [
            "id",
            "workspace_id",
            "customer_id",
            "service_id",
            "location_id",
            "provider_id",
            "branch_id",
            "department_id",
            "preferred_start",
            "preferred_end",
            "priority",
            "status",
            "promoted_appointment_id",
            "version",
            "created_at",
            "updated_at",
        ],
        "properties": {
            **{
                field: {"type": "string", "format": "uuid"}
                for field in ("id", "workspace_id", "customer_id", "service_id", "location_id")
            },
            **{
                field: {"type": ["string", "null"], "format": "uuid"}
                for field in (
                    "provider_id",
                    "branch_id",
                    "department_id",
                    "promoted_appointment_id",
                )
            },
            **{
                field: {"type": "string", "format": "date-time"}
                for field in ("preferred_start", "preferred_end", "created_at", "updated_at")
            },
            "priority": {"type": "string", "enum": ["normal", "urgent"]},
            "status": {"type": "string", "enum": ["waiting", "promoted", "cancelled", "expired"]},
            "version": {"type": "integer", "minimum": 1},
        },
        "additionalProperties": False,
    }
    components["schemas"]["AppointmentWaitlistPage"] = {
        "type": "object",
        "required": ["results", "next", "previous"],
        "properties": {
            "results": {"type": "array", "items": _ref("schemas", "AppointmentWaitlistEntry")},
            "next": {"type": ["string", "null"]},
            "previous": {"type": ["string", "null"]},
        },
        "additionalProperties": False,
    }
    components["schemas"]["AppointmentWaitlistPromotion"] = {
        "type": "object",
        "required": ["entry", "appointment"],
        "properties": {
            "entry": _ref("schemas", "AppointmentWaitlistEntry"),
            "appointment": _ref("schemas", "Appointment"),
        },
        "additionalProperties": False,
    }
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
            {"name": "crm", "description": "Tenant-scoped CRM leads and sales workflows."},
            {
                "name": "billing",
                "description": "Workspace-scoped billing records, invoices, and dues.",
            },
            {
                "name": "payments",
                "description": "Provider-neutral gateway configs, checkout, webhooks, reconciliation, and refunds.",
            },
            {
                "name": "orders",
                "description": "Workspace menu items, order submission snapshots, order processing, and public ordering.",
            },
            {
                "name": "legal",
                "description": "Workspace legal cases, parties, private documents with access grants, and deadline tasks.",
            },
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
        "components": components,
    }
