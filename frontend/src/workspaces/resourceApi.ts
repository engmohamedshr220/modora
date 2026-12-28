import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const RESOURCE_TYPES = [
  "room",
  "court",
  "equipment",
  "chair",
  "bay",
  "table",
  "other",
] as const;

export type ResourceType = (typeof RESOURCE_TYPES)[number];

export const RESOURCE_STATUSES = ["active", "inactive", "archived"] as const;

export type ResourceStatus = (typeof RESOURCE_STATUSES)[number];

export type ResourceLocalizedText = {
  en?: string;
  ar?: string;
};

export type BookableResourceRecord = {
  id: string;
  workspace_id: string;
  location_id: string;
  name: ResourceLocalizedText;
  code: string;
  resource_type: ResourceType;
  description: ResourceLocalizedText;
  status: ResourceStatus;
  branch_id: string | null;
  department_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type BookableResourcePage = {
  next: string | null;
  previous: string | null;
  results: BookableResourceRecord[];
};

export type BookableResourceCreatePayload = {
  location_id: string;
  name: ResourceLocalizedText;
  code: string;
  resource_type: ResourceType;
  description?: ResourceLocalizedText;
  branch_id?: string | null;
  department_id?: string | null;
};

export type BookableResourcePatchPayload = {
  location_id?: string;
  name?: ResourceLocalizedText;
  code?: string;
  resource_type?: ResourceType;
  description?: ResourceLocalizedText;
  branch_id?: string | null;
  department_id?: string | null;
};

const resourceErrorCodes = [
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

export type ResourceErrorCode =
  (typeof resourceErrorCodes)[number] | "transport_error";

export type ResourceFieldError = {
  field?: string;
  message?: string;
};

export class ResourceApiError extends Error {
  constructor(
    public code: ResourceErrorCode,
    public status = 0,
    public retryAfter = 0,
    public errors: ResourceFieldError[] = [],
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): ResourceErrorCode {
  return (
    resourceErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

export function resourceLocalizedLabel(
  value: ResourceLocalizedText | null | undefined,
  locale: Locale,
): string {
  if (!value) return "";
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

async function resourceRequest<T>(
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
        errors?: ResourceFieldError[];
      };
      throw new ResourceApiError(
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
      error instanceof ResourceApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new ResourceApiError("transport_error");
  }
}

function normalizePage(
  data: Partial<BookableResourcePage> | null,
): BookableResourcePage {
  return {
    next: typeof data?.next === "string" ? data.next : null,
    previous: typeof data?.previous === "string" ? data.previous : null,
    results: Array.isArray(data?.results) ? data.results : [],
  };
}

export async function listResources(
  locale: Locale,
  workspaceId: string,
  options: {
    locationId?: string;
    resourceType?: ResourceType;
    status?: ResourceStatus;
    branchId?: string;
    departmentId?: string;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<BookableResourcePage> {
  const params = new URLSearchParams();
  if (options.locationId) params.set("location_id", options.locationId);
  if (options.resourceType) params.set("resource_type", options.resourceType);
  if (options.status) params.set("status", options.status);
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.departmentId) params.set("department_id", options.departmentId);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await resourceRequest<Partial<BookableResourcePage> | null>(
    `/v1/resources${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function getResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  signal?: AbortSignal,
): Promise<{ resource: BookableResourceRecord; etag: string }> {
  const { data, etag } = await resourceRequest<BookableResourceRecord>(
    `/v1/resources/${encodeURIComponent(resourceId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    resource: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createResource(
  locale: Locale,
  workspaceId: string,
  payload: BookableResourceCreatePayload,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<{
  resource: BookableResourceRecord;
  etag: string;
  replayed: boolean;
}> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const { data, etag, replayed } =
    await resourceRequest<BookableResourceRecord>(
      "/v1/resources",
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
    resource: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function updateResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  patch: BookableResourcePatchPayload,
  etag: string,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<{
  resource: BookableResourceRecord;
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
  } = await resourceRequest<BookableResourceRecord>(
    `/v1/resources/${encodeURIComponent(resourceId)}`,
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
    resource: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}

async function transitionResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  action: "activate" | "deactivate" | "archive",
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
): Promise<{
  resource: BookableResourceRecord;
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
  const { data, etag, replayed } =
    await resourceRequest<BookableResourceRecord>(
      `/v1/resources/${encodeURIComponent(resourceId)}/${action}`,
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
    resource: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export function activateResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionResource(
    locale,
    workspaceId,
    resourceId,
    "activate",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}

export function deactivateResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionResource(
    locale,
    workspaceId,
    resourceId,
    "deactivate",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}

export function archiveResource(
  locale: Locale,
  workspaceId: string,
  resourceId: string,
  idempotencyKey?: string,
  expectedEtag?: string | null,
  signal?: AbortSignal,
) {
  return transitionResource(
    locale,
    workspaceId,
    resourceId,
    "archive",
    idempotencyKey,
    expectedEtag,
    signal,
  );
}
