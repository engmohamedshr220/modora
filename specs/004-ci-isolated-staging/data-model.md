# Verification Records — P0.04

## Candidate revision

| Field | Rule |
| --- | --- |
| `revision` | Full commit SHA. CI records the checked-out SHA and verifies it matches the event SHA. |
| `repository`, `workflow`, `event`, `branch` | CI records provenance. Staging accepts the approved workflow in the canonical repository for a `push` on `main`. |
| `run_id`, `run_attempt` | Positive integers. Together they identify the run and its particular attempt. |
| `checks` | Backend, frontend and aggregate check results with step identifiers. Aggregate success requires successful backend and frontend jobs. |

A candidate moves from pending to passed, failed, or cancelled for a named attempt. Staging admission requires a completed, successful attempt for the same revision. The record is available through CI metadata and summaries.

## Integration test project

| Field | Rule |
| --- | --- |
| `project_id` | Generated, unique Compose project name with a distinct CI prefix and a run/attempt or random local suffix. |
| `owner_state` | Private temporary record associates the invocation with the engine and project. Teardown verifies ownership and labels before deleting resources. |
| `database_role`, `database_name` | Generated for the invocation. Django's test runner selects a separate test database in the same PostgreSQL instance. |
| `resources` | Containers, networks and volumes owned by the Compose project. Database and Redis use private service addresses. |

The project moves through allocation, verification and cleanup. CI retains only operational evidence. Credentials are passed through a private generated env file and removed during cleanup. Each run cleans up independently of other runs.

## Staging rehearsal

| Field | Rule |
| --- | --- |
| `project_id`, `revision`, `repository`, `run_id`, `run_attempt` | Identify a staging project and its admitted CI candidate. |
| `started_at`, `finished_at`, `result` | UTC timestamps and result of the attempt. Result is `ready` or `failed` at completion. |
| `checks` | Outcomes of candidate admission, configuration, migrations, backend health, worker probe, authenticated shell switch and unauthenticated shell denial. A later check may be pending when a prior check fails. |
| `failed_step`, `cleanup_result` | Safe identifiers for the failed operation and teardown outcome when applicable. |

Candidate validation precedes configuration and migration. Readiness follows successful startup and smoke checks. A failed rehearsal records the failed step and stops serving. Stopping a ready rehearsal ends its availability and preserves its non-secret evidence. Store evidence in a private operator path and publish the redacted summary to the ledger. These records need no application tables.
