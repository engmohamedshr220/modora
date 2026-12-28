# P9.01 Lead HTTP, Dashboard, and Event Contract

## Authority and transport

| Route | Method | Session permission | Bearer scope | Operation ID |
| --- | --- | --- | --- | --- |
| `/v1/leads` | GET | `leads:read` | `crm:read` | `listLeads` |
| `/v1/leads` | POST | `leads:write` | `crm:write` | `createLead` |
| `/v1/leads/{id}` | GET | `leads:read` | `crm:read` | `getLead` |
| `/v1/leads/{id}` | PATCH | `leads:write` | `crm:write` | `updateLead` |
| `/v1/lead_assignees` | GET | `leads:write` | `crm:write` | `listLeadAssignees` |

All routes are private, CRM entitled, and follow Modora's request ID, no-store, Vary, localized Problem Details, session workspace header, Origin, CSRF, and credential auth conventions. Use `WWW-Authenticate: Bearer` for invalid Bearer credentials. Existing session roles `owner`, `receptionist`, and `provider` read. Owner and receptionist write. Scope is enforced on all lookups including replay. If an actor lacks readable workspace membership or the requested target lies outside its readable scope, return generic `404 not_found`. Return `403 permission_denied` for a visible target with insufficient write permission or a valid credential lacking the required scope. Return `403 entitlement_required` to authorized callers when CRM is disabled. A credential needs both CRM scopes to create and then read details. Do not allow body or query parameters to select a different workspace. When a mismatched Modora-Workspace header arrives with Bearer, apply the existing credential transport convention.

Writes accept JSON objects up to 8,192 bytes, with strict field allowlists. Invalid values or query parameters return `400 validation_error`; reject oversized bodies with `413 payload_too_large`. Treat subject IDs as canonical UUIDs. Invalid or inaccessible organization and assignee references use a generic field error with no identifying details. Limit per workspace (240 reads and 120 writes per 60 seconds), per workspace/caller (120 reads and 30 writes per 60 seconds), per trusted source (300 reads and 120 writes per 60 seconds). Count assignee reads in the read budget. `GET /v1/lead_assignees?visible=1` returns a bounded page of active assignable memberships visible to the caller for the assignee filter; it is available only to lead writers and does not change assignment target validation. Report `429 rate_limited` with Retry-After and `503 service_unavailable` on unavailable required dependencies. Match the standard trimmed, bounded Idempotency-Key parsing.

## Lead view and input fields

Every Lead detail or list item returns `id`, `workspace_id`, `branch_id`, `department_id`, `full_name`, `email`, `phone`, `source`, `notes`, `assignee_membership_id`, `version`, `created_at`, and `updated_at`. Times use RFC 3339 UTC with Z. Use null for absent optional fields. Detail and update responses include strong `ETag: "vN"`.

| Input | Create | Edit |
| --- | --- | --- |
| `full_name` | Required | Omit to keep. Cannot clear. |
| `email`, `phone` | At least one non-null. Omission means null. | Omit to keep. Null clears one method if the merged result retains the other. |
| `source` | Optional, default `manual`. Valid values `manual`, `referral`, `website`, `social`, `phone`, `other`. | Omit to keep. Cannot clear. |
| `notes` | Optional nullable. | Omit to keep. Null clears. |
| `assignee_membership_id` | Optional nullable. | Omit to keep. Null clears. Validation applies only to a new non-null assignment. |
| `branch_id`, `department_id` | Optional nullable. Omitting both defaults to the session actor's exact scope or workspace-wide for a workspace-wide actor. If either appears, treat the supplied pair as explicit with omitted half null. Department requires branch. Validate active same-workspace hierarchy and actor coverage. | Immutable. |

Trim text edges and normalize Unicode to NFC. Names must be 1–160 characters and single-line after trim. Notes may contain newlines and tabs and must be 1–2,000 characters when non-null. Reject other Unicode Cc/Cf/Cs characters in text. Email must match `^[^@\s]+@[^@\s]+\.[^@\s]+$`, be single-line and be at most 254 characters after trim. A phone is single-line and at most 32 characters after trim. Its compact form, after removing whitespace, periods, parentheses and hyphens, must match `^\+[1-9][0-9]{6,14}$`. Store the trimmed, normalized input display text for either field. Empty text supplied for a nullable field is invalid. Use null to clear. Applies in both channels. Unknown keys, empty PATCH, and attempt to change immutable fields return field errors.

