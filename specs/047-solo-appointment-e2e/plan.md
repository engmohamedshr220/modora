# Implementation Plan: P5.07 — Solo Appointment End-to-End Scenario

## Verification Layers

1. **Contract & Unit**: `ruff check`, `pytest tests/test_openapi_contract.py tests/test_ops_scripts.py`, and domain/API tests.
2. **Frontend Route-Mocked E2E**: Playwright tests for landing/waitlist, daily summary, plan access, and support audit at 320px and 1280px (EN/LTR and AR/RTL).
3. **Live Full-Stack E2E (Docker-backed)**: Compose stack with PostgreSQL, Redis, Celery worker, and webhook receiver stub exercising UI + external `/v1` API + signed webhook delivery.

## Gate

Live full-stack execution is explicitly gated on Docker Desktop availability in the operator environment.
