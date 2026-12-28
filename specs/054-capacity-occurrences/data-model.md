# Data Model: Define Departures or Session Occurrences (P8.01)

**Feature**: `054-capacity-occurrences`  
**Owner Modules**: `apps/booking` (`Occurrence`), `apps/workspaces` (`WorkspaceEntitlement`, `WorkspaceAuditEntry`), `apps/integrations` (`ApiCredential.scope_mask`, webhook `ALLOWED_EVENT_TYPES`), `apps/catalog` (read-only application DTO selectors; zero catalog schema change)

---

## 1. New Entity in `apps/booking/models.py`

### 1.1 `Occurrence` (Migration `apps/booking/migrations/0011_capacity_occurrence.py`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="occurrences")` | Owning tenant workspace |
| `service_id` | `UUIDField()` | Strict DDD UUID reference to active same-workspace `catalog.Service` with `booking_model="capacity"` (no cross-app FK; immutable after create) |
| `location_id` | `UUIDField()` | Strict DDD UUID reference to active same-workspace `catalog.Location` (no cross-app FK) |
| `provider_id` | `UUIDField(null=True, blank=True)` | Optional strict DDD UUID reference to active same-workspace `catalog.Provider` (no cross-app FK) |
| `branch_id` | `UUIDField(null=True, blank=True)` | Strict DDD UUID reference to `workspaces.Branch` (no cross-app FK; validated via `validate_active_org_scope`) |
| `department_id` | `UUIDField(null=True, blank=True)` | Strict DDD UUID reference to `workspaces.Department` (no cross-app FK; requires `branch_id`) |
| `title` | `JSONField(default=dict, blank=True)` | Optional bilingual override `{"ar": ..., "en": ...}` (max 120 chars/locale, no newlines/control chars; `{}` allowed) |
| `code` | `CharField(max_length=32, null=True, blank=True)` | Optional lowercase normalized `^[a-z0-9][a-z0-9_-]{0,31}$`, unique per `(workspace, code)` when non-null |
| `time_zone` | `CharField(max_length=64)` | IANA time zone snapshotted from target `Location.time_zone` at create / location change |
| `starts_at` | `DateTimeField()` | UTC start instant |
| `ends_at` | `DateTimeField()` | UTC end instant (`ends_at > starts_at`) |
| `total_capacity` | `PositiveIntegerField()` | Finite total seats (`1 <= total_capacity <= 100000`) |
| `reserved_quantity` | `PositiveIntegerField(default=0)` | System-managed active held + confirmed seats (`0 <= reserved_quantity <= total_capacity`; read-only via P8.01 API, mutated atomically in P8.02/P8.03) |
| `status` | `CharField(max_length=16, choices=Status, default=Status.SCHEDULED)` | `"scheduled"`, `"closed"`, or `"cancelled"` |
| `is_public` | `BooleanField(default=True)` | Eligibility for public discovery/booking in P8.02 |
| `version` | `PositiveIntegerField(default=1)` | Monotonic integer driving `ETag: "v<version>"` |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints:**
- `booking_occ_unique_ws_code`:
  ```python
  models.UniqueConstraint(
      fields=("workspace", "code"),
      condition=Q(code__isnull=False),
      name="booking_occ_unique_ws_code",
  )
  ```
- `booking_occ_valid_status`:
  ```python
  models.CheckConstraint(
      condition=Q(status__in=("scheduled", "closed", "cancelled")),
      name="booking_occ_valid_status",
  )
  ```
- `booking_occ_time_bounds`:
  ```python
  models.CheckConstraint(
      condition=Q(ends_at__gt=F("starts_at")),
      name="booking_occ_time_bounds",
  )
  ```
- `booking_occ_capacity_bounds`:
  ```python
  models.CheckConstraint(
      condition=Q(
          total_capacity__gte=1,
          total_capacity__lte=100000,
          reserved_quantity__gte=0,
          reserved_quantity__lte=F("total_capacity"),
      ),
      name="booking_occ_capacity_bounds",
  )
  ```
- `booking_occ_scope_hierarchy`:
  ```python
  models.CheckConstraint(
      condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
      name="booking_occ_scope_hierarchy",
  )
  ```
- `booking_occ_positive_version`:
  ```python
  models.CheckConstraint(
      condition=Q(version__gte=1),
      name="booking_occ_positive_version",
  )
  ```
- `booking_occ_valid_timestamps`:
  ```python
  models.CheckConstraint(
      condition=Q(updated_at__gte=F("created_at")),
      name="booking_occ_valid_timestamps",
  )
  ```

