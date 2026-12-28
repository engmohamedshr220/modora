# Specification Quality Checklist: Confirm, Expire or Release Seats Atomically & P8 Exit Check (P8.03)

**Purpose**: Validate specification completeness, cross-artifact consistency, and P8 Exit Check coverage before parallel implementation  
**Created**: 2026-12-26  
**Feature**: [spec.md](../spec.md) · [data-model.md](../data-model.md) · [contracts/capacity-hold-lifecycle.md](../contracts/capacity-hold-lifecycle.md) · [plan.md](../plan.md) · [tasks.md](../tasks.md)

## Content & Specification Quality

- [x] Clear user value covering full capacity reservation lifecycle (confirm, release/cancel, lazy + Celery Beat expiry, and Event/Training Session P8 Exit Check)
- [x] All mandatory sections completed with zero `[NEEDS CLARIFICATION]` markers
- [x] Requirements (`FR-001`–`FR-007`) and Success Criteria (`SC-001`–`SC-004`) are testable, deterministic, and unambiguous
- [x] Zero schema churn on `apps/booking` and `apps/integrations` (only one additive audit migration `apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`)

## Cross-Artifact Consistency (`speckit-analyze` Verification)

- [x] **Mutual Exclusivity & Double-Release Proof**: `confirm`/`cancel` require `hold_expires_at > now` (on `held`) while `expire` requires `hold_expires_at <= now`; guarded conditional updates on BOTH `CapacityBooking` and `Occurrence` prevent confirming expired holds and prevent double-releasing seats
- [x] **Global Deadlock-Free Lock Order**: `Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` -> `CapacityBooking (by id ASC)` holds identically across `OccurrenceService`, `CapacityBookingService`, and `CapacityHoldExpiryService`
- [x] **Zero Circular Imports & Strict DDD**: Dedicated `apps/booking/application/capacity_expiry.py` cleanly decouples `occurrences.py` and `capacity_bookings.py`; `domain/capacity_bookings.py` remains stdlib-only; `api/capacity_booking_views.py` imports zero `domain/`/`models`/`infrastructure/`
- [x] **Events & Audit Parity**: Completes the full Capacity event family (`capacity_booking.{held,confirmed,cancelled,expired}`) with PII-free payloads and canonical nil UUID `SYSTEM_ACTOR_ID` + `request_id=null` for `actor_type="system"` expiry
- [x] **OpenAPI & Staging Delta**: Exact `+2` paths (`102 -> 104`) and `+2` operations (`136 -> 138`) plus staging Nginx regex assertions match across all artifacts
- [x] **Parallel Track Isolation**: Backend (`T001`–`T011`) and Frontend (`T012`–`T014`) file lists have zero overlapping files and explicit verification commands

## Notes

- Ready for immediate parallel execution by `backend` and `frontend` workers.
