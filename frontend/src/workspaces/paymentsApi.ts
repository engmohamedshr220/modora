import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const PAYMENT_PROVIDERS = ["sandbox", "xcash", "easy_cash"] as const;
export type PaymentProvider = (typeof PAYMENT_PROVIDERS)[number];

export const PAYMENT_ATTEMPT_STATUSES = [
  "pending",
  "succeeded",
  "failed",
  "unknown",
] as const;
export type PaymentAttemptStatus = (typeof PAYMENT_ATTEMPT_STATUSES)[number];

export const RECONCILIATION_STATUSES = [
  "none",
  "late_payment_review_required",
  "resolved",
] as const;
export type ReconciliationStatus = (typeof RECONCILIATION_STATUSES)[number];

export const RESOLUTION_CODES = ["manual_credit", "refunded", "other"] as const;
export type ResolutionCode = (typeof RESOLUTION_CODES)[number];

export const REFUND_STATUSES = [
  "pending",
  "succeeded",
  "failed",
  "unknown",
] as const;
export type RefundStatus = (typeof REFUND_STATUSES)[number];

export const REFUND_REASON_CODES = [
  "customer_request",
  "duplicate",
  "late_payment",
  "service_cancelled",
  "other",
] as const;
export type RefundReasonCode = (typeof REFUND_REASON_CODES)[number];

export type ProviderVerificationStatus =
  "sandbox_verified" | "unverified_pending_official_docs";

export type PaymentProviderCatalogEntry = {
  provider: PaymentProvider;
  verification_status: ProviderVerificationStatus;
  supported_capabilities: string[];
  enabled: boolean;
};

