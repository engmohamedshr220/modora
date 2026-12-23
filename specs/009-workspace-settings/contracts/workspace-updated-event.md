# Workspace Updated Event Contract

Record one `workspace.updated` version 1 in the database transaction for each committed settings change.

```json
{
  "id": "6c2b8f0e-3f7a-4d0c-9a51-0d1f6c9e2a10",
  "type": "workspace.updated",
  "version": 1,
  "occurred_at": "2026-12-23T08:30:00Z",
  "workspace_id": "2f1c780a-375b-45f0-810e-7c2717658215",
  "request_id": "73e11d68-d2ca-4487-97f8-bb5fb9576810",
  "actor": {"type": "member", "id": "68b80ac0-571d-4791-900e-deec19ed63db"},
  "data": {
    "object": "workspace",
    "id": "2f1c780a-375b-45f0-810e-7c2717658215",
    "default_locale": "ar",
    "currency": "SAR",
    "time_zone": "Asia/Riyadh",
    "updated_at": "2026-12-23T08:30:00Z"
  }
}
```

The acting ID is the verified owner membership UUID. `data` contains all three committed defaults for this update, plus the workspace ID and timestamp. Use the new resource `updated_at` for `occurred_at` and the persisted request ID for correlation. Exclude the workspace name, account IDs, contact details, browser headers and credentials. Reuse the existing envelope and UUID generation. Reads, validation and access failures, no-ops, rolled-back writes, and stale versions have no event. P2 supplies subscriptions, publishing, signatures and retries. This record is separate from the P1.08 audit feature. [Event conventions](../../../docs/contract-conventions.md#part-b--events-and-webhook-delivery)
