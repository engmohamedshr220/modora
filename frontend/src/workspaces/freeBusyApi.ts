import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type FreeBusyGrantStatus = "pending" | "active" | "revoked";
export type FreeBusyGrantDirection = "outgoing" | "incoming";
export type FreeBusySubjectType = "provider" | "resource";

export type FreeBusyGrantRecord = {
  id: string;
  source_workspace_id: string;
  target_workspace_id: string;
  direction: FreeBusyGrantDirection;
  subject_type: FreeBusySubjectType;
  subject_id: string;
  status: FreeBusyGrantStatus;
  expires_at: string | null;
  accepted_at: string | null;
  revoked_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type FreeBusyGrantSnapshot = {
  grant: FreeBusyGrantRecord;
  etag: string;
};

export type FreeBusyGrantPage = {
  results: FreeBusyGrantRecord[];
  next: string | null;
  previous: string | null;
};

export type FreeBusyGrantInput = {
  target_workspace_id: string;
  subject_type: FreeBusySubjectType;
  subject_id: string;
  expires_at?: string | null;
  key?: string;
};

export type OpaqueBusyInterval = {
  occupied_start: string;
  occupied_end: string;
  reason: "unavailable";
};

export type CrossWorkspaceFreeBusyResult = {
  grant_id: string;
  subject_type: FreeBusySubjectType;
  subject_id: string;
  start_date: string;
  end_date: string;
  opaque_busy_intervals: OpaqueBusyInterval[];
};

export type FreeBusyErrorCode =
  | "validation_error"
  | "authentication_required"
  | "permission_denied"
  | "entitlement_required"
  | "not_found"
  | "conflict"
  | "invalid_state_transition"
  | "precondition_required"
  | "precondition_failed"
  | "idempotency_key_reused"
  | "rate_limited"
  | "service_unavailable"
  | "transport_error";

export class FreeBusyApiError extends Error {
  constructor(
    public code: FreeBusyErrorCode,
    public status = 0,
    public retryAfter = 0,
    public fields: string[] = [],
  ) {
    super(code);
  }
}

const grantsBase = "/v1/free_busy_grants";
const freeBusyBase = "/v1/cross_workspace_free_busy";

const knownErrorCodes = new Set<FreeBusyErrorCode>([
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
  "rate_limited",
  "service_unavailable",
]);

function parseErrorCode(value: unknown): FreeBusyErrorCode {
  if (
    typeof value === "string" &&
    knownErrorCodes.has(value as FreeBusyErrorCode)
  ) {
    return value as FreeBusyErrorCode;
  }
  return "transport_error";
}

function validGrant(value: unknown): value is FreeBusyGrantRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    [
      "id",
      "source_workspace_id",
      "target_workspace_id",
      "subject_id",
      "created_at",
      "updated_at",
    ].every((key) => typeof row[key] === "string") &&
    (row.direction === "outgoing" || row.direction === "incoming") &&
    (row.subject_type === "provider" || row.subject_type === "resource") &&
    (row.status === "pending" ||
      row.status === "active" ||
      row.status === "revoked") &&
    (row.expires_at === null || typeof row.expires_at === "string") &&
    (row.accepted_at === null || typeof row.accepted_at === "string") &&
    (row.revoked_at === null || typeof row.revoked_at === "string") &&
    typeof row.version === "number"
  );
}

function validOpaqueInterval(value: unknown): value is OpaqueBusyInterval {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.occupied_start === "string" &&
    typeof row.occupied_end === "string" &&
    row.reason === "unavailable"
  );
}

function validFreeBusyResult(
  value: unknown,
): value is CrossWorkspaceFreeBusyResult {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.grant_id === "string" &&
    (row.subject_type === "provider" || row.subject_type === "resource") &&
    typeof row.subject_id === "string" &&
    typeof row.start_date === "string" &&
    typeof row.end_date === "string" &&
    Array.isArray(row.opaque_busy_intervals) &&
    row.opaque_busy_intervals.every(validOpaqueInterval)
  );
}

function cursorFromLink(link: string | null): string | null {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== grantsBase) {
    throw new FreeBusyApiError("transport_error");
  }
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new FreeBusyApiError("transport_error");
  return cursor;
}

