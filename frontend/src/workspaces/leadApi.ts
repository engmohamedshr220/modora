import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type LeadSource =
  "manual" | "referral" | "website" | "social" | "phone" | "other";

export type LeadRecord = {
  id: string;
  workspace_id: string;
  branch_id: string | null;
  department_id: string | null;
  full_name: string;
  email: string | null;
  phone: string | null;
  source: LeadSource;
  notes: string | null;
  assignee_membership_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type LeadPage = {
  results: LeadRecord[];
  next: string | null;
  previous: string | null;
};

export type LeadAssignee = { id: string; label: string };
export type LeadReceipt = {
  id: string;
  workspace_id: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type LeadInput = {
  full_name: string;
  email?: string | null;
  phone?: string | null;
  source?: LeadSource;
  notes?: string | null;
  assignee_membership_id?: string | null;
  branch_id?: string | null;
  department_id?: string | null;
};

export type LeadPatch = Partial<
  Pick<
    LeadInput,
    | "full_name"
    | "email"
    | "phone"
    | "source"
    | "notes"
    | "assignee_membership_id"
  >
>;

export type LeadFieldError = {
  field?: string;
  code?: string;
  message?: string;
};

const leadErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type LeadErrorCode = (typeof leadErrorCodes)[number] | "transport_error";

export class LeadError extends Error {
  constructor(
    public code: LeadErrorCode,
    public status = 0,
    public retryAfter = 0,
    public errors: LeadFieldError[] = [],
  ) {
    super(code);
  }
}

function parseCode(value: unknown): LeadErrorCode {
  return (
    leadErrorCodes.find((candidate) => candidate === value) ?? "transport_error"
  );
}

function parseErrors(value: unknown): LeadFieldError[] {
  const errors = (value as { errors?: unknown } | null)?.errors;
  if (!Array.isArray(errors)) return [];
  return errors.filter(
    (item): item is LeadFieldError =>
      Boolean(item) &&
      typeof item === "object" &&
      (typeof (item as LeadFieldError).field === "string" ||
        typeof (item as LeadFieldError).code === "string"),
  );
}

async function request<T>(
  path: string,
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  options: RequestInit = {},
): Promise<{
  data: T;
  etag: string | null;
  replayed: boolean;
  link: string | null;
}> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...options,
      signal,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
        "Modora-Workspace": workspace,
        ...options.headers,
      },
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new LeadError("transport_error");
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    if (response.ok) throw new LeadError("transport_error", response.status);
  }
  if (!response.ok) {
    const code = parseCode((body as { code?: unknown } | null)?.code);
    throw new LeadError(
      code,
      response.status,
      Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      parseErrors(body),
    );
  }
  return {
    data: body as T,
    etag: response.headers.get("ETag"),
    replayed: response.headers.get("Idempotent-Replayed") === "true",
    link: response.headers.get("Link"),
  };
}

function queryPath(filters: {
  cursor?: string | null;
  source?: LeadSource | "all";
  assignee?: string | "all" | "unassigned";
}): string {
  const params = new URLSearchParams();
  if (filters.cursor) params.set("cursor", filters.cursor);
  if (filters.source && filters.source !== "all") {
    params.set("source", filters.source);
  }
  if (filters.assignee && filters.assignee !== "all") {
    params.set("assignee_membership_id", filters.assignee);
  }
  const query = params.toString();
  return `/v1/leads${query ? `?${query}` : ""}`;
}

export function listLeads(
  locale: Locale,
  workspace: string,
  filters: {
    cursor?: string | null;
    source?: LeadSource | "all";
    assignee?: string | "all" | "unassigned";
  },
  signal: AbortSignal,
) {
  return request<LeadPage>(queryPath(filters), locale, workspace, signal).then(
    (result) => result.data,
  );
}

export function getLead(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
) {
  return request<LeadRecord>(
    `/v1/leads/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
  ).then((result) => {
    if (!result.etag) throw new LeadError("transport_error", 200);
    const related =
      result.link?.match(
        /<\/v1\/deals\/([0-9a-f-]+)>\s*;\s*rel="related"/i,
      )?.[1] ?? null;
    return { lead: result.data, etag: result.etag, relatedDealId: related };
  });
}

export function listLeadAssignees(
  locale: Locale,
  workspace: string,
  scope: {
    branchId?: string | null;
    departmentId?: string | null;
    cursor?: string | null;
    limit?: number;
    includeAllVisible?: boolean;
  },
  signal: AbortSignal,
) {
  const params = new URLSearchParams();
  if (scope.limit) params.set("limit", String(scope.limit));
  if (scope.includeAllVisible) params.set("visible", "1");
  if (scope.branchId) params.set("branch_id", scope.branchId);
  if (scope.departmentId) params.set("department_id", scope.departmentId);
  if (scope.cursor) params.set("cursor", scope.cursor);
  const query = params.toString();
  return request<{ results: LeadAssignee[]; next: string | null }>(
    `/v1/lead_assignees${query ? `?${query}` : ""}`,
    locale,
    workspace,
    signal,
  ).then((result) => result.data);
}

export function createLead(
  locale: Locale,
  workspace: string,
  input: LeadInput,
  key: string,
  signal: AbortSignal,
) {
  return csrfToken(locale).then((csrf) =>
    request<LeadReceipt>("/v1/leads", locale, workspace, signal, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        "X-CSRFToken": csrf,
      },
      body: JSON.stringify(input),
    }),
  );
}

export function updateLead(
  locale: Locale,
  workspace: string,
  id: string,
  input: LeadPatch,
  etag: string,
  signal: AbortSignal,
) {
  return csrfToken(locale).then((csrf) =>
    request<LeadRecord>(
      `/v1/leads/${encodeURIComponent(id)}`,
      locale,
      workspace,
      signal,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "If-Match": etag,
          "X-CSRFToken": csrf,
        },
        body: JSON.stringify(input),
      },
    ).then((result) => {
      if (!result.etag) throw new LeadError("transport_error", 200);
      return { lead: result.data, etag: result.etag };
    }),
  );
}
