# Feature Specification: Support, Administration & Audited Access

**Feature Branch**: `043-support-admin-audit`
**Created**: 2026-12-25
**Status**: Ready for integration
**Input**: P5.03 — Operate support and administration with audited access.

## Overview

Workspace owners require a strictly scoped, fail-closed, bilingual (AR/EN, RTL/LTR) capability to inspect their workspace audit trail and perform audited read-only support inspections. Every read-only support inspection requires an explicit non-empty reason and records a durable, redacted `WorkspaceAuditEntry` inside the same database transaction as the inspection read. No secrets, tokens, password hashes, session identifiers, raw emails, phone numbers, or other PII may leak through audit payloads or support summaries.

## Actors & RBAC

| Actor | Allowed Operations | Authorization Basis |
| --- | --- | --- |
| Active Workspace Owner (`role="owner"`, `status="active"`, `workspace.owner_id == account_id`) | List own workspace audit entries; execute read-only audited workspace inspection with explicit reason | Valid server-side session (`modora_session`), CSRF protection on `POST`, exact `Modora-Workspace` UUID header matching owned workspace, `READ_SETTINGS` owner permission |
| Non-owner Workspace Member (`role != "owner"` or `status != "active"`) | None | Fail-closed `403 permission_denied` |
| Owner of a Different Workspace (cross-tenant caller) | None | Fail-closed `403 permission_denied` (no existence oracle) |
| Unauthenticated Caller / Expired Session | None | `401 authentication_required` |
| Bearer Credential / API Client | None (owner session required) | `403 permission_denied` |

## User Scenarios

### US1 — View Workspace Audit History (Priority: P1)
As a workspace owner, I want to view a paginated, action-filtered history of audit entries for my workspace with sensitive fields redacted so I can monitor administrative and support activity safely.

**Acceptance Criteria**:
- Returns `200 OK` with `Cache-Control: no-store` and `Modora-Request-Id`.
- Supports `action` filter (allow-listed actions only: `workspace.created`, `workspace.settings_updated`, `workspace.support_inspected`).
- Supports bounded keyset pagination (`limit` default 25, min 1, max 100; opaque base64url `cursor`).
- Redacts any secret, token, hash, digest, session/cookie/CSRF key, raw email, phone number, or payment identifier in `changed_fields` before serialization.
- Rejects unauthenticated callers with `401`, non-owners and cross-tenant callers with `403`, and invalid filter/pagination parameters with `400` RFC 9457 Problem Details.

### US2 — Audited Read-Only Support Inspection (Priority: P1)
As a workspace owner (or authorized support operator acting through an owner-scoped session), I want to inspect a bounded, read-only summary of a workspace scope (`workspace_settings`, `entitlements`, `audit_history`, `onboarding_status`) only after providing an explicit non-empty reason, recording an audit entry transactionally.

**Acceptance Criteria**:
- Requires `POST /v1/workspace_support_access/inspect` with CSRF token, valid `modora_session`, `Modora-Workspace` header, and `application/json` body containing `scope` and `reason`.
- Validates `scope` against the read-only allow-list and validates `reason` (non-empty after trim, 8–500 characters, no control characters).
- Records `WorkspaceAuditEntry` with `action="workspace.support_inspected"`, `actor_membership_id`, `request_id`, `occurred_at`, and redacted reason metadata inside the same `transaction.atomic()` block as the workspace lock and read.
- If recording the audit entry fails, the transaction rolls back and no inspection summary is returned.
- Returns only allow-listed non-PII summary fields (never raw owner email, phone, password hashes, API keys, tokens, or customer records).

### US3 — Bilingual RTL/LTR Viewer & Error States (Priority: P2)
As an Arabic or English workspace owner, I want to filter and paginate the audit log and see clear empty, loading, and unauthorized states in RTL or LTR without exposing redacted data.

## Audited Access Invariants

1. **Fail-Closed Authorization**: Every endpoint requires an active server-side session and verifies `owner_membership_for(account_id, workspace_id, READ_SETTINGS)` inside the application layer.
2. **Cross-Tenant Non-Disclosure**: Accessing a non-owned or non-existent workspace returns `403 permission_denied` (never leaks whether the workspace UUID exists).
3. **Mandatory Audit-on-Inspect**: Read-only support inspection executes inside `transaction.atomic()`, acquires a workspace row lock, and writes `WorkspaceAuditEntry` before returning any data.
4. **Zero Secret/PII Leakage**: Both audit entry listing and inspection summaries pass through pure-domain redaction rules removing secret/credential/hash keys and masking email/phone/token/hash patterns.
5. **Bounded Resource Usage**: Audit reads use the existing `(workspace, -occurred_at, -id)` composite index (`ws_audit_scope_time_idx`) with keyset pagination capped at 100 entries per page.
6. **Transport Security**: Responses carry `Cache-Control: no-store`, `Modora-Request-Id`, and RFC 9457 `application/problem+json` error bodies localized to `en` or `ar`.

## Failure Cases

| Condition | HTTP Status | Problem `code` |
| --- | --- | --- |
| Missing/expired/invalid `modora_session` | 401 | `authentication_required` |
| Non-owner, inactive member, cross-tenant workspace, or missing CSRF/bearer header | 403 | `permission_denied` |
| Missing or invalid `Modora-Workspace` header | 400 | `validation_error` |
| Unknown `action` filter, invalid `limit` (< 1 or > 100), malformed `cursor` | 400 | `validation_error` |
| Unknown inspection `scope`, missing/blank/too-short/too-long/control-char `reason` | 400 | `validation_error` |
| Unsupported HTTP method | 405 | `method_not_allowed` |
| Non-JSON body on `POST` | 415 | `unsupported_media_type` |
| Oversized request body (> 4096 bytes) | 413 | `payload_too_large` |
| Database / infrastructure failure during audit capture or read | 503 | `service_unavailable` |
