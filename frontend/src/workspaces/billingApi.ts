import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const BILLING_RECORD_TYPES = [
  "invoice",
  "receipt",
  "due",
  "credit_note",
] as const;

export type BillingRecordType = (typeof BILLING_RECORD_TYPES)[number];

export const BILLING_RECORD_STATUSES = [
  "draft",
  "issued",
  "partially_paid",
  "paid",
  "void",
] as const;

export type BillingRecordStatus = (typeof BILLING_RECORD_STATUSES)[number];

export type BillingLineItemInput = {
  description: string;
  quantity: number;
  unit_amount_minor: number;
};

export type BillingLineItem = BillingLineItemInput & {
  id: string;
  line_total_minor: number;
  sort_order: number;
};

export type BillingRecord = {
  id: string;
  record_type: BillingRecordType;
  invoice_number: string | null;
  status: BillingRecordStatus;
  currency: string;
  subtotal_minor: number;
  tax_minor: number;
  discount_minor: number;
  total_minor: number;
  paid_minor: number;
  refunded_minor: number;
  balance_due_minor: number;
  customer_id: string | null;
  branch_id: string | null;
  department_id: string | null;
  payable_ref_type: string | null;
  payable_ref_id: string | null;
  reference_record_id?: string | null;
  due_at: string | null;
  issued_at: string | null;
  voided_at: string | null;
  version: number;
  line_items: BillingLineItem[];
  created_at: string;
  updated_at: string;
};

export type BillingRecordPage = {
  results: BillingRecord[];
  next: string | null;
  previous: string | null;
};

export type BillingRecordCreatePayload = {
  record_type: BillingRecordType;
  currency: string;
  tax_minor: number;
  discount_minor: number;
  customer_id?: string | null;
  branch_id?: string | null;
  department_id?: string | null;
  payable_ref_type?: string | null;
  payable_ref_id?: string | null;
  reference_record_id?: string | null;
  due_at?: string | null;
  line_items: BillingLineItemInput[];
};

export type BillingRecordUpdatePayload = {
  currency?: string;
  tax_minor?: number;
  discount_minor?: number;
  due_at?: string | null;
  line_items?: BillingLineItemInput[];
};

const billingErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "stale_version",
  "precondition_required",
  "precondition_failed",
  "invalid_state_transition",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type BillingErrorCode =
  (typeof billingErrorCodes)[number] | "transport_error";

