# Specification Quality Checklist: Reserve Quantities with Expiring Holds (P8.02)

**Purpose**: Validate specification completeness, cross-artifact consistency, and P8.03 readiness before parallel implementation  
**Created**: 2026-12-26  
**Feature**: [spec.md](../spec.md) · [data-model.md](../data-model.md) · [contracts/capacity-holds.md](../contracts/capacity-holds.md) · [plan.md](../plan.md) · [tasks.md](../tasks.md)

## Content & Specification Quality

- [x] Clear user value and business scenarios (expiring seat holds preventing overselling on departures, cohorts, classes, and event sessions)
- [x] All mandatory sections completed (`Overview`, `User Scenarios & Testing`, `Edge Cases`, `Functional Requirements`, `Key Entities`, `Success Criteria`, `Assumptions & Scope Boundaries`)
- [x] Zero `[NEEDS CLARIFICATION]` markers remain
- [x] Requirements (`FR-001`–`FR-008`) are testable, deterministic, and unambiguous
- [x] Success criteria (`SC-001`–`SC-004`) are measurable and verifiable
- [x] Clean separation from P8.03 (confirm, release/cancel, expiry sweep + P8 Exit Check) with zero schema rework required when P8.03 lands

## Cross-Artifact Consistency (`speckit-analyze` Verification)

- [x] **Entity & Migration Consistency**: `CapacityBooking` fields, 6 constraints (including P8.03-ready `booking_cap_status_shape`), and 4 indexes (including partial `booking_cap_due_expiry_idx`) match identically across `spec.md`, `data-model.md`, `plan.md`, and `tasks.md` (`apps/booking/migrations/0012_capacity_booking.py`, `apps/workspaces/migrations/0011_capacity_booking_audit.py`)
- [x] **Strict DDD Boundaries**: Zero cross-app ORM FKs (`customer_id` is `UUIDField`); `apps/booking` accesses `customers` strictly through `apps/customers/application/capacity_customers.py` DTOs and `catalog` through `apps/catalog/application/capacity_offerings.py`; `apps/booking/domain/capacity_bookings.py` is pure stdlib; `apps/booking/api/capacity_booking_views.py` imports zero `domain/`/`models`/`infrastructure/`
- [x] **Security & Admission Ordering**: Pre-transaction `_admit_write` (auth + RBAC/scope + Redis session write rate limiting + `capacity_booking` entitlement) executes BEFORE `Idempotency-Key` and body validation; locked authority (`lock=True`) executes BEFORE `IdempotencyService.run_atomic` so revoked callers cannot commit or replay
- [x] **Concurrency & Invariant I6**: Deterministic lock order (`Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` `SELECT ... FOR UPDATE`) + conditional atomic `Occurrence` update (`reserved_quantity <= total_capacity - quantity`, bumping `version`) prevents overselling under real PostgreSQL contention
- [x] **OpenAPI & Staging Delta**: Exact `+2` paths (`100 -> 102`) and `+3` operations (`133 -> 136`) plus `capacity_bookings` in `deploy/staging/nginx.conf` match across `contracts/capacity-holds.md`, `plan.md`, and `tasks.md`
- [x] **Events & Audit Parity**: Minimal PII-free `capacity_booking.held` outbox event and `WorkspaceAuditEntry` action match across all artifacts (zero customer PII or occurrence title)
- [x] **Parallel Track Isolation**: Backend (`T001`–`T011`) and Frontend (`T012`–`T015`) file lists have zero overlapping files and explicit verification commands

## Notes

- Ready for immediate parallel execution by `backend` and `frontend` workers.