export type MerchantGatewayConfig = {
  id: string;
  provider: PaymentProvider;
  merchant_ref: string;
  label: string;
  is_active: boolean;
  is_default: boolean;
  has_credentials: boolean;
  webhook_secret_prefix: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type PaymentGatewaysSnapshot = {
  providers: PaymentProviderCatalogEntry[];
  items: MerchantGatewayConfig[];
};

export type GatewayConfigCreatePayload = {
  provider: PaymentProvider;
  merchant_ref: string;
  label: string;
  credentials: Record<string, string>;
  webhook_secret: string;
  is_default?: boolean;
};

export type GatewayConfigUpdatePayload = {
  label?: string;
  is_active?: boolean;
  is_default?: boolean;
  credentials?: Record<string, string>;
  webhook_secret?: string;
};

export type PaymentAttempt = {
  id: string;
  billing_record_id: string;
  gateway_config_id: string;
  provider: PaymentProvider;
  merchant_ref: string;
  internal_reference: string;
  provider_tx_ref: string | null;
  amount_minor: number;
  currency: string;
  status: PaymentAttemptStatus;
  reconciliation_status: ReconciliationStatus;
  checkout_url: string | null;
  failure_code: string | null;
  version: number;
  initiated_at: string;
  settled_at: string | null;
  failed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type PaymentAttemptPage = {
  results: PaymentAttempt[];
  next: string | null;
  previous: string | null;
};

export type CheckoutInitiatePayload = {
  billing_record_id: string;
  gateway_config_id?: string;
  amount_minor?: number;
  return_url?: string;
};

export type RefundRecord = {
  id: string;
  payment_attempt_id: string;
  billing_record_id: string;
  provider: PaymentProvider;
  merchant_ref: string;
  internal_reference: string;
  provider_refund_ref: string | null;
  amount_minor: number;
  currency: string;
  reason_code: RefundReasonCode;
  status: RefundStatus;
  failure_code: string | null;
  created_at: string;
  settled_at: string | null;
  failed_at: string | null;
  updated_at: string;
};

export type RefundPage = {
  results: RefundRecord[];
  next: string | null;
  previous: string | null;
};

export type RefundCreatePayload = {
  amount_minor?: number;
  reason_code: RefundReasonCode;
};

const paymentsErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "forbidden",
  "entitlement_required",
  "sandbox_gateway_disabled",
  "not_found",
  "conflict",
  "stale_version",
  "precondition_failed",
  "invalid_state_transition",
  "reconciliation_required",
  "refund_limit_exceeded",
  "gateway_contract_unverified",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type PaymentsErrorCode =
  (typeof paymentsErrorCodes)[number] | "transport_error";

export class PaymentsApiError extends Error {
  constructor(
    public code: PaymentsErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): PaymentsErrorCode {
  return (
    paymentsErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

export function extractPaymentsCursor(link: string | null): string | null {
  if (!link) return null;
  try {
    const parsed = new URL(link, window.location.origin);
    if (parsed.origin === window.location.origin) {
      return parsed.searchParams.get("cursor");
    }
    return null;
  } catch {
    return null;
  }
}

async function paymentsRequest<T>(
  path: string,
  locale: Locale,
  workspaceId: string,
  options: RequestInit = {},
): Promise<{ data: T; etag: string | null; replayed: boolean }> {
  try {
    const response = await fetch(path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
        "Modora-Workspace": workspaceId,
        ...(options.headers as Record<string, string> | undefined),
      },
    });
    const text = await response.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text) as unknown;
      } catch {
        data = null;
      }
    }
    if (!response.ok) {
      const problem = (data ?? {}) as { code?: unknown };
      throw new PaymentsApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (
      error instanceof PaymentsApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new PaymentsApiError("transport_error");
  }
}

function normalizePage<T>(data: unknown): {
  results: T[];
  next: string | null;
  previous: string | null;
} {
  const payload = (data ?? {}) as {
    results?: unknown;
    items?: unknown;
    next?: unknown;
    previous?: unknown;
  };
  const rows = Array.isArray(payload.results)
    ? payload.results
    : Array.isArray(payload.items)
      ? payload.items
      : [];
  return {
    results: rows as T[],
    next: typeof payload.next === "string" ? payload.next : null,
    previous: typeof payload.previous === "string" ? payload.previous : null,
  };
}

export async function listPaymentGateways(
  locale: Locale,
  workspaceId: string,
  signal?: AbortSignal,
): Promise<PaymentGatewaysSnapshot> {
  const { data } = await paymentsRequest<Partial<PaymentGatewaysSnapshot>>(
    "/v1/payment_gateways",
    locale,
    workspaceId,
    { signal },
  );
  return {
    providers: Array.isArray(data?.providers) ? data.providers : [],
    items: Array.isArray(data?.items) ? data.items : [],
  };
}

export async function createPaymentGateway(
  locale: Locale,
  workspaceId: string,
  payload: GatewayConfigCreatePayload,
  signal?: AbortSignal,
): Promise<MerchantGatewayConfig> {
  const csrf = await csrfToken(locale);
  const { data } = await paymentsRequest<MerchantGatewayConfig>(
    "/v1/payment_gateways",
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return data;
}

export async function updatePaymentGateway(
  locale: Locale,
  workspaceId: string,
  configId: string,
  payload: GatewayConfigUpdatePayload,
  version: number,
  signal?: AbortSignal,
): Promise<MerchantGatewayConfig> {
  const csrf = await csrfToken(locale);
  const { data } = await paymentsRequest<MerchantGatewayConfig>(
    `/v1/payment_gateways/${encodeURIComponent(configId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": `"${version}"`,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return data;
}

export async function initiatePaymentCheckout(
  locale: Locale,
  workspaceId: string,
  payload: CheckoutInitiatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ attempt: PaymentAttempt; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await paymentsRequest<PaymentAttempt>(
    "/v1/payments/checkout",
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    attempt: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function listPaymentAttempts(
  locale: Locale,
  workspaceId: string,
  options: {
    billingRecordId?: string;
    status?: PaymentAttemptStatus;
    reconciliationStatus?: ReconciliationStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<PaymentAttemptPage> {
  const params = new URLSearchParams();
  if (options.billingRecordId)
    params.set("billing_record_id", options.billingRecordId);
  if (options.status) params.set("status", options.status);
  if (options.reconciliationStatus)
    params.set("reconciliation_status", options.reconciliationStatus);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await paymentsRequest<unknown>(
    `/v1/payments/attempts${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage<PaymentAttempt>(data);
}

export async function reconcilePaymentAttempt(
  locale: Locale,
  workspaceId: string,
  attemptId: string,
  signal?: AbortSignal,
): Promise<PaymentAttempt> {
  const csrf = await csrfToken(locale);
  const { data } = await paymentsRequest<PaymentAttempt>(
    `/v1/payments/attempts/${encodeURIComponent(attemptId)}/reconcile`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
      },
      body: JSON.stringify({}),
      signal,
    },
  );
  return data;
}

export async function resolvePaymentReconciliation(
  locale: Locale,
  workspaceId: string,
  attemptId: string,
  version: number,
  resolutionCode: ResolutionCode = "other",
  signal?: AbortSignal,
): Promise<PaymentAttempt> {
  const csrf = await csrfToken(locale);
  const { data } = await paymentsRequest<PaymentAttempt>(
    `/v1/payments/attempts/${encodeURIComponent(attemptId)}/resolve_reconciliation`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": `"${version}"`,
      },
      body: JSON.stringify({ resolution_code: resolutionCode }),
      signal,
    },
  );
  return data;
}

export async function createPaymentRefund(
  locale: Locale,
  workspaceId: string,
  attemptId: string,
  payload: RefundCreatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ refund: RefundRecord; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, replayed } = await paymentsRequest<RefundRecord>(
    `/v1/payments/attempts/${encodeURIComponent(attemptId)}/refunds`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return { refund: data, replayed };
}

export async function reconcilePaymentRefund(
  locale: Locale,
  workspaceId: string,
  refundId: string,
): Promise<RefundRecord> {
  const csrf = await csrfToken(locale);
  const { data } = await paymentsRequest<RefundRecord>(
    `/v1/payments/refunds/${encodeURIComponent(refundId)}/reconcile`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: { "X-CSRFToken": csrf },
    },
  );
  return data;
}

export async function listPaymentRefunds(
  locale: Locale,
  workspaceId: string,
  options: {
    paymentAttemptId?: string;
    billingRecordId?: string;
    status?: RefundStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<RefundPage> {
  const params = new URLSearchParams();
  if (options.paymentAttemptId)
    params.set("payment_attempt_id", options.paymentAttemptId);
  if (options.billingRecordId)
    params.set("billing_record_id", options.billingRecordId);
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await paymentsRequest<unknown>(
    `/v1/payments/refunds${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage<RefundRecord>(data);
}
