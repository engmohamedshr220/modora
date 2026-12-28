import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";
import type { Workspace } from "./api";

export type StaffRole = "receptionist" | "provider";
export type MembershipRole = "owner" | StaffRole;
export type MembershipStatus = "active" | "revoked";
export type StaffInvitationStatus =
  "pending" | "accepted" | "revoked" | "expired";
export type StaffDeliveryState =
  "pending" | "sending" | "sent" | "exhausted" | "suppressed";

export type Membership = {
  id: string;
  workspace_id: string;
  user_id: string;
  user_email: string;
  role: MembershipRole;
  status: MembershipStatus;
  branch_id?: string | null;
  department_id?: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
};

export type StaffInvitation = {
  id: string;
  workspace_id: string;
  email: string;
  role: StaffRole;
  locale: Locale;
  status: StaffInvitationStatus;
  branch_id?: string | null;
  department_id?: string | null;
  delivery_state: StaffDeliveryState;
  delivery_attempt_count: number;
  sent_at: string | null;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  membership_id: string | null;
  created_at: string;
  updated_at: string;
};

export type AccessibleWorkspaceItem = {
  workspace: Workspace;
  membership: {
    id: string;
    role: MembershipRole;
    status: MembershipStatus;
    branch_id?: string | null;
    department_id?: string | null;
    created_at: string;
    updated_at: string;
  };
};

export type AcceptedInvitation = {
  membership: Membership;
  workspace: {
    id: string;
    name: string;
  };
};

export type StaffPage<T> = {
  next: string | null;
  previous: string | null;
  results: T[];
};

const staffErrorCodes = [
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

export type StaffErrorCode =
  (typeof staffErrorCodes)[number] | "transport_error";

export class StaffApiError extends Error {
  constructor(
    public code: StaffErrorCode,
    public status = 0,
    public retryAfter = 0,
    public field?: string,
  ) {
    super(code);
  }
}

export function extractCursorParam(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url, window.location.origin);
    return parsed.searchParams.get("cursor");
  } catch {
    return null;
  }
}

