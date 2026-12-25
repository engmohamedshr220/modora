import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";
import type { WebhookEventType } from "./webhookApi";

export type DeliveryStatus =
  "pending" | "delivering" | "succeeded" | "exhausted";

export type WebhookDeliverySummary = {
  id: string;
  workspace_id: string;
  event_id: string;
  event_type: string;
  endpoint_id: string;
  endpoint_label: string;
  status: DeliveryStatus;
  attempt_count: number;
  next_retry_at: string | null;
  last_attempt_at: string | null;
  created_at: string;
  updated_at: string;
};

export type WebhookDeliveryAttempt = {
  attempt_number: number;
  started_at: string;
  finished_at: string;
  response_status: number | null;
  error_code: string | null;
  duration_ms: number;
  request_id: string;
};

export type WebhookDeliveryDetail = WebhookDeliverySummary & {
  attempts: WebhookDeliveryAttempt[];
};

export type WebhookDeliveryPage = {
  results: WebhookDeliverySummary[];
  next: string | null;
  previous: string | null;
};

export type DeliveryFilters = {
  status: DeliveryStatus | "";
  event_type: WebhookEventType | "";
  endpoint_id: string;
  created_from: string;
  created_to: string;
};

export type DeliveryReplayCommand = {
  id: string;
  key: string;
};

export class DeliveryError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

const base = "/v1/webhook_deliveries";
const validStatuses: readonly string[] = [
  "pending",
  "delivering",
  "succeeded",
  "exhausted",
];

async function request(
  locale: Locale,
  workspace: string,
  path: string,
  signal: AbortSignal,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(base + path, {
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
    const data: unknown = await response.json();
    if (!response.ok) {
      const code = (data as { code?: string })?.code ?? "transport_error";
      throw new DeliveryError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data,
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (error instanceof DeliveryError || signal.aborted) throw error;
    throw new DeliveryError("transport_error");
  }
}

function validSummary(
  value: unknown,
  workspace: string,
): value is WebhookDeliverySummary {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    [
      "id",
      "event_id",
      "endpoint_id",
      "endpoint_label",
      "created_at",
      "updated_at",
    ].every((key) => typeof row[key] === "string") &&
    typeof row.event_type === "string" &&
    validStatuses.includes(String(row.status)) &&
    typeof row.attempt_count === "number" &&
    (row.next_retry_at === null || typeof row.next_retry_at === "string") &&
    (row.last_attempt_at === null || typeof row.last_attempt_at === "string")
  );
}

function validAttempt(value: unknown): value is WebhookDeliveryAttempt {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.attempt_number === "number" &&
    typeof row.started_at === "string" &&
    typeof row.finished_at === "string" &&
    (row.response_status === null || typeof row.response_status === "number") &&
    (row.error_code === null || typeof row.error_code === "string") &&
    typeof row.duration_ms === "number" &&
    typeof row.request_id === "string"
  );
}

function cursorFromLink(link: string | null) {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== base)
    throw new DeliveryError("transport_error");
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new DeliveryError("transport_error");
  return cursor;
}

export async function listWebhookDeliveries(
  locale: Locale,
  workspace: string,
  filters: DeliveryFilters,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({ limit: "25" });
  if (cursor) params.set("cursor", cursor);
  if (filters.status) params.set("status", filters.status);
  if (filters.event_type) params.set("event_type", filters.event_type);
  if (filters.endpoint_id.trim())
    params.set("endpoint_id", filters.endpoint_id.trim());
  if (filters.created_from.trim() && filters.created_to.trim()) {
    params.set("created_from", filters.created_from.trim());
    params.set("created_to", filters.created_to.trim());
  }
  const { data } = await request(locale, workspace, "?" + params, signal);
  const page = data as WebhookDeliveryPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validSummary(row, workspace))
  )
    throw new DeliveryError("transport_error");
  return {
    results: page.results,
    next: cursorFromLink(page.next),
    previous: cursorFromLink(page.previous),
  };
}

export async function getWebhookDelivery(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
) {
  const { data } = await request(locale, workspace, "/" + id, signal);
  if (
    !validSummary(data, workspace) ||
    !Array.isArray((data as WebhookDeliveryDetail).attempts) ||
    !(data as WebhookDeliveryDetail).attempts.every(validAttempt)
  )
    throw new DeliveryError("transport_error");
  return data as WebhookDeliveryDetail;
}

export async function replayWebhookDelivery(
  locale: Locale,
  workspace: string,
  command: DeliveryReplayCommand,
  signal: AbortSignal,
) {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, replayed } = await request(
    locale,
    workspace,
    "/" + command.id + "/replay",
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": command.key,
      },
      body: JSON.stringify({}),
    },
  );
  if (!validSummary(data, workspace))
    throw new DeliveryError("transport_error");
  return { delivery: data, replayed };
}
