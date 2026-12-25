# Tasks: P5.04 Landing Page & Opt-In Waitlist

- [x] T01 Create Spec Kit artifacts (`spec.md`, `plan.md`, `tasks.md`) in `specs/044-landing-page-waitlist/`.
- [x] T02 Implement pure-Python domain rules in `apps/workspaces/domain/waitlist.py`.
- [x] T03 Implement application service, repository protocol, and rate limiter in `apps/workspaces/application/waitlist.py`.
- [x] T04 Implement DRF API views in `apps/workspaces/api/waitlist_views.py` with RFC 9457 errors, `no-store`, and `Modora-Request-Id`.
- [x] T05 Add unit and API contract tests in `apps/workspaces/tests/test_waitlist.py`.
- [x] T06 Add typed frontend API client in `frontend/src/public/waitlistApi.ts`.
- [x] T07 Add bilingual AR/EN RTL/LTR landing page in `frontend/src/public/LandingPage.tsx`.
- [x] T08 Add Playwright E2E spec in `frontend/tests/landing-waitlist.spec.ts` using route mocks.
- [ ] T09 Coordinator integration: add `WaitlistEntry` model + migration, wire URLs/OpenAPI, mount `LandingPage` in `App.tsx`, and run full E2E + backend suites.