function parseErrorCode(value: unknown): StaffErrorCode {
  return (
    staffErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

async function staffRequest<T>(
  path: string,
  locale: Locale,
  options: RequestInit = {},
  workspaceId?: string,
): Promise<{ data: T; etag: string | null; replayed: boolean }> {
  try {
    const headers: Record<string, string> = {
      "Accept-Language": locale,
      ...(options.headers as Record<string, string> | undefined),
    };
    if (workspaceId) headers["Modora-Workspace"] = workspaceId;

    const response = await fetch(path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers,
    });
    const text = await response.text();
    const data = text ? (JSON.parse(text) as unknown) : null;
    if (!response.ok) {
      const problem = (data ?? {}) as {
        code?: unknown;
        errors?: { field?: string }[];
      };
      throw new StaffApiError(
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
      error instanceof StaffApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new StaffApiError("transport_error");
  }
}

export async function listAccessibleWorkspaces(
  locale: Locale,
  options: {
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<StaffPage<AccessibleWorkspaceItem>> {
  const params = new URLSearchParams();
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await staffRequest<Partial<
    StaffPage<AccessibleWorkspaceItem>
  > | null>(`/v1/workspaces/accessible${query ? `?${query}` : ""}`, locale, {
    signal: options.signal,
  });
  return {
    next: typeof data?.next === "string" ? data.next : null,
    previous: typeof data?.previous === "string" ? data.previous : null,
    results: Array.isArray(data?.results) ? data.results : [],
  };
}

export async function listMemberships(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: MembershipStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<StaffPage<Membership>> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await staffRequest<StaffPage<Membership>>(
    `/v1/memberships${query ? `?${query}` : ""}`,
    locale,
    { signal: options.signal },
    workspaceId,
  );
  return data;
}

export async function getMembership(
  locale: Locale,
  workspaceId: string,
  membershipId: string,
  signal?: AbortSignal,
): Promise<{ membership: Membership; etag: string | null }> {
  const { data, etag } = await staffRequest<Membership>(
    `/v1/memberships/${encodeURIComponent(membershipId)}`,
    locale,
    { signal },
    workspaceId,
  );
  return { membership: data, etag };
}

export async function revokeMembership(
  locale: Locale,
  workspaceId: string,
  membershipId: string,
  idempotencyKey: string,
  expectedEtag?: string | null,
): Promise<{ membership: Membership; etag: string | null; replayed: boolean }> {
  const token = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": token,
    "Idempotency-Key": idempotencyKey,
  };
  if (expectedEtag) headers["If-Match"] = expectedEtag;
  const { data, etag, replayed } = await staffRequest<Membership>(
    `/v1/memberships/${encodeURIComponent(membershipId)}/revoke`,
    locale,
    {
      method: "POST",
      headers,
      body: JSON.stringify({}),
    },
    workspaceId,
  );
  return { membership: data, etag, replayed };
}

export async function listStaffInvitations(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: StaffInvitationStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<StaffPage<StaffInvitation>> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await staffRequest<StaffPage<StaffInvitation>>(
    `/v1/staff_invitations${query ? `?${query}` : ""}`,
    locale,
    { signal: options.signal },
    workspaceId,
  );
  return data;
}

export async function createStaffInvitation(
  locale: Locale,
  workspaceId: string,
  payload: {
    email: string;
    role: StaffRole;
    locale?: Locale;
    branch_id?: string | null;
    department_id?: string | null;
  },
  idempotencyKey: string,
): Promise<{
  invitation: StaffInvitation;
  etag: string | null;
  replayed: boolean;
}> {
  const token = await csrfToken(locale);
  const body: Record<string, unknown> = {
    email: payload.email,
    role: payload.role,
    locale: payload.locale ?? locale,
  };
  if (payload.branch_id !== undefined) body.branch_id = payload.branch_id;
  if (payload.department_id !== undefined) {
    body.department_id = payload.department_id;
  }
  const { data, etag, replayed } = await staffRequest<StaffInvitation>(
    "/v1/staff_invitations",
    locale,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": token,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(body),
    },
    workspaceId,
  );
  return { invitation: data, etag, replayed };
}

export async function updateMembershipScope(
  locale: Locale,
  workspaceId: string,
  membershipId: string,
  patch: {
    branch_id?: string | null;
    department_id?: string | null;
  },
  etag: string,
  idempotencyKey?: string,
): Promise<{ membership: Membership; etag: string | null; replayed: boolean }> {
  const token = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": token,
    "If-Match": etag,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await staffRequest<Membership>(
    `/v1/memberships/${encodeURIComponent(membershipId)}`,
    locale,
    {
      method: "PATCH",
      headers,
      body: JSON.stringify(patch),
    },
    workspaceId,
  );
  return { membership: data, etag: nextEtag, replayed };
}

export async function revokeStaffInvitation(
  locale: Locale,
  workspaceId: string,
  invitationId: string,
  idempotencyKey: string,
  expectedEtag?: string | null,
): Promise<{
  invitation: StaffInvitation;
  etag: string | null;
  replayed: boolean;
}> {
  const token = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": token,
    "Idempotency-Key": idempotencyKey,
  };
  if (expectedEtag) headers["If-Match"] = expectedEtag;
  const { data, etag, replayed } = await staffRequest<StaffInvitation>(
    `/v1/staff_invitations/${encodeURIComponent(invitationId)}/revoke`,
    locale,
    {
      method: "POST",
      headers,
      body: JSON.stringify({}),
    },
    workspaceId,
  );
  return { invitation: data, etag, replayed };
}

export async function acceptStaffInvitation(
  locale: Locale,
  invitationToken: string,
  idempotencyKey: string,
): Promise<{ result: AcceptedInvitation; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, replayed } = await staffRequest<AcceptedInvitation>(
    "/v1/staff_invitations/accept",
    locale,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify({ token: invitationToken }),
    },
  );
  return { result: data, replayed };
}
