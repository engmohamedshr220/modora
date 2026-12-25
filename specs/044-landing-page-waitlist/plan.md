# Implementation Plan: P5.04 Landing Page & Opt-In Waitlist

## Architecture (Modular Monolith)

- **Domain (`apps/workspaces/domain/waitlist.py`)**: Pure Python, zero Django/DRF imports. Owns `OFFERINGS` catalog, availability-label truth mapping, `normalize_email`, `build_waitlist_fingerprint`, and `validate_waitlist_submission`.
- **Application (`apps/workspaces/application/waitlist.py`)**: Owns `WaitlistRepository` protocol, `RateLimiter` protocol, `WaitlistService` use cases (`list_offerings`, `join_waitlist`), and Redis-backed rate limiter helper. Logs zero PII or secrets.
- **API (`apps/workspaces/api/waitlist_views.py`)**: DRF views for `GET /v1/public/offerings` and `POST /v1/public/waitlist`. Emits RFC 9457 `application/problem+json` errors, `Cache-Control: no-store` on writes, and `Modora-Request-Id`.
- **Frontend (`frontend/src/public/waitlistApi.ts`, `frontend/src/public/LandingPage.tsx`)**: Typed API client and bilingual AR/EN RTL/LTR landing page with hero, available solo appointments section, coming-soon grid, and accessible opt-in waitlist form.

## Deferred Integration (Shared Files)

To avoid merge conflicts across parallel P5 workstreams, the following shared-file edits are documented for coordinator integration:
- `apps/workspaces/models.py`: Add `WaitlistEntry` model with unique constraint on `fingerprint`.
- `apps/workspaces/api/urls.py`: Wire `public/offerings/` and `public/waitlist/`.
- `modora/api/openapi.py`: Register both public endpoints.
- `frontend/src/App.tsx`: Render `<LandingPage locale={locale} />` for `/`.
