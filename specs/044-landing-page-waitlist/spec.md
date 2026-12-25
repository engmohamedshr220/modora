# Feature Specification: Bilingual Landing Page, Availability Labels & Opt-In Waitlist (P5.04)

**Feature ID**: `P5.04`
**Branch**: `feat/p5-release`
**Status**: Draft for integration

## Summary

Publish a bilingual (Arabic/English, RTL/LTR) public landing page that accurately reflects Modora's verified release scope. Only the verified solo appointment scenario (`solo_appointments`) is advertised as `available` with direct links to `/register` and `/sign-in`. All planned P6–P13 offerings are labeled `coming_soon` with an optional, explicit opt-in waitlist.

## Actors & Use Cases

- **Anonymous visitor (EN/AR)**: Views Modora's value proposition, checks which capabilities are currently available versus coming soon, navigates to `/register` or `/sign-in` for solo appointments, or optionally joins the waitlist for a planned `coming_soon` offering.
- **API client**: Reads `GET /v1/public/offerings` for canonical availability labels and submits `POST /v1/public/waitlist` with explicit opt-in consent.

## Availability-Label Truth Rules

| Offering slug | Status | Release reference | Waitlist allowed |
| --- | --- | --- | --- |
| `solo_appointments` | `available` | P0–P5 verified solo appointment scenario | No (`409` / `400` rejected) |
| `team_scheduling` | `coming_soon` | P6 | Yes |
| `resources` | `coming_soon` | P7 | Yes |
| `capacity` | `coming_soon` | P8 | Yes |
| `crm` | `coming_soon` | P9 | Yes |
| `payments` | `coming_soon` | P10 | Yes |
| `orders` | `coming_soon` | P11 | Yes |
| `legal` | `coming_soon` | P12 | Yes |

No planned offering may be advertised as `available` until its roadmap release checks pass.

## Invariants & Policies

1. **Explicit opt-in consent**: Waitlist submission requires `consent: true` (strict boolean). Omitted, `false`, or non-boolean values are rejected with RFC 9457 `400`.
2. **Email normalization & validation**: Emails are trimmed, lowercased, bounded to 254 characters, and validated against a basic RFC-safe pattern.
3. **Minimal data & privacy**: Only normalized email, `locale` (`en`/`ar`), `offering_slug`, `consent_given_at`, and deterministic `fingerprint` (SHA-256 of `email:offering_slug`) are stored. No IP addresses, names, or secrets are persisted or logged.
4. **Idempotent submission**: Duplicate `(email, offering_slug)` submissions return `200` with `already_registered: true` (never leaking extra account metadata).
5. **Anti-abuse / rate limiting**: `POST /v1/public/waitlist` enforces shared server-side rate limiting (Redis counter by hashed client key) and returns RFC 9457 `429` with `Retry-After` when exceeded.
6. **Cache control & tracing**: Responses include `Cache-Control: no-store` on waitlist writes and `Modora-Request-Id` on all responses.

## Acceptance Criteria

- `GET /v1/public/offerings` returns bilingual labels (`name_en`, `name_ar`, `status`, `waitlist_enabled`) with `solo_appointments` as `available` and planned offerings as `coming_soon`.
- `POST /v1/public/waitlist` rejects missing/false consent, invalid email, unknown slug, and `solo_appointments` (`available` offering).
- `POST /v1/public/waitlist` accepts valid opt-in requests, deduplicates by fingerprint, and enforces Redis rate limiting.
- Landing page renders cleanly in EN/LTR and AR/RTL at `320px` and `1280px` with zero horizontal overflow, accessible labels, privacy notice, and clear confirmation/error states.
