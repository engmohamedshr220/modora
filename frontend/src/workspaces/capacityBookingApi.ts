import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const CAPACITY_BOOKING_STATUSES = [
  "held",
  "confirmed",
  "expired",
  "cancelled",
] as const;

export type CapacityBookingStatus = (typeof CAPACITY_BOOKING_STATUSES)[number];

export type CapacityBookingSource = "dashboard" | "api" | "public";

export type CapacityBookingLocalizedText = {
  en?: string;
  ar?: string;
};

export type CapacityBookingRecord = {
  id: string;
  workspace_id: string;
  occurrence_id: string;
  service_id: string;
  service_name: CapacityBookingLocalizedText;
  location_id: string;
  location_name: CapacityBookingLocalizedText;
  customer_id: string;
  customer_name: string;
  quantity: number;
  status: CapacityBookingStatus;
  source: CapacityBookingSource;
  hold_expires_at: string;
  confirmed_at: string | null;
  cancelled_at: string | null;
  expired_at: string | null;
  occurrence_starts_at: string;
  occurrence_ends_at: string;
  occurrence_local_starts_at: string;
  occurrence_local_ends_at: string;
  occurrence_time_zone: string;
  occurrence_status: string;
  occurrence_total_capacity: number;
  occurrence_reserved_quantity: number;
  occurrence_remaining_capacity: number;
  branch_id: string | null;
  department_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type CapacityBookingPage = {
  next: string | null;
  previous: string | null;
  results: CapacityBookingRecord[];
};

export type CapacityBookingCreatePayload = {
  occurrence_id: string;
  customer_id: string;
  quantity: number;
  hold_ttl_minutes?: number;
};

const capacityBookingErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "capacity_exhausted",
  "invalid_state_transition",
  "precondition_failed",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type CapacityBookingErrorCode =
  (typeof capacityBookingErrorCodes)[number] | "transport_error";

export type CapacityBookingFieldError = {
  field?: string;
  message?: string;
};

export class CapacityBookingApiError extends Error {
  constructor(
    public code: CapacityBookingErrorCode,
    public status = 0,
    public retryAfter = 0,
    public errors: CapacityBookingFieldError[] = [],
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): CapacityBookingErrorCode {
  return (
    capacityBookingErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

export function capacityBookingLocalizedLabel(
  value: CapacityBookingLocalizedText | null | undefined,
  locale: Locale,
): string {
  if (!value) return "";
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

async function capacityBookingRequest<T>(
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
      const problem = (data ?? {}) as {
        code?: unknown;
        errors?: CapacityBookingFieldError[];
      };
      throw new CapacityBookingApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        Array.isArray(problem.errors) ? problem.errors : [],
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (
      error instanceof CapacityBookingApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new CapacityBookingApiError("transport_error");
  }
}

function normalizePage(
  data: Partial<CapacityBookingPage> | null,
): CapacityBookingPage {
  return {
    next: typeof data?.next === "string" ? data.next : null,
    previous: typeof data?.previous === "string" ? data.previous : null,
    results: Array.isArray(data?.results) ? data.results : [],
  };
}

export async function listCapacityBookings(
  locale: Locale,
  workspaceId: string,
  options: {
    occurrenceId?: string;
    customerId?: string;
    status?: CapacityBookingStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<CapacityBookingPage> {
  const params = new URLSearchParams();
  if (options.occurrenceId) params.set("occurrence_id", options.occurrenceId);
  if (options.customerId) params.set("customer_id", options.customerId);
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } =
    await capacityBookingRequest<Partial<CapacityBookingPage> | null>(
      `/v1/capacity_bookings${query ? `?${query}` : ""}`,
      locale,
      workspaceId,
      { signal: options.signal },
    );
  return normalizePage(data);
}

export async function getCapacityBooking(
  locale: Locale,
  workspaceId: string,
  bookingId: string,
  signal?: AbortSignal,
): Promise<{ booking: CapacityBookingRecord; etag: string }> {
  const { data, etag } = await capacityBookingRequest<CapacityBookingRecord>(
    `/v1/capacity_bookings/${encodeURIComponent(bookingId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    booking: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createCapacityHold(
  locale: Locale,
  workspaceId: string,
  payload: CapacityBookingCreatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{
  booking: CapacityBookingRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } =
    await capacityBookingRequest<CapacityBookingRecord>(
      "/v1/capacity_bookings",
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
    booking: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

async function transitionCapacityBooking(
  locale: Locale,
  workspaceId: string,
  bookingId: string,
  action: "confirm" | "cancel",
  options: {
    etag?: string | null;
    idempotencyKey?: string;
    signal?: AbortSignal;
  } = {},
): Promise<{
  booking: CapacityBookingRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
  };
  if (options.etag) headers["If-Match"] = options.etag;
  if (options.idempotencyKey) {
    headers["Idempotency-Key"] = options.idempotencyKey;
  }
  const { data, etag, replayed } =
    await capacityBookingRequest<CapacityBookingRecord>(
      `/v1/capacity_bookings/${encodeURIComponent(bookingId)}/${action}`,
      locale,
      workspaceId,
      {
        method: "POST",
        headers,
        body: JSON.stringify({}),
        signal: options.signal,
      },
    );
  return {
    booking: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export function confirmCapacityBooking(
  locale: Locale,
  workspaceId: string,
  bookingId: string,
  options?: {
    etag?: string | null;
    idempotencyKey?: string;
    signal?: AbortSignal;
  },
) {
  return transitionCapacityBooking(
    locale,
    workspaceId,
    bookingId,
    "confirm",
    options,
  );
}

export function cancelCapacityBooking(
  locale: Locale,
  workspaceId: string,
  bookingId: string,
  options?: {
    etag?: string | null;
    idempotencyKey?: string;
    signal?: AbortSignal;
  },
) {
  return transitionCapacityBooking(
    locale,
    workspaceId,
    bookingId,
    "cancel",
    options,
  );
}
