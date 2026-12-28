# API Contract — Billing Records, Invoices & Dues (P10.04)

All endpoints live under `/v1/`, require `Accept: application/json`, support session auth (`Modora-Workspace` + CSRF) and Bearer API credentials (`billing:read` / `billing:write`), and enforce the `billing` module entitlement.

## 1. Create Draft Billing Record

### `POST /v1/billing_records`
- **Permission / Scope**: `billing:write` (`owner`, `receptionist`, or `billing:write` credential)
- **Headers**: `Idempotency-Key: <required, max 255 chars>`
- **Rate Limit**: `BILLING_LIMITS["write"]`
- **Request Body**:
```json
{
  "record_type": "invoice",
  "currency": "EGP",
  "tax_minor": 3500,
  "discount_minor": 1000,
  "customer_id": "uuid (optional)",
  "branch_id": "uuid (optional)",
  "department_id": "uuid (optional)",
  "payable_ref_type": "appointment",
  "payable_ref_id": "uuid (optional)",
  "due_at": "2027-01-15T23:59:59Z",
  "line_items": [
    {"description": "Consultation", "quantity": 2, "unit_amount_minor": 10000},
    {"description": "Lab fee", "quantity": 1, "unit_amount_minor": 5000}
  ]
}
```
- **Response `201 Created`**:
```json
{
  "id": "uuid",
  "record_type": "invoice",
  "invoice_number": null,
  "status": "draft",
  "currency": "EGP",
  "subtotal_minor": 25000,
  "tax_minor": 3500,
  "discount_minor": 1000,
  "total_minor": 27500,
  "paid_minor": 0,
  "refunded_minor": 0,
  "balance_due_minor": 27500,
  "customer_id": "uuid",
  "branch_id": null,
  "department_id": null,
  "payable_ref_type": "appointment",
  "payable_ref_id": "uuid",
  "due_at": "2027-01-15T23:59:59Z",
  "issued_at": null,
  "voided_at": null,
  "version": 1,
  "line_items": [
    {"id": "uuid", "description": "Consultation", "quantity": 2, "unit_amount_minor": 10000, "line_total_minor": 20000, "sort_order": 0},
    {"id": "uuid", "description": "Lab fee", "quantity": 1, "unit_amount_minor": 5000, "line_total_minor": 5000, "sort_order": 1}
  ],
  "created_at": "2026-12-27T21:00:00Z",
  "updated_at": "2026-12-27T21:00:00Z"
}
```
- Also sets strong `ETag: "1"`.

## 2. Read & Update Billing Records

### `GET /v1/billing_records`
- **Permission / Scope**: `billing:read`
- **Query Params**: `status` (`draft|issued|partially_paid|paid|void`), `record_type` (`invoice|receipt|due|credit_note`), `customer_id`, `limit` (default 25, max 100), `cursor` (signed).
- **Ordering**: `(-created_at, -id)`. Uses `prefetch_related("line_items")` (bounded query count).

### `GET /v1/billing_records/{record_id}`
- **Permission / Scope**: `billing:read`
- **Response**: `200 OK` (with strong `ETag`) or `404 not_found`.

### `PATCH /v1/billing_records/{record_id}`
- **Permission / Scope**: `billing:write`
- **Headers**: `If-Match: "<version>"`
- **Rules**: Allowed ONLY when `status == "draft"`. Recalculates all minor-unit totals server-side.
- **Errors**: `404 not_found`, `409 stale_version`, `409 invalid_state_transition`.

## 3. Issue & Void Transitions

### `POST /v1/billing_records/{record_id}/issue`
- **Permission / Scope**: `billing:write`
- **Headers**: `Idempotency-Key: <required>`, `If-Match: "<version>"`
- **Rules**: Only `draft` records with `total_minor > 0` and at least 1 line item. Assigns sequential `invoice_number` (`INV-YYYY-000001`), sets `status="issued"`, `issued_at`, increments `version`, emits `billing_record.issued` event + audit.
- **Response `200 OK`**: Updated `BillingRecord` DTO with `invoice_number` and new `ETag`.

### `POST /v1/billing_records/{record_id}/void`
- **Permission / Scope**: `billing:write`
- **Headers**: `If-Match: "<version>"`
- **Rules**: Only `draft` or `issued` records with `paid_minor == 0`. Sets `status="void"`, `voided_at`, increments `version`, emits `billing_record.voided` event + audit.
- **Response `200 OK`**: Updated `BillingRecord` DTO.
- **Errors**: `409 invalid_state_transition` if `paid_minor > 0` or already `paid`/`void`.

## 4. Transactional Events (`billing_record.issued`, `billing_record.voided`)

```json
{
  "object": "billing_record",
  "id": "uuid",
  "record_type": "invoice",
  "invoice_number": "INV-2026-000001",
  "status": "issued",
  "currency": "EGP",
  "total_minor": 27500,
  "paid_minor": 0,
  "updated_at": "2026-12-27T21:02:00Z"
}
```
> Excludes customer contact details and free-text line item descriptions.
