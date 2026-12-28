# API Contract: Menu Items & Availability (P11.01)

All authenticated endpoints require `Modora-Workspace: <workspace_uuid>` (for session callers) or Bearer `ApiCredential` (`Authorization: Bearer mdc_...`), plus active `orders` workspace entitlement. All responses include `Modora-Request-Id` and `Cache-Control: no-store`.

## 1. `GET /v1/menu_items`
- **Auth**: Session (`menu:read`) or Bearer (`menu:read`).
- **Query params**:
  - `status` (optional): `draft | published | archived`
  - `is_available` (optional): `true | false`
  - `limit` (optional, default 25, 1..100)
  - `cursor` (optional, opaque signed cursor)
- **200 OK**:
```json
{
  "items": [
    {
      "id": "uuid",
      "name_en": "Flat White",
      "name_ar": "فلات وايت",
      "description_en": "Double ristretto with velvety milk",
      "description_ar": "إسبريسو مزدوج مع حليب مخملي",
      "category_en": "Coffee",
      "category_ar": "قهوة",
      "display_order": 1,
      "price_minor": 6500,
      "currency": "EGP",
      "status": "published",
      "is_available": true,
      "location_id": null,
      "branch_id": null,
      "department_id": null,
      "version": 2,
      "published_at": "2026-12-27T12:00:00Z",
      "archived_at": null,
      "created_at": "2026-12-27T11:00:00Z",
      "updated_at": "2026-12-27T12:00:00Z"
    }
  ],
  "next_cursor": null
}
```

## 2. `POST /v1/menu_items`
- **Auth**: Session (`menu:write`, CSRF + Origin) or Bearer (`menu:write`).
- **Request Body**:
```json
{
  "name_en": "Flat White",
  "name_ar": "فلات وايت",
  "description_en": "Double ristretto with velvety milk",
  "description_ar": "إسبريسو مزدوج مع حليب مخملي",
  "category_en": "Coffee",
  "category_ar": "قهوة",
  "display_order": 1,
  "price_minor": 6500,
  "currency": "EGP",
  "is_available": true,
  "location_id": null,
  "branch_id": null,
  "department_id": null
}
```
- **201 Created**: Returns `MenuItem` JSON + `ETag: "1"`.
- **Errors**: `400 validation_error` (currency mismatch, negative price, invalid location/org scope), `403 permission_denied` / `entitlement_required`, `429 rate_limited`.

## 3. `GET /v1/menu_items/{id}`
- **Auth**: Session (`menu:read`) or Bearer (`menu:read`).
- **200 OK**: Returns `MenuItem` JSON + `ETag: "<version>"`.
- **Errors**: `404 not_found` (unknown, cross-tenant, or outside `ActorScope`).

## 4. `PATCH /v1/menu_items/{id}`
- **Auth**: Session (`menu:write`, CSRF + Origin) or Bearer (`menu:write`).
- **Headers**: `If-Match: "<version>"` (required -> `428 precondition_required` if missing, `412 precondition_failed` if stale).
- **Request Body**: Partial update of mutable fields (`name_en`, `name_ar`, `description_en`, `description_ar`, `category_en`, `category_ar`, `display_order`, `price_minor`, `currency`, `is_available`, `location_id`, `branch_id`, `department_id`).
- **200 OK**: Updated `MenuItem` JSON + updated `ETag`.
- **Errors**: `409 invalid_state_transition` if item is `archived`.

## 5. Lifecycle Actions (`publish`, `unpublish`, `archive`)
- `POST /v1/menu_items/{id}/publish` (`draft -> published`)
- `POST /v1/menu_items/{id}/unpublish` (`published -> draft`)
- `POST /v1/menu_items/{id}/archive` (`draft | published -> archived`)
- **Auth**: Session (`menu:write`, CSRF + Origin) or Bearer (`menu:write`).
- **Headers**: `If-Match: "<version>"` (required).
- **200 OK**: Updated `MenuItem` JSON + updated `ETag`.
- **Errors**: `409 invalid_state_transition`, `412 precondition_failed`, `428 precondition_required`, `404 not_found`.

## 6. `GET /v1/public/profiles/{slug}/menu`
- **Auth**: None (unauthenticated public read).
- **Rate Limit**: `PUBLIC_ORDERS_LIMITS["read"]` (`source: 120/60s`).
- **Headers**: `Cache-Control: no-store`, `Modora-Request-Id`.
- **200 OK**: Returns ONLY `status="published"` items ordered by `(display_order, created_at, id)`. Never returns `workspace_id`, `branch_id`, `department_id`, `draft`, or `archived` items.
```json
{
  "profile_slug": "cairo-roasters",
  "currency": "EGP",
  "items": [
    {
      "id": "uuid",
      "name_en": "Flat White",
      "name_ar": "فلات وايت",
      "description_en": "Double ristretto with velvety milk",
      "description_ar": "إسبريسو مزدوج مع حليب مخملي",
      "category_en": "Coffee",
      "category_ar": "قهوة",
      "display_order": 1,
      "price_minor": 6500,
      "currency": "EGP",
      "is_available": true,
      "location_id": null
    }
  ]
}
```
- **Errors**: `404 not_found` (unknown slug, unpublished profile, or `orders` entitlement disabled), `429 rate_limited`.
