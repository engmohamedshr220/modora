# Feature Specification — Menu Items & Availability (P11.01)

**Feature ID** `064-menu-items-availability`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P11.01 "Publish menu items and availability" and `AGENTS.md` / `docs/architecture.md` strict-DDD rules.

## Clarifications

No material product ambiguity blocks implementation. `apps/orders` owns the digital menu catalog (`MenuItem`) and all order aggregates (P11.02–P11.03). Every `MenuItem` stores bilingual AR/EN names and descriptions, optional bilingual category labels, `display_order`, exact integer minor-unit `price_minor` (`BigIntegerField >= 0`), `currency` matching the workspace's active currency, explicit lifecycle `status` (`draft | published | archived`), `is_available` boolean toggle, optional `location_id` (validated via read-only `apps/catalog/application/order_catalog.py`), optional `branch_id`/`department_id` (fail-closed `ActorScope`), and `version` for `ETag`/`If-Match` optimistic concurrency.

**Critical 32-bit `scope_mask` Migration**: Adding the four P11 credential scopes (`menu:read` = `2^30`, `menu:write` = `2^31`, `orders:read` = `2^32`, `orders:write` = `2^33`) overflows PostgreSQL signed 32-bit `int4` (`PositiveIntegerField` max `2,147,483,647`). Migration `apps/integrations/migrations/0020_orders_credential_scopes_bigint.py` MUST widen `ApiCredential.scope_mask` to `PositiveBigIntegerField` and raise `api_cred_valid_scopes` upper bound to `17_179_869_183` (`2^34 - 1`).

## User Scenarios & Testing

### User Story 1 — Create, update, and toggle availability of menu items (Priority P1)

An authorized workspace owner (or `menu:write` API credential) creates `draft` menu items with bilingual names (`name_en`, `name_ar`), optional descriptions and categories, `display_order`, `price_minor` in integer minor units, and `is_available`. The owner updates fields or toggles `is_available` with `If-Match`.

**Why this priority** Establishes the workspace's bilingual digital menu before publishing to customers or taking orders.

**Independent test** Create a menu item via `POST /v1/menu_items` with `price_minor=4500`, `currency` matching workspace currency (`EGP`). Verify `status="draft"`, `is_available=true`, `version=1`, `ETag: "1"`, and transactional `menu.item_created` event + audit entry. Update `price_minor=5000` and `is_available=false` via `PATCH /v1/menu_items/{id}` with `If-Match: "1"`; verify `version=2`, `ETag: "2"`, and `menu.item_updated` event + audit entry. Verify stale `If-Match: "1"` returns `412 precondition_failed`.

1. **Given** an authorized writer with the `orders` entitlement, **when** they `POST /v1/menu_items` with valid bilingual fields and `price_minor >= 0`, **then** a `draft` `MenuItem` is created in the workspace currency and `menu.item_created` event + audit entry commit atomically.
2. **Given** an existing `draft` or `published` `MenuItem`, **when** an authorized writer sends `PATCH /v1/menu_items/{id}` with matching `If-Match`, **then** fields update, `version` increments, and `menu.item_updated` commits atomically.
3. **Given** a `currency` that does not match the workspace's configured currency, **when** a caller creates or updates a `MenuItem`, **then** the request is rejected with `400 validation_error`.
4. **Given** a `location_id` that does not belong to the workspace or is inactive, **when** a caller creates or updates a `MenuItem`, **then** the request is rejected with `400 validation_error` (no cross-tenant leakage).

### User Story 2 — Publish, unpublish, and archive menu items (Priority P1)

An authorized writer transitions a menu item through its explicit lifecycle: `draft -> published`, `published -> draft`, and `{draft, published} -> archived`. Archived items are terminal and cannot be edited or re-published.

**Why this priority** Controls exactly which items are visible on the public menu and eligible for ordering.

**Independent test** Publish a draft item via `POST /v1/menu_items/{id}/publish` with `If-Match`; verify `status="published"`, `published_at` set, and `menu.item_published` emitted. Unpublish via `POST /v1/menu_items/{id}/unpublish`; verify `status="draft"` and `menu.item_unpublished`. Archive via `POST /v1/menu_items/{id}/archive`; verify `status="archived"`, `archived_at` set, and subsequent `PATCH` or `publish` fails with `409 invalid_state_transition`.

### User Story 3 — Read public menu for a published workspace profile (Priority P1)

An unauthenticated customer visits `GET /v1/public/profiles/{slug}/menu` (and the public menu UI on `/p/{slug}`). Only `published` items are returned (both `is_available=true` and `is_available=false` so customers can see "Sold out / غير متاح", while `draft` and `archived` items are never exposed). Unpublished or unknown slugs return `404`.

