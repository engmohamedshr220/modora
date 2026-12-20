# Modora progress and release evidence

[Feature roadmap](roadmap.md) · [Development environment](development.md)

**Baseline review** 2026-12-20  
**Current phase** P0, engineering baseline  
**Next item** P0.01, define domain boundaries and the first use case.  
**Production availability** No scenario has release evidence yet.

## Completed setup

| Item | Evidence | Verification boundary |
| --- | --- | --- |
| Local repository initialized | Git status shows an unborn main branch | No initial commit at review |
| Repository guidance and architecture recorded | [Architecture](architecture.md), [environment report](../AI_ENVIRONMENT_SETUP_REPORT.md), AGENTS.md and project skills | Documentation present |
| Tool configuration prepared | pyproject.toml, .pre-commit-config.yaml and .specify/ | Configuration present, execution pending |
| Feature sequence and release tracking documented | [Roadmap](roadmap.md) and this ledger | Planning only |

At review the repository contains no application implementation, migrations or product tests. No API, webhook, infrastructure or production checks have passed on record.

## How to update this ledger

- Update the relevant row in the same change as the feature. Use Planned, In progress, Blocked, Implemented or Verified. Record a blocker and the next action when work stops.
- Component cells start at “—” (unassessed). Use Pending, Built, Pass or Fail. Use N/A with a reason for inapplicable components. A scenario always requires UI, API and webhook evidence.
- For Verified, require passing applicable checks and dated evidence with the spec, revision, test command or CI run, environment and result. Link partial evidence as work progresses. Reopen rows when a regression invalidates a pass.
- Record deployment separately per scenario. Only mark Live after the roadmap release checks pass and an authorized deployment is verified. Add a row for each new example, including examples that reuse existing features.

## Scenario releases

| Scenario | Required features | UI | External client | Signed receiver | Recovery and isolation | Deployment evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Solo appointments, private clinic administration | P0–P5 | — | — | — | — | — | — | Planned |

## Feature ledger

### P0 — Engineering baseline

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P0.01 | Domain vocabulary, ownership boundaries, initial ERD and contract conventions | Planned | — | — | — | — | — | — |
| P0.02 | Local Django, PostgreSQL, Redis and worker runtime | Planned | — | — | — | — | — | — |
| P0.03 | React shell with Arabic, English and bidirectional layout | Planned | — | — | — | — | — | — |
| P0.04 | CI, migrations, integration test database and isolated staging | Planned | — | — | — | — | — | — |

### P1 — Identity and tenancy

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1.01 | Register and verify an account | Planned | — | — | — | — | — | — |
| P1.02 | Sign in, expire and revoke sessions | Planned | — | — | — | — | — | — |
| P1.03 | Recover account access | Planned | — | — | — | — | — | — |
| P1.04 | Create one owned workspace with safe retries | Planned | — | — | — | — | — | — |
| P1.05 | Manage locale, currency and time zone | Planned | — | — | — | — | — | — |
| P1.06 | Resolve membership and role permissions | Planned | — | — | — | — | — | — |
| P1.07 | Check module entitlements and limits | Planned | — | — | — | — | — | — |
| P1.08 | Record scoped audit history | Planned | — | — | — | — | — | — |

### P2 — Developer access and event delivery

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P2.01 | Issue, scope, rotate and revoke workspace credentials | Planned | — | — | — | — | — | — |
| P2.02 | Publish versioned OpenAPI, error and pagination contracts | Planned | — | — | — | — | — | — |
| P2.03 | Enforce shared rate limits and idempotent writes | Planned | — | — | — | — | — | — |
| P2.04 | Manage endpoint subscriptions and signing secrets | Planned | — | — | — | — | — | — |
| P2.05 | Persist committed events and retry signed deliveries | Planned | — | — | — | — | — | — |
| P2.06 | Inspect failures and replay authorized events | Planned | — | — | — | — | — | — |
| P2.07 | Provide isolated sandbox, test data and developer quickstart | Planned | — | — | — | — | — | — |
| P2.08 | Integrate workspace settings end to end | Planned | — | — | — | — | — | — |

### P3 — Business setup

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P3.01 | Manage a professional profile | Planned | — | — | — | — | — | — |
| P3.02 | Configure a service location | Planned | — | — | — | — | — | — |
| P3.03 | Define services, price and duration | Planned | — | — | — | — | — | — |
| P3.04 | Assign providers to services and locations | Planned | — | — | — | — | — | — |
| P3.05 | Manage scoped customer contacts and identity rules | Planned | — | — | — | — | — | — |
| P3.06 | Save, resume and confirm onboarding with eligible modules | Planned | — | — | — | — | — | — |
| P3.07 | Preview, publish and unpublish a public profile | Planned | — | — | — | — | — | — |

