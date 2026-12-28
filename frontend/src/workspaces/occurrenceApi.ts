import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const OCCURRENCE_STATUSES = [
  "scheduled",
  "closed",
  "cancelled",
] as const;

export type OccurrenceStatus = (typeof OCCURRENCE_STATUSES)[number];

export type OccurrenceLocalizedText = {
  en?: string;
  ar?: string;
};

export type OccurrenceRecord = {
  id: string;
  workspace_id: string;
  service_id: string;
  service_name: OccurrenceLocalizedText;
  location_id: string;
  location_name: OccurrenceLocalizedText;
  provider_id: string | null;
  provider_name: OccurrenceLocalizedText | null;
  title: OccurrenceLocalizedText;
  code: string | null;
  time_zone: string;
  starts_at: string;
  ends_at: string;
  local_starts_at: string;
  local_ends_at: string;
  total_capacity: number;
  reserved_quantity: number;
  remaining_capacity: number;
  status: OccurrenceStatus;
  is_public: boolean;
  branch_id: string | null;
  department_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type OccurrencePage = {
  next: string | null;
  previous: string | null;
  results: OccurrenceRecord[];
};

export type OccurrenceCreatePayload = {
  service_id: string;
  location_id: string;
  provider_id?: string | null;
  title?: OccurrenceLocalizedText;
  code?: string | null;
  starts_at: string;
  ends_at?: string | null;
  total_capacity: number;
  is_public?: boolean;
  branch_id?: string | null;
  department_id?: string | null;
};

export type OccurrencePatchPayload = {
  location_id?: string;
  provider_id?: string | null;
  title?: OccurrenceLocalizedText;
  code?: string | null;
  starts_at?: string;
  ends_at?: string;
  total_capacity?: number;
  is_public?: boolean;
  branch_id?: string | null;
  department_id?: string | null;
};

const occurrenceErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "conflict",
  "invalid_state_transition",
  "precondition_required",
  "precondition_failed",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type OccurrenceErrorCode =
  (typeof occurrenceErrorCodes)[number] | "transport_error";

export type OccurrenceFieldError = {
  field?: string;
  message?: string;
};

export class OccurrenceApiError extends Error {
  constructor(
    public code: OccurrenceErrorCode,
    public status = 0,
    public retryAfter = 0,
    public errors: OccurrenceFieldError[] = [],
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): OccurrenceErrorCode {
  return (
    occurrenceErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

export function occurrenceLocalizedLabel(
  value: OccurrenceLocalizedText | null | undefined,
  locale: Locale,
): string {
  if (!value) return "";
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

async function occurrenceRequest<T>(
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
        errors?: OccurrenceFieldError[];
      };
      throw new OccurrenceApiError(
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
      error instanceof OccurrenceApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new OccurrenceApiError("transport_error");
  }
}

function normalizePage(data: Partial<OccurrencePage> | null): OccurrencePage {
  return {
    next: typeof data?.next === "string" ? data.next : null,
    previous: typeof data?.previous === "string" ? data.previous : null,
    results: Array.isArray(data?.results) ? data.results : [],
  };
}

export async function listOccurrences(
  locale: Locale,
  workspaceId: string,
  options: {
    serviceId?: string;
    locationId?: string;
    providerId?: string;
    status?: OccurrenceStatus;
    branchId?: string;
    departmentId?: string;
    startsFrom?: string;
    startsTo?: string;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<OccurrencePage> {
  const params = new URLSearchParams();
  if (options.serviceId) params.set("service_id", options.serviceId);
  if (options.locationId) params.set("location_id", options.locationId);
  if (options.providerId) params.set("provider_id", options.providerId);
  if (options.status) params.set("status", options.status);
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.departmentId) params.set("department_id", options.departmentId);
  if (options.startsFrom) params.set("starts_from", options.startsFrom);
  if (options.startsTo) params.set("starts_to", options.startsTo);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await occurrenceRequest<Partial<OccurrencePage> | null>(
    `/v1/occurrences${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function getOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  signal?: AbortSignal,
): Promise<{ occurrence: OccurrenceRecord; etag: string }> {
  const { data, etag } = await occurrenceRequest<OccurrenceRecord>(
    `/v1/occurrences/${encodeURIComponent(occurrenceId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    occurrence: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createOccurrence(
  locale: Locale,
  workspaceId: string,
  payload: OccurrenceCreatePayload,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<{
  occurrence: OccurrenceRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const { data, etag, replayed } = await occurrenceRequest<OccurrenceRecord>(
    "/v1/occurrences",
    locale,
    workspaceId,
    {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    occurrence: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function updateOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  patch: OccurrencePatchPayload,
  etag: string,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<{
  occurrence: OccurrenceRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
    "If-Match": etag,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await occurrenceRequest<OccurrenceRecord>(
    `/v1/occurrences/${encodeURIComponent(occurrenceId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers,
      body: JSON.stringify(patch),
      signal,
    },
  );
  return {
    occurrence: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}

async function transitionOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  action: "close" | "reopen" | "cancel",
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
): Promise<{
  occurrence: OccurrenceRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  if (expectedEtag) headers["If-Match"] = expectedEtag;
  const { data, etag, replayed } = await occurrenceRequest<OccurrenceRecord>(
    `/v1/occurrences/${encodeURIComponent(occurrenceId)}/${action}`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers,
      body: JSON.stringify({}),
      signal,
    },
  );
  return {
    occurrence: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export function closeOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionOccurrence(
    locale,
    workspaceId,
    occurrenceId,
    "close",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}

export function reopenOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionOccurrence(
    locale,
    workspaceId,
    occurrenceId,
    "reopen",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}

export function cancelOccurrence(
  locale: Locale,
  workspaceId: string,
  occurrenceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionOccurrence(
    locale,
    workspaceId,
    occurrenceId,
    "cancel",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}
