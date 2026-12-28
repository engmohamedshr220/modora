# Specification Quality Checklist: Define Departures or Session Occurrences (P8.01)

**Purpose**: Validate specification completeness, cross-artifact consistency, and architectural alignment before parallel implementation  
**Created**: 2026-12-26  
**Feature**: [spec.md](../spec.md) · [data-model.md](../data-model.md) · [contracts/capacity-occurrences.md](../contracts/capacity-occurrences.md) · [plan.md](../plan.md) · [tasks.md](../tasks.md)

## Content & Specification Quality

- [x] Clear user value and business scenarios (tour departures, training cohorts, group classes, event sessions)
- [x] All mandatory sections completed (`Overview`, `User Scenarios & Testing`, `Edge Cases`, `Functional Requirements`, `Key Entities`, `Success Criteria`, `Assumptions & Scope Boundaries`)
- [x] Zero `[NEEDS CLARIFICATION]` markers remain
- [x] Requirements (`FR-001`–`FR-010`) are testable, deterministic, and unambiguous
- [x] Success criteria (`SC-001`–`SC-004`) are measurable and verifiable
- [x] Scope boundaries cleanly separate P8.01 from P8.02 (expiring holds) and P8.03 (atomic confirm/expire/release)

## Cross-Artifact Consistency (`speckit-analyze` Verification)

- [x] **Entity & Migration Consistency**: `Occurrence` fields, 7 constraints, and 4 indexes match identically across `spec.md`, `data-model.md`, `plan.md`, and `tasks.md` (`0011_capacity_occurrence.py`, `0010_capacity_booking_entitlement_and_audit.py`, `0014_capacity_credential_scopes.py`)
- [x] **Strict DDD Boundaries**: Zero cross-app ORM FKs on `Occurrence`; `apps/booking` accesses `catalog` strictly through `apps/catalog/application/capacity_offerings.py` DTOs; `apps/booking/domain/occurrences.py` is pure stdlib Python; `apps/booking/api/occurrence_views.py` imports zero `domain/`, `models`, or `infrastructure/`
- [x] **Entitlement, RBAC & Scopes**: `capacity_booking` boolean entitlement, `occurrences:read`/`occurrences:write` RBAC permissions, and `capacity:read` (`16384`) / `capacity:write` (`32768`) Bearer scopes with widened `PositiveIntegerField` (`1..65535`) align across all 5 artifacts
- [x] **OpenAPI & Staging Delta**: Exact `+5` paths (`95 -> 100`) and `+7` operations (`126 -> 133`) plus `occurrences` in `deploy/staging/nginx.conf` match across `contracts/capacity-occurrences.md`, `plan.md`, and `tasks.md`
- [x] **Events & Audit Parity**: All 6 PII-free `occurrence.*` event types (`occurrence.created`, `occurrence.updated`, `occurrence.capacity_changed`, `occurrence.closed`, `occurrence.reopened`, `occurrence.cancelled`) match across `spec.md`, `data-model.md`, `contracts/`, `plan.md`, and `tasks.md`
- [x] **Parallel Track Isolation**: Backend (`T001`–`T012`) and Frontend (`T013`–`T016`) file lists have zero overlapping files and explicit verification commands

## Notes

- Ready for immediate parallel execution by `backend` and `frontend` workers.
