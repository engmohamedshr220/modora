# Feature Specification — Provider-Neutral Payment Initiation & Gateway Abstraction (P10.01)

**Feature ID** `060-provider-neutral-checkout`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P10.01 “Provider-neutral checkout initiation” and Section 7 of `MODORA_CODING_RESTRICTIONS.md`.

## Clarifications

No material product ambiguity blocks implementation. Modora separates billing (`apps/billing`) from payment execution (`apps/payments`). Official API documentation for **XCash** and **Easy Cash** has not been supplied in this repository; per the mandatory provider-documentation honesty rule, `XCashAdapter` and `EasyCashAdapter` MUST be implemented as clean `PaymentGateway` adapters that explicitly declare `supported_capabilities = frozenset()` and `verification_status = "unverified_pending_official_docs"`, failing closed with `gateway_contract_unverified` rather than inventing endpoints or faking success. A fully functional `SandboxGatewayAdapter` (`provider="sandbox"`) provides HMAC-SHA256-verified local/test/staging checkout, reconciliation, and refund flows, strictly gated by `PAYMENTS_SANDBOX_ENABLED` (or explicit test settings).

## User Scenarios & Testing

### User Story 1 — Configure a workspace payment gateway safely (Priority P1)

A workspace owner configures a merchant gateway adapter (such as `sandbox`, `xcash`, or `easy_cash`) for their workspace with merchant identifier and credentials, without ever exposing stored secrets back to browsers or logs.

**Why this priority** Payment initiation requires trusted, workspace-owned merchant configuration with server-side secret encryption.

**Independent test** Configure a `sandbox` merchant gateway as workspace owner, read back the configuration list and detail, verify `has_credentials` and `webhook_secret_prefix` are shown while raw credentials/secrets are absent, and verify a receptionist or provider cannot configure gateways.

1. **Given** an owner in a workspace with the `payments` entitlement, **when** they create or update a `MerchantGatewayConfig` for `sandbox`, **then** credentials and webhook secret are encrypted at rest with Fernet, the config is stored as active, and an audit entry `payment_gateway.configured` is recorded without secrets.
2. **Given** a configured gateway, **when** any authorized user reads gateway configs, **then** plaintext API keys and webhook secrets are never returned.
3. **Given** a non-owner member (receptionist or provider), **when** they attempt to create, update, or deactivate a gateway config, **then** the request is denied with `403 forbidden`.

### User Story 2 — Initiate a provider-neutral checkout for an issued billing record (Priority P1)

An authorized operator (owner, receptionist, or `payments:write` integration) initiates checkout for an issued or partially paid `BillingRecord` using the workspace's configured gateway, receiving a gateway-neutral `PaymentAttempt` with a hosted checkout URL or provider reference.

**Why this priority** Callers initiate payments through one provider-neutral API without knowing provider payload shapes, while keeping payment state strictly separate from booking/order state.

**Independent test** Create and issue a `BillingRecord` for `250.00 EGP` (`25000` minor units), initiate checkout via `POST /v1/payments/checkout` with `Idempotency-Key`, verify `PaymentAttempt` is created in `pending` state with immutable amount/currency/gateway/merchant, and verify retrying the same `Idempotency-Key` returns the exact original response with `Idempotent-Replayed: true`.

1. **Given** an issued `BillingRecord` with remaining balance `> 0` and an active `sandbox` gateway config, **when** an authorized caller initiates checkout with `Idempotency-Key`, **then** `PaymentService` resolves a `PaymentReference`, creates a `pending` `PaymentAttempt` with server-calculated amount and currency, invokes the adapter outside any database transaction, records `payment.initiated`, and returns the checkout payload.
2. **Given** a `BillingRecord` in `draft`, `paid`, or `void` status, **when** checkout is initiated, **then** the system rejects the request with `409 invalid_state_transition` and creates no `PaymentAttempt`.
3. **Given** a workspace configured with `xcash` or `easy_cash` whose official docs are not yet verified, **when** checkout is initiated against that gateway, **then** the adapter fails closed with `501 gateway_contract_unverified` (and marks the attempt `failed` with `failure_code="gateway_contract_unverified"` or rejects before external I/O) without inventing HTTP calls or faking success.
4. **Given** a pending checkout or browser redirect return, **when** inspected, **then** neither the `BillingRecord` nor any linked booking/appointment/capacity booking is confirmed or marked paid.

### User Story 3 — Inspect payment attempts and enforce retry/concurrency safety (Priority P1)

An authorized operator or integration inspects payment attempts for their workspace and retries timed-out initiation requests safely without creating duplicate charges or switching gateways automatically.

**Why this priority** Financial operations must be idempotent, tenant-isolated, and resilient to network retries.

**Independent test** Submit two concurrent checkout requests with the same `Idempotency-Key` and payload; verify exactly one `PaymentAttempt` is created. Submit the same `Idempotency-Key` with a different `billing_record_id`; verify `409 idempotency_key_reused`. Attempt to read a `PaymentAttempt` from another workspace; verify `404 not_found`.

1. **Given** an existing `PaymentAttempt` in `unknown` status for a `BillingRecord`, **when** a caller initiates a new checkout for that same `BillingRecord` without reconciling first, **then** the system rejects with `409 reconciliation_required` to prevent double-charging or silent gateway switching.
2. **Given** a caller in Workspace B, **when** they request a `PaymentAttempt` or `MerchantGatewayConfig` belonging to Workspace A, **then** the API returns `404 not_found`.

