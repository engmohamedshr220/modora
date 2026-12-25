# Implementation Plan: Weekly provider hours

**Branch**: `feat/appointments`  
**Spec**: [Weekly provider hours](spec.md)

## Technical Context

Django, PostgreSQL, Redis-backed admission, React and TypeScript. Catalog owns weekly hours. API translates transport input and invokes catalog application workflows. The domain normalizes intervals without framework dependencies.

## Constitution Check

The Spec Kit constitution file contains template placeholders. Apply the repository's accepted architecture, contract conventions, coding restrictions, and AGENTS.md. Workspace-scoped authorization, transaction boundaries and external-event privacy are acceptance gates.

## Design

Use one versioned `ProviderSchedule` row, a unique tenant/provider/location key, and the existing catalog workspace lock. Use an explicit `appointment_booking` entitlement. Expose the [API contract](contracts/schedules.md) to the browser and existing catalog-scoped credentials. An authorized operator can grant the module to existing workspaces. Use a catalog application selector as the future cross-module read boundary for Booking. See [research](research.md) and [data model](data-model.md).

The [Stitch screen](https://stitch.withgoogle.com/projects/10084543633488553359) informed the placement of provider and location selectors, day groups, split intervals, and reload feedback in both directions.

## Specification analysis

T002–T004 cover FR-001–003. T001, T003, T004 and T007 cover FR-004. T005 and the live staging browser flow cover FR-005 and SC-001. T007 covers SC-002, including write races and rollback. T006 and T008 cover SC-003. Implementations share a contract for virtual version zero, canonical no-ops, stale writes, and closed days. The independent defensive review requested explicit regression checks for foreign provider and location IDs and for a member without owner permissions. Both are in T007.

## Verification

Run the [quickstart checks](quickstart.md), independent defensive security review, and integration verification before status changes.