## Create and edit response semantics

- POST requires `Idempotency-Key` and returns `201` and Location at `/v1/leads/{id}`. The body fields are `id`, `workspace_id`, `version`, `created_at`, `updated_at`; at creation the last two are equal and version is 1. The response ETag is `"v1"`. The stored receipt contains exactly those five fields. On successful replay return the identical receipt, Location and ETag plus `Idempotent-Replayed: true` even if the current detail version is higher. Current authority is rechecked, including visibility of the created lead, before returning replay. Honor the Integrations minimum 24-hour replay contract. Use operation `crm.leads.create` and canonical method, route, and submitted JSON, with independent member and API credential caller identities. Missing or malformed keys return `400 validation_error` on `idempotency_key`. Different payload with the same key returns `409 idempotency_key_reused`; a pending duplicate uses `409 idempotency_in_progress`.
- GET detail returns `200` and the full Lead. Use it after POST to open or edit the lead.
- PATCH requires the single strong revision in `If-Match`. Missing yields `428 precondition_required`. Invalid tags, wildcard, multiple tags, and weak validators yield `400 validation_error` on `if_match`. A valid revision that differs from the current one yields `412 precondition_failed`, even if the requested field values match the latest snapshot. A current no-op returns `200` and current snapshot without changing revision, timestamp, event or audit. A material update returns `200` and the new snapshot.

## Collections

Use `{next, previous, results}`, `previous: null`, default limit 25, allowed 1–100. Unknown or repeated keys, malformed cursors, and cross-context cursors return `400 validation_error`. Cursors are signed, opaque, length at most 1,024, and tied to endpoint, workspace, actor scope and normalized filters. Emit next links with the original filters and page limit. Use keyset queries and retrieve at most limit + 1 rows for each page.

- Leads are ordered by `(created_at DESC, id DESC)`. Optionally filter by `source` from the known values and `assignee_membership_id` (UUID or `unassigned`). Filters are conjunctive, and a UUID outside the caller's visible assignment data returns no matches rather than exposing membership metadata. Lead lists never accept contact text as a search parameter.
- Assignees are ordered by `(created_at ASC, id ASC)`. Resolve optional `branch_id` and `department_id` target filters using the same rules as create. Both filters omitted means default actor scope. For workspace-wide target omit both for a workspace-wide caller. For other scopes include branch and optionally department. Return only active members who can see the target and are visible in the caller's scope per the plan. Each option is `{id, label}`, where id is the membership UUID and label is the existing account email. Only authorized writers see these in the picker. Exclude account IDs and additional team data. Keep assignee metadata out of audit, outbox, URLs, and the idempotency receipt.

## Event and audit

- Publish `lead.created` and `lead.updated` version 1 using the standard Integrations event envelope and signed subscription pipeline. Event data is exactly `{object: "lead", id, version, changed_fields}`. The value of `changed_fields` is [] for creation and a sorted list of allowed input field names actually changed by edit. Do not include any field values. Use the existing Workspace ID, request ID, actor type (member or api_credential), actor ID, and occurrence timestamp in the envelope.
- Workspace audit stores the same action and technical identifiers, with an allowlisted metadata object `{lead_id, actor_type, version, changed_fields}`. Existing audit actor UUID column carries the membership or credential identifier consistent with other dual channel audit writers.
- No division identifier, assignee value, source value, contact information, session secret, or notes appear in webhook data or audit metadata. These records commit with the lead mutation. Failures, replay, and no-op edits produce neither entry.

## Dashboard

Follow the WorkspacePage section pattern with a CRM heading, filters, next-page control, explicit lead detail/edit form, and a compact create form. Use buttons and labelled native controls for keyboard operation. Workspace-wide actors can choose an active branch/department via existing organization reads where granted. Staff without organization-management access capture into their default scope. Supply a paginated member picker for the chosen or default scope. Filter by a selected assignee or unassigned. Read-only staff see browse and details without create or edit controls. Handle entitlement disabled, loading, empty, validation, and retry states with localized copy. Show a recoverable conflict on 412, with an explicit reload before a fresh edit. Preserve the client-generated create key after timeout, 429, or 503 while the values are unchanged. After any edit to the create form generate a new key for the next attempt. Follow language direction at 320 and 1280 CSS pixels and preserve international contact values. Keep transport state independent of locale changes.