### Edge Cases

- `SandboxGatewayAdapter` MUST be rejected with `403 sandbox_gateway_disabled` if `PAYMENTS_SANDBOX_ENABLED` is False.
- External gateway calls MUST never execute inside `transaction.atomic()` or while holding PostgreSQL row locks.
- Amount and currency MUST be derived server-side from the locked `BillingRecord` (never trusted from client request body for full/partial amount above remaining balance; optional `amount_minor` if provided must satisfy `1 <= amount_minor <= balance_due_minor`).
- Raw card numbers, CVV, PAN, API keys, and webhook secrets MUST never be stored in `PaymentAttempt`, `WorkspaceAuditEntry`, `Event`, or logs.
- Switching the workspace's default gateway MUST NOT mutate the `provider` or `merchant_config` binding of any existing `PaymentAttempt`.

## Requirements

### Functional Requirements

- **FR-001** — `apps/payments` MUST implement the `PaymentService -> PaymentReference -> PaymentGateway` Strategy + Adapter abstraction with a registry (`GatewayRegistry`) resolving adapters by trusted workspace `MerchantGatewayConfig`.
- **FR-002** — `PaymentGateway` MUST define minimal protocol methods (`initiate_checkout`, `verify_payment`, `refund_payment`, `verify_webhook`, `capabilities`) and expose `provider_code`, `supported_capabilities`, and `verification_status`.
- **FR-003** — `SandboxGatewayAdapter` (`provider="sandbox"`) MUST support `frozenset({"checkout", "verify", "refund", "webhook"})`, `verification_status="sandbox_verified"`, deterministic hosted checkout URLs, and HMAC-SHA256 webhook verification.
- **FR-004** — `XCashAdapter` (`provider="xcash"`) and `EasyCashAdapter` (`provider="easy_cash"`) MUST declare `supported_capabilities=frozenset()` and `verification_status="unverified_pending_official_docs"` and fail closed with `GatewayContractUnverifiedError` (`gateway_contract_unverified`) on all provider operations.
- **FR-005** — `MerchantGatewayConfig` MUST store workspace-scoped provider configuration with Fernet-encrypted credentials and webhook secret, never returning plaintext secrets in API responses, events, or audit logs. Only workspace owners may create, update, or deactivate gateway configs.
- **FR-006** — `PaymentAttempt` MUST persist immutable `amount_minor` (positive integer), `currency` (3-letter ISO 4217), `provider`, `merchant_config`, unique `internal_reference` (`pay_<uuid_hex>`), nullable `provider_tx_ref` (unique per `(provider, merchant_ref, provider_tx_ref)` when non-null), `status` (`pending | succeeded | failed | unknown`), and `reconciliation_status` (`none | late_payment_review_required | resolved`).
- **FR-007** — Checkout initiation MUST require the `payments` module entitlement, `payments:write` permission/scope, mandatory `Idempotency-Key`, and shared Redis rate limiting (`PAYMENTS_LIMITS["checkout"]`).
- **FR-008** — Checkout initiation MUST block creating a new attempt if an active `unknown` attempt exists for the same `BillingRecord` (`409 reconciliation_required`), preventing accidental double-charge or automatic gateway switching.
- **FR-009** — Pending checkout initiation MUST NOT change `BillingRecord.status` or any booking/order status. Committed initiation records one `payment.initiated` event and one `payment.initiated` audit entry containing only technical IDs, provider code, minor-unit amount, currency, and status.
- **FR-010** — Both session auth (`Modora-Workspace` + CSRF) and Bearer API credentials (`payments:read` / `payments:write`) MUST work on `/v1/payment_gateways` and `/v1/payments/*` with identical authorization and tenant isolation.

### Key Entities

- **MerchantGatewayConfig** — Workspace-scoped configuration for one payment provider (`sandbox`, `xcash`, `easy_cash`), storing `merchant_ref`, `is_active`, `is_default`, `encrypted_credentials`, `encrypted_webhook_secret`, `webhook_secret_prefix`, and `version`.
- **PaymentAttempt** — Immutable monetary interaction with one gateway/merchant to settle one `BillingRecord`, tracking `internal_reference`, `provider_tx_ref`, `status`, `reconciliation_status`, `checkout_url`, and `failure_code`.
- **PaymentReference** — Lightweight application-level handle bound to a `BillingRecord` and `PaymentService`, exposing `.pay(...)` without importing any provider SDK at call sites.

## Success Criteria

- **SC-001** — End-to-end checkout initiation with `SandboxGatewayAdapter` creates a `pending` `PaymentAttempt`, records `payment.initiated` event and audit entry, and leaves `BillingRecord` in `issued` status.
- **SC-002** — Invoking `XCashAdapter` or `EasyCashAdapter` fails closed with `501 gateway_contract_unverified` and zero outbound HTTP requests.
- **SC-003** — Concurrent retries with the same `Idempotency-Key` produce one `PaymentAttempt`; mismatched payload returns `409 idempotency_key_reused`; cross-workspace access returns `404 not_found`.
- **SC-004** — Layer boundary check confirms `apps/payments/domain/` has zero Django/DRF/SDK imports and `apps/payments/api/` has zero `domain`, `models`, or `gateways` imports.