**Why this priority** Powers the public digital menu and feeds P11.02 public ordering without exposing private drafts or workspace internals.

**Independent test** Create one `draft`, one `published` (`is_available=true`), one `published` (`is_available=false`), and one `archived` item. Request `GET /v1/public/profiles/{slug}/menu` without auth; verify ONLY the two `published` items are returned, ordered by `(display_order, created_at, id)`, with `Cache-Control: no-store`, zero workspace internal IDs, and `404` when the profile is unpublished or `orders` entitlement is disabled.

## Requirements

### Functional Requirements

- **FR-001** — `apps/workspaces` MUST define module entitlement `orders` (`unit_limit=None`), permissions `menu:read` (`owner, receptionist, provider`), `menu:write` (`owner`), `orders:read` (`owner, receptionist, provider`), `orders:write` (`owner, receptionist, provider`), and audit actions `menu.item_created`, `menu.item_updated`, `menu.item_published`, `menu.item_unpublished`, `menu.item_archived` (plus P11.02/03 order actions in migration `0017_orders_entitlement_and_audit.py`).
- **FR-002** — `apps/integrations` MUST widen `ApiCredential.scope_mask` to `PositiveBigIntegerField`, add `menu:read` (`2^30`), `menu:write` (`2^31`), `orders:read` (`2^32`), `orders:write` (`2^33`), update `api_cred_valid_scopes` upper bound to `17_179_869_183`, and register all 11 P11 event types in `ALLOWED_EVENT_TYPES`.
- **FR-003** — `MenuItem` MUST enforce bilingual non-empty `name_en` and `name_ar` (1–160 chars), optional `description_en`/`description_ar` (0–1000 chars), optional `category_en`/`category_ar` (0–80 chars), `display_order >= 0`, integer `price_minor >= 0`, 3-letter uppercase `currency` matching workspace currency, `status` in `("draft", "published", "archived")`, `is_available` boolean, optional `location_id` validated via `apps/catalog/application/order_catalog.py`, optional `branch_id`/`department_id` (enforcing `department_id => branch_id`), and `version >= 1`.
- **FR-004** — Authenticated management endpoints (`GET/POST /v1/menu_items`, `GET/PATCH /v1/menu_items/{id}`, `POST /v1/menu_items/{id}/{publish,unpublish,archive}`) MUST support both browser session (CSRF + Origin) and Bearer `ApiCredential` (`menu:read` / `menu:write`), enforce `orders` entitlement, fail-closed `ActorScope`, `ORDERS_LIMITS` Redis rate limiting, and `If-Match` on all mutations to an existing item.
- **FR-005** — `GET /v1/public/profiles/{slug}/menu` MUST resolve published profile via `apps/catalog/application/publishing.py`, verify `orders` entitlement is active for that workspace, apply `PUBLIC_ORDERS_LIMITS` Redis rate limiting, return `Cache-Control: no-store`, and expose ONLY `published` menu items (never `draft` or `archived`, never internal `workspace_id`, `branch_id`, or `department_id`).
- **FR-006** — All committed menu mutations MUST record transactional PII-free integration events (`menu.item_*`) and workspace audit entries (`record_menu_audit`) in the same DB transaction.
- **FR-007** — `WorkspaceMenu.tsx` MUST provide a bilingual EN LTR / AR RTL menu management interface on `/account/workspace` (create, edit, availability toggle, publish/unpublish/archive, status filter) consuming the same `/v1/menu_items` API.

### Key Entities

- **MenuItem** — Workspace-scoped digital menu offering with bilingual metadata, integer minor-unit price, lifecycle state (`draft | published | archived`), and availability toggle.

## Success Criteria

- **SC-001** — `ApiCredential` with all scopes including `orders:write` (`2^33`) persists and validates cleanly on PostgreSQL (`PositiveBigIntegerField`).
- **SC-002** — Menu item CRUD, `ETag`/`If-Match` conflict detection (`412`/`428`), lifecycle transitions, tenant/scope isolation (`404`), and public menu filtering (`published` only) pass automated unit and integration tests.
- **SC-003** — `apps/orders/domain/` has zero Django/DRF imports; `apps/orders/api/` never imports `domain` or `models`; `apps/orders` never imports `apps/catalog/models.py` or `apps/workspaces/models.py`.
- **SC-004** — `WorkspaceMenu.tsx` passes TypeScript check, lint, build, and bilingual EN/AR verification.
