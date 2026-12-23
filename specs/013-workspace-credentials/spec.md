# Feature Specification — Workspace API Credentials

**Feature** P2.01 · **Branch** `013-workspace-credentials` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Issue and find a scoped credential (P1)

As a workspace owner, I want to issue a credential with only the permissions my integration needs and see which credentials exist for my workspace.

**Independent test.** In the workspace dashboard, issue a read-scoped credential, copy its secret from the successful result, and reload. The list shows the metadata and the secret is gone.

1. **Given** a signed-in active owner, **when** they submit a label and a supported scope selection, **then** one credential is created in their workspace and they receive its secret once.
2. **Given** an issue request completed but its response was lost, **when** the owner retries the same request, **then** it identifies the existing credential without showing the secret again. The owner can rotate it to obtain a replacement.
3. **Given** missing or unsupported scopes, invalid input, or absent workspace authority, **when** issuance is attempted, **then** no credential or lifecycle record is created.

### User Story 2 — Verify a credential as an integration (P1)

As an external developer, I want to verify that the credential I configured is usable and see the workspace and permissions it represents.

**Independent test.** Present a newly issued credential to the self-inspection operation and verify its workspace, credential ID and scopes. Verify that a workspace override, expired key, revoked key or signed-in dashboard session cannot substitute for a valid credential.

1. **Given** a valid credential, **when** an integration presents it, **then** it can inspect only its own safe metadata.
2. **Given** a read-only credential, **when** a consumer of the credential authorization contract requires write scope, **then** it is denied. Write scope also requires an explicit selection of read scope if the client needs both.
3. **Given** a missing, invalid, expired or revoked credential, **when** a request arrives, **then** it gets the same authentication failure without credential or workspace details.

### User Story 3 — Rotate or revoke a credential (P1)

As a workspace owner, I want to replace an active credential or revoke it so I can retire an old integration or respond to a lost secret.

**Independent test.** Rotate one active credential, verify the old secret fails immediately and the replacement works with the same scopes, then revoke the replacement and verify that it fails too.

1. **Given** an active credential in the owner's workspace, **when** rotation succeeds, **then** the old credential is revoked and exactly one replacement is issued with its label and scopes. Its secret is shown once.
2. **Given** two requests rotating the same active credential, **when** both complete, **then** only one replacement exists. An exact retry returns its safe metadata and a distinct competing request fails.
3. **Given** an active credential, **when** revocation commits, **then** later authentication fails. Repeating revocation leaves the same result and records no new transition.
4. **Given** the mutation or its lifecycle record cannot be saved, **when** the request fails, **then** the prior state remains usable as before and no partial replacement or lifecycle record survives.

### Edge Cases

- At the credential's expiry instant, authentication fails. Rotation applies only to active credentials. An owner can issue a fresh credential after expiry.
- Revoking an already expired or rotated credential is a no-op on that credential. A replacement has its own ID and must be revoked separately.
- A browser session ending removes the user's ability to manage credentials. Workspace credentials remain independently valid until expired, rotated or revoked.
- Cross-workspace and nonexistent credential targets are indistinguishable to an owner. A later loss of management authority prevents using an earlier retry to inspect credential metadata.
- A replay can identify a credential whose status has changed since the original request. It returns the current safe metadata.

## Requirements

- **FR-001** An active owner can list, issue, rotate and revoke credentials only in their authorized workspace. Recheck current authority on every management request. Credentials cannot perform management.
- **FR-002** Each credential has one workspace, a label, a distinct ID, a fixed validity window and one or both of the workspace settings read and write scopes. Scopes are independent, immutable and grant no other operations.
- **FR-003** Generate the secret on the server and disclose it only in the committed first issue or rotation response. Store only a one-way verifier. Keep the secret out of subsequent responses, browser storage, logs, audit records and URLs.
- **FR-004** A valid active credential can inspect its own metadata. Derive workspace and allowed scopes from the verified credential. Reject scope substitution and fail authentication uniformly for invalid or inactive credentials.
- **FR-005** Issue and rotation use durable retries scoped to the workspace, owner account and operation. Exact retries return safe metadata without issuing another credential or redisclosing a secret. A reused retry key with changed inputs fails.
- **FR-006** Rotate atomically with immediate revocation of the old credential, no overlap and the same label and scopes on the successor. Revocation is terminal and safe to repeat. Expiration is enforced even without cleanup.
- **FR-007** Record each committed issue, rotation and explicit revocation in restricted security history with workspace, actor, target or replacement and timestamp. Roll back the history and credential changes together. The history is excluded from webhook delivery.
- **FR-008** Provide English and Arabic workspace management with pagination, state feedback, a one-time secret display and clear recovery after a lost response. Apply shared server-side admission controls and bounded requests.

## Key Entities

- **Workspace API credential** — Independent identity for a server-side integration, bound to one workspace and its selected scopes.
- **Credential lifecycle entry** — Private record of who issued, rotated or revoked a credential. The issue and rotation entries support safe retries without retaining secrets.

## Success Criteria

- **SC-001** In both languages an authorized owner can issue, list, rotate and revoke credentials. A successful issue or rotation displays the secret once. Reload, retry, account change and returning from a previously hidden page show no previously revealed secret.
- **SC-002** Test two workspaces, an unauthorized user and all allowed scope selections. All cross-workspace actions and unauthorized scopes fail. Self-inspection returns only the authenticated credential's identity and scopes.
- **SC-003** Exact retries append one credential and one lifecycle entry per issue or rotation. Concurrent rotations yield one successor. A failed transaction preserves prior state, and expired, rotated or revoked keys fail subsequent authentication.
- **SC-004** Synthetic secrets appear only in first successful issuance or rotation responses and in the caller's authorization input. Report no leaks in persisted application records, release logs, error responses or browser storage. Shared limits work across instances and Redis failure rejects protected operations without partial writes.
- **SC-005** Additive rollout creates no default credentials and preserves existing workspace and integration event behavior.

## Dependencies and Assumptions

- P1.02 sessions and P1.06 membership permissions supply dashboard authority. Credential lifecycle is core workspace administration and requires no optional module grant.
- Credentials are workspace-wide, valid for 90 days after issue or rotation, and have no overlap during rotation. P2.01 uses owner-only management. Broader roles, branch restrictions and permanent credentials are outside this feature.
- P2.02 publishes the OpenAPI contracts, P2.03 standardizes shared limits and retry conventions, and P2.08 connects credentials to external workspace settings. P2.01 exposes credential self-inspection and a reusable scope check.