async function freeBusyRequest(
  url: string,
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  options: RequestInit = {},
): Promise<{ data: unknown; etag: string | null }> {
  try {
    const response = await fetch(url, {
      ...options,
      signal,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept-Language": locale,
        "Modora-Workspace": workspace,
        ...options.headers,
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
        errors?: Array<{ field?: unknown }>;
      };
      const fields = Array.isArray(problem.errors)
        ? problem.errors
            .map((item) => item?.field)
            .filter((field): field is string => typeof field === "string")
        : [];
      throw new FreeBusyApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        fields,
      );
    }
    return {
      data,
      etag: response.headers.get("ETag"),
    };
  } catch (error) {
    if (error instanceof FreeBusyApiError || signal.aborted) throw error;
    throw new FreeBusyApiError("transport_error");
  }
}

export async function listFreeBusyGrants(
  locale: Locale,
  workspace: string,
  options: {
    limit?: number;
    cursor?: string | null;
    direction?: FreeBusyGrantDirection | "";
    status?: FreeBusyGrantStatus | "";
    subjectType?: FreeBusySubjectType | "";
  },
  signal: AbortSignal,
): Promise<FreeBusyGrantPage> {
  const params = new URLSearchParams({ limit: String(options.limit ?? 25) });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.direction) params.set("direction", options.direction);
  if (options.status) params.set("status", options.status);
  if (options.subjectType) params.set("subject_type", options.subjectType);
  const { data } = await freeBusyRequest(
    `${grantsBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as Partial<FreeBusyGrantPage> | null;
  if (!Array.isArray(page?.results) || !page.results.every(validGrant)) {
    throw new FreeBusyApiError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(typeof page.next === "string" ? page.next : null),
    previous: cursorFromLink(
      typeof page.previous === "string" ? page.previous : null,
    ),
  };
}

export async function getFreeBusyGrant(
  locale: Locale,
  workspace: string,
  grantId: string,
  signal: AbortSignal,
): Promise<FreeBusyGrantSnapshot> {
  const { data, etag } = await freeBusyRequest(
    `${grantsBase}/${encodeURIComponent(grantId)}`,
    locale,
    workspace,
    signal,
  );
  if (!validGrant(data) || data.id !== grantId) {
    throw new FreeBusyApiError("transport_error");
  }
  return {
    grant: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createFreeBusyGrant(
  locale: Locale,
  workspace: string,
  input: FreeBusyGrantInput,
  signal: AbortSignal,
): Promise<FreeBusyGrantSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await freeBusyRequest(
    grantsBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validGrant(data)) {
    throw new FreeBusyApiError("transport_error");
  }
  return {
    grant: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function acceptFreeBusyGrant(
  locale: Locale,
  workspace: string,
  grantId: string,
  etag: string,
  signal: AbortSignal,
  idempotencyKey?: string,
): Promise<FreeBusyGrantSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag: nextEtag } = await freeBusyRequest(
    `${grantsBase}/${encodeURIComponent(grantId)}/accept`,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
      },
      body: JSON.stringify({}),
    },
  );
  if (!validGrant(data) || data.id !== grantId) {
    throw new FreeBusyApiError("transport_error");
  }
  return {
    grant: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function revokeFreeBusyGrant(
  locale: Locale,
  workspace: string,
  grantId: string,
  etag: string,
  signal: AbortSignal,
  idempotencyKey?: string,
): Promise<FreeBusyGrantSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag: nextEtag } = await freeBusyRequest(
    `${grantsBase}/${encodeURIComponent(grantId)}/revoke`,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
      },
      body: JSON.stringify({}),
    },
  );
  if (!validGrant(data) || data.id !== grantId) {
    throw new FreeBusyApiError("transport_error");
  }
  return {
    grant: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function queryCrossWorkspaceFreeBusy(
  locale: Locale,
  workspace: string,
  query: {
    grantId: string;
    startDate: string;
    endDate: string;
  },
  signal: AbortSignal,
): Promise<CrossWorkspaceFreeBusyResult> {
  const params = new URLSearchParams({
    grant_id: query.grantId,
    start_date: query.startDate,
    end_date: query.endDate,
  });
  const { data } = await freeBusyRequest(
    `${freeBusyBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  if (!validFreeBusyResult(data)) {
    throw new FreeBusyApiError("transport_error");
  }
  return data;
}