**PostgreSQL Indexes:**
- `booking_occ_ws_starts_idx`: `Index(fields=("workspace", "starts_at", "id"), name="booking_occ_ws_starts_idx")`
- `booking_occ_ws_svc_starts_idx`: `Index(fields=("workspace", "service_id", "status", "starts_at", "id"), name="booking_occ_ws_svc_starts_idx")`
- `booking_occ_ws_loc_starts_idx`: `Index(fields=("workspace", "location_id", "starts_at", "id"), name="booking_occ_ws_loc_starts_idx")`
- `booking_occ_ws_scope_idx`: `Index(fields=("workspace", "branch_id", "department_id"), name="booking_occ_ws_scope_idx")`

**Migration Dependency:** `("booking", "0010_appointment_resources")` and `("workspaces", "0010_capacity_booking_entitlement_and_audit")`.

---

## 2. Entity Updates in `apps/workspaces/models.py`

### 2.1 `WorkspaceEntitlement` (Migration `apps/workspaces/migrations/0010_capacity_booking_entitlement_and_audit.py`)

Expand `workspace_entitlement_valid_module_limit` check constraint to include `"capacity_booking"` as a boolean (`unit_limit IS NULL`) module:

```python
models.CheckConstraint(
    condition=(
        models.Q(
            module_code__in=(
                "professional_profile",
                "appointment_booking",
                "resource_management",
                "capacity_booking",
            ),
            unit_limit__isnull=True,
        )
        | models.Q(
            module_code="service_catalog",
            unit_limit__isnull=False,
            unit_limit__gte=0,
            unit_limit__lte=2147483647,
        )
    ),
    name="workspace_entitlement_valid_module_limit",
)
```

### 2.2 `WorkspaceAuditEntry` (Same Migration `0010_capacity_booking_entitlement_and_audit.py`)

Expand `workspace_audit_valid_action` check constraint to include the 6 new P8.01 occurrence audit actions (all `<= 32` chars):
- `occurrence.created` (18 chars)
- `occurrence.updated` (18 chars)
- `occurrence.capacity_changed` (27 chars)
- `occurrence.closed` (17 chars)
- `occurrence.reopened` (19 chars)
- `occurrence.cancelled` (20 chars)

**Audit `changed_fields` shapes (strictly PII-free; excludes `title`, `name`, `description`, `email`, `phone`, `token`):**
- `occurrence.created` / `occurrence.updated`:
  ```json
  {
    "occurrence_id": "<uuid>",
    "service_id": "<uuid>",
    "location_id": "<uuid>",
    "provider_id": "<uuid|null>",
    "code": "trip-0900",
    "status": "scheduled",
    "total_capacity": 25,
    "reserved_quantity": 0,
    "is_public": true,
    "branch_id": "<uuid|null>",
    "department_id": "<uuid|null>",
    "actor_type": "member"
  }
  ```
- `occurrence.capacity_changed`:
  ```json
  {
    "occurrence_id": "<uuid>",
    "service_id": "<uuid>",
    "location_id": "<uuid>",
    "previous_total_capacity": 25,
    "total_capacity": 30,
    "reserved_quantity": 0,
    "status": "scheduled",
    "branch_id": "<uuid|null>",
    "department_id": "<uuid|null>",
    "actor_type": "member"
  }
  ```
- `occurrence.closed` / `occurrence.reopened` / `occurrence.cancelled`:
  ```json
  {
    "occurrence_id": "<uuid>",
    "service_id": "<uuid>",
    "location_id": "<uuid>",
    "previous_status": "scheduled",
    "status": "closed",
    "total_capacity": 25,
    "reserved_quantity": 0,
    "branch_id": "<uuid|null>",
    "department_id": "<uuid|null>",
    "actor_type": "member"
  }
  ```

---

## 3. Entity Updates in `apps/integrations/models.py`

### 3.1 `ApiCredential` (Migration `apps/integrations/migrations/0014_capacity_credential_scopes.py`)

Because existing scopes occupy 14 bits (`1..8192`, sum `16383`) and PostgreSQL `smallint` caps at `32767`, widen `ApiCredential.scope_mask` from `PositiveSmallIntegerField()` to `PositiveIntegerField()` (31-bit non-negative integer, future-proofing P8–P13) and update `api_cred_valid_scopes`:

```python
scope_mask = models.PositiveIntegerField()
```
```python
models.CheckConstraint(
    condition=models.Q(scope_mask__gte=1, scope_mask__lte=65535),
    name="api_cred_valid_scopes",
)
```