### P4 — Appointment scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P4.01 | Set weekly provider hours | Planned | — | — | — | — | — | — |
| P4.02 | Apply breaks, holidays and exceptions | Planned | — | — | — | — | — | — |
| P4.03 | Configure buffers and booking policies | Planned | — | — | — | — | — | — |
| P4.04 | Query availability in the location time zone | Planned | — | — | — | — | — | — |
| P4.05 | Reserve an exclusive appointment atomically | Planned | — | — | — | — | — | — |
| P4.06 | Record an appointment from the dashboard | Planned | — | — | — | — | — | — |
| P4.07 | Accept public bookings under the selected identity policy | Planned | — | — | — | — | — | — |
| P4.08 | Confirm or decline eligible requests | Planned | — | — | — | — | — | — |
| P4.09 | Reschedule without losing the original slot on failure | Planned | — | — | — | — | — | — |
| P4.10 | Cancel and release availability once | Planned | — | — | — | — | — | — |
| P4.11 | Record attendance, completion and no-show | Planned | — | — | — | — | — | — |
| P4.12 | View calendar and booking history | Planned | — | — | — | — | — | — |
| P4.13 | Send authorized transactional confirmations | Planned | — | — | — | — | — | — |

### P5 — First production release

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P5.01 | Show daily bookings and next actions | Planned | — | — | — | — | — | — |
| P5.02 | Manage plan access and enforce usage limits | Planned | — | — | — | — | — | — |
| P5.03 | Operate support and administration with audited access | Planned | — | — | — | — | — | — |
| P5.04 | Publish bilingual landing page, availability labels and opt-in waitlist | Planned | — | — | — | — | — | — |
| P5.05 | Measure onboarding and first completed booking | Planned | — | — | — | — | — | — |
| P5.06 | Exercise alerts, backups, restore and rollback | Planned | — | — | — | — | — | — |
| P5.07 | Run the solo appointment scenario through UI and external client | Planned | — | — | — | — | — | — |
| P5.08 | Deploy an authorized release and verify production health | Planned | — | — | — | — | — | — |

### P6 — Teams and locations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P6.01 | Invite and revoke staff | Planned | — | — | — | — | — | — |
| P6.02 | Scope roles by branch and department | Planned | — | — | — | — | — | — |
| P6.03 | Coordinate schedules across authorized locations | Planned | — | — | — | — | — | — |

### P7 — Exclusive resources

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P7.01 | Register bookable resources | Planned | — | — | — | — | — | — |
| P7.02 | Reserve rooms, courts or equipment with required providers | Planned | — | — | — | — | — | — |

### P8 — Capacity reservations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P8.01 | Define departures or session occurrences | Planned | — | — | — | — | — | — |
| P8.02 | Reserve quantities with expiring holds | Planned | — | — | — | — | — | — |
| P8.03 | Confirm, expire or release seats atomically | Planned | — | — | — | — | — | — |

### P9 — Sales workflows

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P9.01 | Capture leads | Planned | — | — | — | — | — | — |
| P9.02 | Move deals through a pipeline | Planned | — | — | — | — | — | — |
| P9.03 | Assign follow-ups | Planned | — | — | — | — | — | — |

### P10 — Payments and billing

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P10.01 | Initiate provider-neutral checkout | Planned | — | — | — | — | — | — |
| P10.02 | Verify provider callbacks and reconcile unknown outcomes | Planned | — | — | — | — | — | — |
| P10.03 | Handle refunds | Planned | — | — | — | — | — | — |
| P10.04 | Issue billing records | Planned | — | — | — | — | — | — |

### P11 — Menus and orders

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P11.01 | Publish menu items and availability | Planned | — | — | — | — | — | — |
| P11.02 | Submit an order with price snapshots | Planned | — | — | — | — | — | — |
| P11.03 | Process and complete orders | Planned | — | — | — | — | — | — |

### P12 — Cases and documents

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P12.01 | Manage cases and parties | Planned | — | — | — | — | — | — |
| P12.02 | Authorize private document access | Planned | — | — | — | — | — | — |
| P12.03 | Track tasks and deadlines | Planned | — | — | — | — | — | — |

### P13 — Organization scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P13.01 | Manage departments and provider assignments | Planned | — | — | — | — | — | — |
| P13.02 | Authorize cross-workspace free/busy sharing | Planned | — | — | — | — | — | — |
| P13.03 | Coordinate rooms, transfers and waitlists | Planned | — | — | — | — | — | — |

## Dependencies and open decisions

- P0 requires a reproducible PostgreSQL and Redis environment, frontend checks and CI. The initialization report records these as pending.
- P2 requires a credential model and documented scopes. Verify the complete sandbox path before relying on it in P3.
- P4 requires decisions on guest identity, approval, slot consumption, expiry and cancellation policy.
- P5 requires launch packaging, access limits and commercial terms. Confirm each advertised workflow against the release checklist.
- P10 requires verified XCash and Easy Cash provider specifications for their respective adapters. This dependency is local to payment work.
- The initialization report flags a global StitchMCP credential for manual rotation and remediation. Resolution is unverified.

## Evidence log

| Date | IDs | Revision or run | Environment and check | Result and remaining work |
| --- | --- | --- | --- | --- |
| 2026-12-20 | Setup | Local working tree | Repository inventory and Git status | Guidance and configuration present. Product implementation and runtime verification pending. |
