# API Contract: Providers & Assignments (`/v1/providers`, `/v1/provider_assignments`)

## Providers
- `GET /v1/providers?limit=25&cursor=...&is_active=...` -> `{next, previous, results: ProviderRecord[]}`
- `POST /v1/providers` -> `{display_name, membership_id?, link_current_member?, is_active?}` -> `201` + `ETag: "v1"` (`provider.created`)
- `GET /v1/providers/{id}` -> `200` + `ETag: "v<version>"` (or `404 not_found`)
- `PATCH /v1/providers/{id}` (`If-Match`) -> `200` + `ETag: "v<version>"` (`provider.updated` on real change)

## Provider Assignments
- `GET /v1/provider_assignments?limit=25&cursor=...&provider_id=...&service_id=...&location_id=...` -> `{next, previous, results: ProviderAssignmentRecord[]}`
- `POST /v1/provider_assignments` -> `{provider_id, service_id, location_id}` -> `201` (`provider.assigned`; `404` if any ID is cross-tenant/missing; `409 conflict` on duplicate)
- `DELETE /v1/provider_assignments/{id}` -> `204 No Content` (`provider.unassigned`; `404` if missing/cross-tenant)

## Event Payloads
- `provider.created` / `provider.updated`: `{object: "provider", id, membership_id, is_active, updated_at}`
- `provider.assigned` / `provider.unassigned`: `{object: "provider_assignment", id, provider_id, service_id, location_id, updated_at}`