New scope bits in `apps/integrations/domain/credentials.py`:
- `CAPACITY_READ = "capacity:read"`: `16384` (`1 << 14`)
- `CAPACITY_WRITE = "capacity:write"`: `32768` (`1 << 15`)
- New maximum mask: `16383 + 16384 + 32768 = 65535`.

---

## 4. State Machine & Domain Invariants

### 4.1 `Occurrence` Lifecycle

```mermaid
stateDiagram-v2
    [*] --> scheduled : POST /v1/occurrences (reserved_quantity = 0)
    scheduled --> closed : POST /v1/occurrences/{id}/close
    closed --> scheduled : POST /v1/occurrences/{id}/reopen (requires active service, location, provider?, org scope)
    scheduled --> cancelled : POST /v1/occurrences/{id}/cancel (requires reserved_quantity == 0)
    closed --> cancelled : POST /v1/occurrences/{id}/cancel (requires reserved_quantity == 0)
    cancelled --> [*]
```

| Current Status | `PATCH` | `close` | `reopen` | `cancel` |
| --- | --- | --- | --- | --- |
| `scheduled` | Allowed (rejects `total_capacity < reserved_quantity` -> `409 conflict`) | `scheduled -> closed` | `409 invalid_state_transition` | `scheduled -> cancelled` (if `reserved_quantity == 0`; else `409 invalid_state_transition`) |
| `closed` | Allowed (rejects `total_capacity < reserved_quantity` -> `409 conflict`) | `409 invalid_state_transition` | `closed -> scheduled` (if service, location, provider?, and org scope active; else `409 invalid_state_transition`) | `closed -> cancelled` (if `reserved_quantity == 0`; else `409 invalid_state_transition`) |
| `cancelled` | `409 invalid_state_transition` | `409 invalid_state_transition` | `409 invalid_state_transition` | `409 invalid_state_transition` |

### 4.2 Location & Organizational Scope Coherence Matrix

Identical coherence rules to P7.01 `BookableResource`:

| Location Scope `(loc_branch, loc_dept)` | Default when omitted on Create (or on Location move with omitted scope) | Allowed Explicit `(occ_branch, occ_dept)` |
| --- | --- | --- |
| `(None, None)` | `(None, None)` | `(None, None)`, `(B, None)`, or `(B, D)` for active `B` / active `D in B` in workspace |
| `(B1, None)` | `(B1, None)` | `(B1, None)` or `(B1, D)` for active `D in B1`. `(None, None)` or `(B2, *)` rejected (`400 validation_error`). |
| `(B1, D1)` | `(B1, D1)` | ONLY `(B1, D1)`. Any other value rejected (`400 validation_error`). |

**`PATCH` resolution rule**:
- **Same location**: `next_branch = explicit_branch_id if "branch_id" in patch else current.branch_id`, `next_dept = explicit_department_id if "department_id" in patch else current.department_id`.
- **Location moved**: if neither `"branch_id"` nor `"department_id"` is present in the patch, inherit the new location's `(loc_branch, loc_dept)`. If only `"department_id"` is present and `loc_branch is not None`, default `next_branch = loc_branch`. If only `"branch_id"` is present, default `next_dept = None`. Validate hierarchy, `validate_active_org_scope`, and coherence with the target location.

### 4.3 `ActorScope` Visibility Matrix (P6.02 Reuse)

Evaluated via `apps/workspaces/application/permissions.py`: `resolve_membership_scope`, `scope_location_filter(scope)` (matching `branch_id` and `department_id` directly on `Occurrence`), and `scope_allows_target(scope, branch_id=occ.branch_id, department_id=occ.department_id)`:

| Actor | `GET /v1/occurrences` | `GET /v1/occurrences/{id}` | Writes (`POST`/`PATCH`/transitions) |
| --- | --- | --- | --- |
| `owner` (active) | All workspace occurrences | Any workspace occurrence | Allowed (`occurrences:write`) |
| Unscoped `receptionist` / `provider` (`None, None`) | All workspace occurrences | Any workspace occurrence | Denied (`404 not_found`) |
| Branch-scoped staff (`B1, None`) | Occurrences with `branch_id == B1` | `branch_id == B1` -> `200`; else `404` | Denied (`404 not_found`) |
| Dept-scoped staff (`B1, D1`) | Occurrences with `branch_id == B1, department_id == D1` | Exact match -> `200`; else `404` | Denied (`404 not_found`) |
| Staff whose branch/dept is `archived` | Fail-closed `404 not_found` | Fail-closed `404 not_found` | Denied (`404 not_found`) |
| Bearer (`capacity:read`) | All workspace occurrences | Any workspace occurrence | `403 permission_denied` |
| Bearer (`capacity:write`) | `403 permission_denied` (needs `capacity:read`) | `403 permission_denied` | Allowed |
| Bearer (other scopes e.g. `appointments:write`) | `403 permission_denied` | `403 permission_denied` | `403 permission_denied` |

