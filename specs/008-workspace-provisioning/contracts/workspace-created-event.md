# Event Contract — workspace.created v1

Record once when the workspace, active owner membership and retry receipt commit. There is no emission on replay, conflict, or rollback. The initial membership is part of the workspace creation transition. Its activation does not produce another event.

```json
{
  "id": "e51bb5e3-9a88-4d98-bea8-54aab61aacb0",
  "type": "workspace.created",
  "version": 1,
  "occurred_at": "2026-12-23T10:00:00Z",
  "workspace_id": "c954be4e-e891-4345-9191-b4084a057bb3",
  "request_id": "9aca3dc0-8e17-4a3b-9c09-bab217eba5c2",
  "actor": {"type": "member", "id": "73c069c5-ce82-46d5-bbe8-d3f5d611e713"},
  "data": {
    "object": "workspace",
    "id": "c954be4e-e891-4345-9191-b4084a057bb3",
    "updated_at": "2026-12-23T10:00:00Z"
  }
}
```

- `id` is stable. `workspace_id` and `data.id` match the new workspace. `actor.id` is its active owner membership UUID.
- `occurred_at` and `data.updated_at` are the UTC transition time saved by the same transaction. `request_id` is the original request UUID. The general event envelope permits null for system jobs.
- Exclude workspace name, account ID, contact details, secrets and retry data. The model and record operation belong to integrations.
- P1.04 records the event locally. Subscription, signing, delivery and replay are P2 work.

[Conventions](../../../docs/contract-conventions.md#part-b--events-and-webhook-delivery) · [Data model](../data-model.md)
