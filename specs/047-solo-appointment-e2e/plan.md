# Implementation Plan: P5.07 — Solo Appointment End-to-End Scenario

## Verification Layers

1. **Contract & Unit**: `ruff check`, `pytest tests/test_openapi_contract.py tests/test_ops_scripts.py`, and domain/API tests.
2. **Frontend Route-Mocked E2E**: Playwright tests for landing/waitlist, daily summary, plan access, and support audit at 320px and 1280px (EN/LTR and AR/RTL).
3. **Live Full-Stack E2E (Docker-backed)**: Compose stack with PostgreSQL, Redis, Celery worker, and webhook receiver stub exercising UI + external `/v1` API + signed webhook delivery.

## Gate

Run with local Docker Compose, Node.js 24 and Playwright Chromium installed.

```sh
python3 scripts/verify-registration-local.py --solo-appointment
```

The verifier starts a disposable stack with Mailpit, creates a fresh workspace
through Chromium, and verifies signed Celery deliveries against an HTTP receiver
bound to loopback inside the worker container. It checks the external Bearer API
and delivery history before removing the Compose stack and database volume.
