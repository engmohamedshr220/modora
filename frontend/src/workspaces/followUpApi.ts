import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type FollowUpStatus = "open" | "completed" | "cancelled";
export type FollowUp = {
  id: string;
  workspace_id: string;
  deal_id: string;
  title: string;
  assignee_membership_id: string;
  assignee_label: string;
  assignee_available: boolean;
  due_at: string;
  workspace_time_zone: string;
  status: FollowUpStatus;
  is_overdue: boolean;
  version: number;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
};
export type FollowUpAssignee = {
  id: string;
  label: string;
};
export type FollowUpPage<T> = {
  results: T[];
  next: string | null;
  previous: string | null;
};
export class FollowUpApiError extends Error {
  constructor(
    public code: string,
    public status: number,
    public allowedOffsets: number[] = [],
  ) {
    super(code);
  }
}

async function request<T>(
  locale: Locale,
  workspace: string,
  path: string,
  signal: AbortSignal,
  method = "GET",
  body?: unknown,
  etag?: string,
  key?: string,
): Promise<{ data: T; etag: string | null }> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Accept-Language": locale,
    "Modora-Workspace": workspace,
  };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = await csrfToken(locale);
    if (etag) headers["If-Match"] = etag;
    if (key) headers["Idempotency-Key"] = key;
  }
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      signal,
      credentials: "same-origin",
      cache: "no-store",
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new FollowUpApiError("transport_error", 0);
  }
  const json: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = json as { code?: string; allowed_offsets?: unknown } | null;
    throw new FollowUpApiError(
      problem?.code ?? "transport_error",
      response.status,
      Array.isArray(problem?.allowed_offsets)
        ? problem.allowed_offsets.filter(
            (value): value is number => typeof value === "number",
          )
        : [],
    );
  }
  if (!json) throw new FollowUpApiError("transport_error", response.status);
  return { data: json as T, etag: response.headers.get("ETag") };
}

const encode = (id: string) => encodeURIComponent(id);
const query = (values: Record<string, string | null | undefined>) => {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value) params.set(key, value);
  }
  return params.size ? `?${params}` : "";
};

export const listFollowUps = (
  locale: Locale,
  workspace: string,
  filters: {
    status?: FollowUpStatus;
    assignedToMe?: boolean;
    dealId?: string;
    cursor?: string | null;
  },
  signal: AbortSignal,
) =>
  request<FollowUpPage<FollowUp>>(
    locale,
    workspace,
    `/v1/follow_ups${query({
      status: filters.status ?? "open",
      assigned_to: filters.assignedToMe ? "me" : null,
      deal_id: filters.dealId,
      cursor: filters.cursor,
    })}`,
    signal,
  );

export const listDealFollowUps = (
  locale: Locale,
  workspace: string,
  dealId: string,
  status: FollowUpStatus,
  cursor: string | null,
  signal: AbortSignal,
) =>
  request<FollowUpPage<FollowUp>>(
    locale,
    workspace,
    `/v1/deals/${encode(dealId)}/follow_ups${query({ status, cursor })}`,
    signal,
  );

export const listFollowUpAssignees = (
  locale: Locale,
  workspace: string,
  dealId: string,
  signal: AbortSignal,
  cursor: string | null = null,
) =>
  request<FollowUpPage<FollowUpAssignee>>(
    locale,
    workspace,
    `/v1/deals/${encode(dealId)}/follow_up_assignees${query({ limit: "100", cursor })}`,
    signal,
  );

export const getFollowUp = (
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
) =>
  request<FollowUp>(locale, workspace, `/v1/follow_ups/${encode(id)}`, signal);

export const createFollowUp = (
  locale: Locale,
  workspace: string,
  dealId: string,
  body: {
    title: string;
    assignee_membership_id: string;
    due_local: string;
    time_zone: string;
    utc_offset_minutes?: number;
  },
  key: string,
  signal: AbortSignal,
) =>
  request<FollowUp>(
    locale,
    workspace,
    `/v1/deals/${encode(dealId)}/follow_ups`,
    signal,
    "POST",
    body,
    undefined,
    key,
  );

export const updateFollowUp = (
  locale: Locale,
  workspace: string,
  id: string,
  body: Partial<Pick<FollowUp, "title" | "assignee_membership_id">> & {
    due_local?: string;
    time_zone?: string;
    utc_offset_minutes?: number;
  } & { status?: "completed" | "cancelled" },
  etag: string,
  key: string,
  signal: AbortSignal,
) =>
  request<FollowUp>(
    locale,
    workspace,
    `/v1/follow_ups/${encode(id)}`,
    signal,
    "PATCH",
    body,
    etag,
    key,
  );

export function cursorFromFollowUpLink(link: string | null): string | null {
  if (!link) return null;
  try {
    const url = new URL(link, window.location.origin);
    return url.origin === window.location.origin
      ? url.searchParams.get("cursor")
      : null;
  } catch {
    return null;
  }
}
