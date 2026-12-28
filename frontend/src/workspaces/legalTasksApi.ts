import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const CASE_TASK_STATUSES = [
  "todo",
  "in_progress",
  "completed",
  "cancelled",
] as const;
export type CaseTaskStatus = (typeof CASE_TASK_STATUSES)[number];

export const CASE_TASK_PRIORITIES = [
  "low",
  "normal",
  "high",
  "urgent",
] as const;
export type CaseTaskPriority = (typeof CASE_TASK_PRIORITIES)[number];

export const CASE_TASK_TRANSITION_ACTIONS = [
  "start",
  "complete",
  "cancel",
] as const;
export type CaseTaskTransitionAction =
  (typeof CASE_TASK_TRANSITION_ACTIONS)[number];

export type CaseTask = {
  id: string;
  case_id: string;
  case_number: string;
  title: string;
  description: string;
  priority: CaseTaskPriority;
  status: CaseTaskStatus;
  due_at: string | null;
  assignee_account_id: string | null;
  completed_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type CaseTaskPage = {
  items: CaseTask[];
  next_cursor: string | null;
};

export type CaseTaskCreatePayload = {
  title: string;
  description?: string;
  priority: CaseTaskPriority;
  due_at?: string | null;
  assignee_account_id?: string | null;
};

export type CaseTaskUpdatePayload = Partial<CaseTaskCreatePayload>;

const taskErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "stale_version",
  "invalid_state_transition",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type TaskErrorCode = (typeof taskErrorCodes)[number] | "transport_error";

export class LegalTasksApiError extends Error {
  constructor(
    public code: TaskErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): TaskErrorCode {
  return (
    taskErrorCodes.find((candidate) => candidate === value) ?? "transport_error"
  );
}

async function taskRequest<T>(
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
      throw new LegalTasksApiError(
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
      error instanceof LegalTasksApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new LegalTasksApiError("transport_error");
  }
}

function normalizeTaskPage(data: unknown): CaseTaskPage {
  const payload = (data ?? {}) as {
    items?: unknown;
    next_cursor?: unknown;
  };
  return {
    items: Array.isArray(payload.items) ? (payload.items as CaseTask[]) : [],
    next_cursor:
      typeof payload.next_cursor === "string" ? payload.next_cursor : null,
  };
}

export async function listCaseTasks(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  options: {
    status?: CaseTaskStatus;
    priority?: CaseTaskPriority;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<CaseTaskPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.priority) params.set("priority", options.priority);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await taskRequest<unknown>(
    `/v1/cases/${encodeURIComponent(caseId)}/tasks${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizeTaskPage(data);
}

export async function listDeadlineQueue(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: CaseTaskStatus;
    priority?: CaseTaskPriority;
    assignedToMe?: boolean;
    overdue?: boolean;
    dueBefore?: string;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<CaseTaskPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.priority) params.set("priority", options.priority);
  if (options.assignedToMe) params.set("assigned_to_me", "true");
  if (options.overdue) params.set("overdue", "true");
  if (options.dueBefore) params.set("due_before", options.dueBefore);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await taskRequest<unknown>(
    `/v1/case_tasks${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizeTaskPage(data);
}

export async function getCaseTask(
  locale: Locale,
  workspaceId: string,
  taskId: string,
  signal?: AbortSignal,
): Promise<{ task: CaseTask; etag: string }> {
  const { data, etag } = await taskRequest<CaseTask>(
    `/v1/case_tasks/${encodeURIComponent(taskId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    task: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function createCaseTask(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  payload: CaseTaskCreatePayload,
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<{ task: CaseTask; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await taskRequest<CaseTask>(
    `/v1/cases/${encodeURIComponent(caseId)}/tasks`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
  );
  return {
    task: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function updateCaseTask(
  locale: Locale,
  workspaceId: string,
  taskId: string,
  payload: CaseTaskUpdatePayload,
  etag: string,
  signal?: AbortSignal,
): Promise<{ task: CaseTask; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await taskRequest<CaseTask>(
    `/v1/case_tasks/${encodeURIComponent(taskId)}`,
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
    task: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}

/**
 * Execute a case task lifecycle transition.
 * Sends an empty POST with NO Content-Type header or request body per contract.
 */
export async function transitionCaseTask(
  locale: Locale,
  workspaceId: string,
  taskId: string,
  action: CaseTaskTransitionAction,
  etag: string,
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<{ task: CaseTask; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await taskRequest<CaseTask>(
    `/v1/case_tasks/${encodeURIComponent(taskId)}/${action}`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      signal: options.signal,
    },
  );
  return {
    task: data,
    etag: nextEtag ?? `"${data.version}"`,
    replayed,
  };
}