---

## 5. Deterministic Locking & Authority Ordering

1. **Authority before entitlement**: Authenticate session or Bearer token -> check workspace membership/RBAC (`occurrences:read`/`write`) or Bearer scope (`capacity:read`/`write`) -> admit rate limit (session) -> check `require_module_access(workspace_id, CAPACITY_BOOKING)`. Foreign or unauthenticated callers never observe `403 entitlement_required`.
2. **Write transaction lock order** (deadlock-free and revocation-safe):
   1. `with transaction.atomic():`
   2. `self.locks.set_timeout()` (`SET LOCAL lock_timeout`)
   3. `self.authority.authorize_scoped(actor, workspace_id, WRITE_OCCURRENCES, write=True, lock=True, credential_scope=CAPACITY_WRITE)` — locks `Workspace`, then `Membership` (session) or `ApiCredential` (Bearer)
   4. `require_module_access(workspace_id, CAPACITY_BOOKING)`
   5. If `idempotency_key is not None`: run mutation inside `self.idempotency.run_atomic(...)` (because step 3 already locked and verified active authority, a revoked caller can never replay a cached response!)
   6. Validate catalog references (`get_active_capacity_service`, `get_active_capacity_location`, optional `get_active_capacity_provider`) and `validate_active_org_scope`
   7. For `update` / `transition`: `Occurrence.objects.select_for_update().filter(pk=occurrence_id, workspace_id=workspace_id).first()`
   8. Persist `Occurrence` inside an inner `with transaction.atomic():` savepoint catching `IntegrityError` on `booking_occ_unique_ws_code` -> `OccurrenceConflict` (`409 conflict`)
   9. Record `record_occurrence_event(...)` + `record_occurrence_audit(...)` inside the same outer transaction.

---

## 6. Cross-Module Read Interfaces (Strict DDD)

### 6.1 Catalog -> Booking Selectors (`apps/catalog/application/capacity_offerings.py`)

```python
@dataclass(frozen=True)
class CapacityServiceInfo:
    id: UUID
    workspace_id: UUID
    name: dict[str, str]
    booking_model: str
    duration_minutes: int
    is_active: bool
    is_public: bool


@dataclass(frozen=True)
class CapacityLocationInfo:
    id: UUID
    workspace_id: UUID
    name: dict[str, str]
    time_zone: str
    is_active: bool
    is_public: bool
    branch_id: UUID | None
    department_id: UUID | None


@dataclass(frozen=True)
class CapacityProviderInfo:
    id: UUID
    workspace_id: UUID
    display_name: dict[str, str]
    is_active: bool


def get_active_capacity_service(
    workspace_id: UUID, service_id: UUID
) -> CapacityServiceInfo | None: ...
def get_active_capacity_location(
    workspace_id: UUID, location_id: UUID
) -> CapacityLocationInfo | None: ...
def get_active_capacity_provider(
    workspace_id: UUID, provider_id: UUID
) -> CapacityProviderInfo | None: ...
def get_capacity_display_maps(
    workspace_id: UUID,
    *,
    service_ids: Sequence[UUID],
    location_ids: Sequence[UUID],
    provider_ids: Sequence[UUID],
) -> tuple[
    dict[UUID, CapacityServiceInfo],
    dict[UUID, CapacityLocationInfo],
    dict[UUID, CapacityProviderInfo],
]:
    """O(1) batched lookup (at most 3 queries) for display names across a page of occurrences."""
```

### 6.2 Booking Internal Primitives for P8.02 & P8.03 (`apps/booking/application/occurrences.py`)

```python
@dataclass(frozen=True)
class OccurrenceCapacityInfo:
    id: UUID
    workspace_id: UUID
    service_id: UUID
    location_id: UUID
    provider_id: UUID | None
    branch_id: UUID | None
    department_id: UUID | None
    time_zone: str
    starts_at: datetime
    ends_at: datetime
    total_capacity: int
    reserved_quantity: int
    remaining_capacity: int
    status: str
    is_public: bool
    version: int


def lock_occurrence_for_capacity(workspace_id: UUID, occurrence_id: UUID) -> Occurrence | None:
    """Lock and return an Occurrence row inside an active transaction for P8.02/P8.03 atomic capacity updates."""
```