export class BillingApiError extends Error {
  constructor(
    public code: BillingErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): BillingErrorCode {
  return (
    billingErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

const THREE_DECIMAL_CURRENCIES = new Set([
  "BHD",
  "IQD",
  "JOD",
  "KWD",
  "OMR",
  "TND",
]);
const ZERO_DECIMAL_CURRENCIES = new Set([
  "BIF",
  "CLP",
  "DJF",
  "GNF",
  "JPY",
  "KMF",
  "KRW",
  "PYG",
  "RWF",
  "UGX",
  "VND",
  "VUV",
  "XAF",
  "XOF",
  "XPF",
]);

export function currencyMinorScale(currency: string): number {
  const code = currency.trim().toUpperCase();
  if (THREE_DECIMAL_CURRENCIES.has(code)) return 3;
  if (ZERO_DECIMAL_CURRENCIES.has(code)) return 0;
  return 2;
}

/**
 * Formats an integer minor-unit amount (e.g., 27500 EGP -> "275.00 EGP")
 * strictly using integer/BigInt math to avoid floating-point rounding bugs.
 */
export function formatMinorAmount(
  amountMinor: number,
  currency: string,
  locale: Locale,
): string {
  const code = (currency || "EGP").trim().toUpperCase();
  const scale = currencyMinorScale(code);
  const safe = Number.isFinite(amountMinor) ? Math.trunc(amountMinor) : 0;
  const negative = safe < 0;
  const abs = BigInt(negative ? -safe : safe);
  const divisor = 10n ** BigInt(scale);
  const whole = abs / divisor;
  const frac = abs % divisor;
  const numberLocale = locale === "ar" ? "ar-EG-u-nu-latn" : "en-US";
  const wholeFormatted = new Intl.NumberFormat(numberLocale, {
    useGrouping: true,
  }).format(whole);
  const decimal = scale > 0 ? `.${frac.toString().padStart(scale, "0")}` : "";
  const sign = negative ? "−" : "";
  return `${sign}${wholeFormatted}${decimal} ${code}`;
}

/**
 * Parses a decimal string (e.g. "125.50") into integer minor units using pure
 * string manipulation (never floats). Returns null if invalid or negative.
 */
export function parseMajorToMinor(
  raw: string,
  currency: string,
): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const match = /^(\d+)(?:\.(\d+))?$/.exec(trimmed);
  if (!match) return null;
  const scale = currencyMinorScale(currency);
  const wholePart = match[1];
  const fracPart = match[2] ?? "";
  if (fracPart.length > scale) return null;
  const paddedFrac = fracPart.padEnd(scale, "0");
  const combined = BigInt(wholePart + paddedFrac);
  if (combined > BigInt(Number.MAX_SAFE_INTEGER)) return null;
  return Number(combined);
}

/**
 * Converts integer minor units into an editable plain decimal string without
 * grouping separators (e.g., 27500 EGP -> "275.00").
 */
export function minorToPlainMajor(
  amountMinor: number,
  currency: string,
): string {
  const scale = currencyMinorScale(currency);
  const safe = Number.isFinite(amountMinor) ? Math.trunc(amountMinor) : 0;
  const negative = safe < 0;
  const abs = BigInt(negative ? -safe : safe);
  const divisor = 10n ** BigInt(scale);
  const whole = abs / divisor;
  const frac = abs % divisor;
  const decimal = scale > 0 ? `.${frac.toString().padStart(scale, "0")}` : "";
  return `${negative ? "-" : ""}${whole.toString()}${decimal}`;
}

export function extractBillingCursor(link: string | null): string | null {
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

async function billingRequest<T>(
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
      throw new BillingApiError(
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
      error instanceof BillingApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new BillingApiError("transport_error");
  }
}

function normalizePage(data: unknown): BillingRecordPage {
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
    results: rows as BillingRecord[],
    next: typeof payload.next === "string" ? payload.next : null,
    previous: typeof payload.previous === "string" ? payload.previous : null,
  };
}

export async function listBillingRecords(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: BillingRecordStatus;
    recordType?: BillingRecordType;
    customerId?: string;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<BillingRecordPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.recordType) params.set("record_type", options.recordType);
  if (options.customerId) params.set("customer_id", options.customerId);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await billingRequest<unknown>(
    `/v1/billing_records${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function getBillingRecord(
  locale: Locale,
  workspaceId: string,
  recordId: string,
  signal?: AbortSignal,
): Promise<{ record: BillingRecord; etag: string }> {
  const { data, etag } = await billingRequest<BillingRecord>(
    `/v1/billing_records/${encodeURIComponent(recordId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    record: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function createBillingRecord(
  locale: Locale,
  workspaceId: string,
  payload: BillingRecordCreatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ record: BillingRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await billingRequest<BillingRecord>(
    "/v1/billing_records",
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
    record: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function updateBillingRecord(
  locale: Locale,
  workspaceId: string,
  recordId: string,
  payload: BillingRecordUpdatePayload,
  etag: string,
  signal?: AbortSignal,
): Promise<{ record: BillingRecord; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await billingRequest<BillingRecord>(
    `/v1/billing_records/${encodeURIComponent(recordId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    record: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}

export async function issueBillingRecord(
  locale: Locale,
  workspaceId: string,
  recordId: string,
  etag: string,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ record: BillingRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await billingRequest<BillingRecord>(
    `/v1/billing_records/${encodeURIComponent(recordId)}/issue`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        "If-Match": etag,
        "Idempotency-Key": idempotencyKey,
      },
      signal,
    },
  );
  return {
    record: data,
    etag: nextEtag ?? `"${data.version}"`,
    replayed,
  };
}

export async function voidBillingRecord(
  locale: Locale,
  workspaceId: string,
  recordId: string,
  etag: string,
  signal?: AbortSignal,
): Promise<{ record: BillingRecord; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await billingRequest<BillingRecord>(
    `/v1/billing_records/${encodeURIComponent(recordId)}/void`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        "If-Match": etag,
      },
      signal,
    },
  );
  return {
    record: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}
