# Review Evidence: Domain Vocabulary and Ownership Boundaries (P0.01)

**Feature**: `specs/001-domain-foundation/` | **Date**: 2026-12-22

**Reviewer**: Codex (documentation review). Product owner review of proposed Arabic terminology remains pending.

## SC-001 — Ownership classification

| Check | Reviewer | Date | Result | Notes |
| --- | --- | --- | --- | --- |
| Entity owner and narrower scope | Codex | 2026-12-22 | Pass | 21 rows checked; no empty owner or scope cells; User is platform-level, Workspace is the tenant. |
| Scope enforcement | Codex | 2026-12-22 | Pass | The published rule requires not-found for unauthorized scope and workspace IDs for caches, tasks, media and credentials. |

## SC-002 — Lifecycle pairs distinguished

| Check | Reviewer | Date | Result | Notes |
| --- | --- | --- | --- | --- |
| Six pairs and 29 terms | Codex | 2026-12-22 | Pass, owner review pending | Ownership/membership, role/entitlement, customer/participant, appointment/capacity booking, booking/payment, and event/delivery are distinct. Arabic labels are proposals requiring owner review. |
| Source cross-check | Codex | 2026-12-22 | Pass | Checked business examples §§2, 4, 5.1; coding restrictions §§3, 4, 7; and architecture. No conflicts found. Requested-state availability and appointment beneficiary remain explicitly assigned open decisions. |

## SC-003 — Solo clinic trace

| Check | Reviewer | Date | Result | Notes |
| --- | --- | --- | --- | --- |
| Ten steps and scope | Codex | 2026-12-22 | Pass | User, workspace, membership, locations, service, provider/assignment, schedules, profile, customer and appointment map to their owning modules and ERD; no branch, staff or clinical fields required. |
| Channel path | Codex | 2026-12-22 | Pass | Registration and user-scoped provisioning precede workspace operations. A provisioning retry uses the same user scope after creation. The dashboard, authorized external clients and public visitors use the shared services for their permitted operations. |
| Capacity participants | Codex | 2026-12-22 | Pass | The ERD requires at least one participant per capacity booking, in line with research R6. |

## SC-004 — Contract application

| Check | Reviewer | Date | Result | Notes |
| --- | --- | --- | --- | --- |
| Cancel a confirmed appointment | Codex | 2026-12-22 | Pass | Active owner with `appointments:cancel`, entitlement and resource scope calls `POST /v1/appointments/{id}/cancel`; committed `confirmed` → `cancelled`, 200, one `appointment.cancelled` recorded atomically and delivered after commit. |
| Cancel it again | Codex | 2026-12-22 | Pass | Same authorized scope; a new operation (or a distinct idempotency key if required) sees `cancelled`, returns 409 `invalid_state_transition`, changes nothing and emits no event. Replaying the original key returns the original result instead. |
| New customer appointment | Codex | 2026-12-22 | Pass | The authorized public booking creates a new customer and appointment in one transaction. Commit records both events. Rollback records neither. |
| Webhook retries exhaust | Codex | 2026-12-22 | Pass | Each send adds an attempt outcome to the delivery. The final failure marks the delivery exhausted. Authorized replay keeps the event ID, payload and attempt history. |

## SC-005 — Readiness for P1+

| Check | Reviewer | Date | Result | Notes |
| --- | --- | --- | --- | --- |
| Open decisions | Codex | 2026-12-22 | Pass | All 17 rows identify an owner feature. |
| Mechanical checks | Codex | 2026-12-22 | Pass | Published-doc marker search: no matches; obsolete event name search with a resource-name boundary: no matches; `gitleaks detect --no-git --source . --redact`: no leaks found. Six Mermaid diagrams rendered. |

The originally prescribed obsolete-event regex matched the `booking.confirmed` substring inside the valid `capacity_booking.confirmed`. The task and quickstart now require a resource-name boundary; the corrected check returned no matches.
