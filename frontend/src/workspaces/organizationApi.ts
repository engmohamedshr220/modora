import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type OrgStatus = "active" | "archived";

export type LocalizedName = {
  en?: string;
  ar?: string;
};

export type BranchRecord = {
  id: string;
  workspace_id: string;
  name: LocalizedName;
  code: string;
  status: OrgStatus;
  version: number;
  created_at: string;
  updated_at: string;
};

export type DepartmentRecord = {
  id: string;
  workspace_id: string;
  branch_id: string;
  name: LocalizedName;
  code: string;
  status: OrgStatus;
  version: number;
  created_at: string;
  updated_at: string;
};

export type OrgPage<T> = {
  next: string | null;
  previous: string | null;
  results: T[];
};

const orgErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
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

export type OrganizationErrorCode =
  (typeof orgErrorCodes)[number] | "transport_error";

export class OrganizationApiError extends Error {
  constructor(
    public code: OrganizationErrorCode,
    public status = 0,
    public retryAfter = 0,
    public field?: string,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): OrganizationErrorCode {
  return (
    orgErrorCodes.find((candidate) => candidate === value) ?? "transport_error"
  );
}

export function orgLocalizedLabel(name: LocalizedName, locale: Locale): string {
  const primary = name[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? name.en : name.ar)?.trim();
  return fallback || "";
}

async function orgRequest<T>(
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
    const data = text ? (JSON.parse(text) as unknown) : null;
    if (!response.ok) {
      const problem = (data ?? {}) as {
        code?: unknown;
        errors?: { field?: string }[];
      };
      throw new OrganizationApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        problem.errors?.[0]?.field,
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (
      error instanceof OrganizationApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new OrganizationApiError("transport_error");
  }
}

function normalizePage<T>(data: Partial<OrgPage<T>> | null): OrgPage<T> {
  return {
    next: typeof data?.next === "string" ? data.next : null,
    previous: typeof data?.previous === "string" ? data.previous : null,
    results: Array.isArray(data?.results) ? data.results : [],
  };
}

export async function listBranches(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: OrgStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<OrgPage<BranchRecord>> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await orgRequest<Partial<OrgPage<BranchRecord>> | null>(
    `/v1/branches${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function createBranch(
  locale: Locale,
  workspaceId: string,
  payload: { name: LocalizedName; code: string },
  idempotencyKey: string,
): Promise<{ branch: BranchRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await orgRequest<BranchRecord>(
    "/v1/branches",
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
    },
  );
  return {
    branch: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function updateBranch(
  locale: Locale,
  workspaceId: string,
  branchId: string,
  patch: { name?: LocalizedName; code?: string },
  etag: string,
  idempotencyKey?: string,
): Promise<{ branch: BranchRecord; etag: string; replayed: boolean }> {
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
  } = await orgRequest<BranchRecord>(
    `/v1/branches/${encodeURIComponent(branchId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers,
      body: JSON.stringify(patch),
    },
  );
  return {
    branch: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function archiveBranch(
  locale: Locale,
  workspaceId: string,
  branchId: string,
  idempotencyKey: string,
  expectedEtag?: string | null,
): Promise<{ branch: BranchRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
    "Idempotency-Key": idempotencyKey,
  };
  if (expectedEtag) headers["If-Match"] = expectedEtag;
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await orgRequest<BranchRecord>(
    `/v1/branches/${encodeURIComponent(branchId)}/archive`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers,
      body: JSON.stringify({}),
    },
  );
  return {
    branch: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function listDepartments(
  locale: Locale,
  workspaceId: string,
  options: {
    branchId?: string;
    status?: OrgStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<OrgPage<DepartmentRecord>> {
  const params = new URLSearchParams();
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await orgRequest<Partial<OrgPage<DepartmentRecord>> | null>(
    `/v1/departments${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function createDepartment(
  locale: Locale,
  workspaceId: string,
  payload: { branch_id: string; name: LocalizedName; code: string },
  idempotencyKey: string,
): Promise<{ department: DepartmentRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await orgRequest<DepartmentRecord>(
    "/v1/departments",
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
    },
  );
  return {
    department: data,
    etag: etag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function updateDepartment(
  locale: Locale,
  workspaceId: string,
  departmentId: string,
  patch: { name?: LocalizedName; code?: string },
  etag: string,
  idempotencyKey?: string,
): Promise<{ department: DepartmentRecord; etag: string; replayed: boolean }> {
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
  } = await orgRequest<DepartmentRecord>(
    `/v1/departments/${encodeURIComponent(departmentId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers,
      body: JSON.stringify(patch),
    },
  );
  return {
    department: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}

export async function archiveDepartment(
  locale: Locale,
  workspaceId: string,
  departmentId: string,
  idempotencyKey: string,
  expectedEtag?: string | null,
): Promise<{ department: DepartmentRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
    "Idempotency-Key": idempotencyKey,
  };
  if (expectedEtag) headers["If-Match"] = expectedEtag;
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await orgRequest<DepartmentRecord>(
    `/v1/departments/${encodeURIComponent(departmentId)}/archive`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers,
      body: JSON.stringify({}),
    },
  );
  return {
    department: data,
    etag: nextEtag ?? `"v${data.version}"`,
    replayed,
  };
}
