import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";
import { CatalogError, requestCatalog } from "./catalogApi";

export type AppointmentDecision = "confirm" | "decline";

export type AppointmentItem = {
  id: string;
  service_id: string;
  provider_id: string;
  location_id: string;
  customer_id: string | null;
  resource_ids?: string[];
  starts_at: string;
  ends_at: string;
  time_zone: string;
  status: string;
  approval_expires_at: string | null;
  source: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type AppointmentPage = {
  next: string | null;
  previous: string | null;
  results: AppointmentItem[];
};

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const utc = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/;

function cursorFromLink(link: unknown): string | null {
  if (link === null) return null;
  if (typeof link !== "string") throw new CatalogError("transport_error");
  try {
    return new URL(link, window.location.origin).searchParams.get("cursor");
  } catch {
    throw new CatalogError("transport_error");
  }
}

function isAppointmentItem(value: unknown): value is AppointmentItem {
  if (!value || typeof value !== "object") return false;
  const item = value as AppointmentItem;
  return (
    uuid.test(item.id) &&
    uuid.test(item.service_id) &&
    uuid.test(item.provider_id) &&
    uuid.test(item.location_id) &&
    (item.customer_id === null || uuid.test(item.customer_id)) &&
    utc.test(item.starts_at) &&
    utc.test(item.ends_at) &&
    typeof item.time_zone === "string" &&
    typeof item.status === "string" &&
    (item.approval_expires_at === null || utc.test(item.approval_expires_at)) &&
    typeof item.source === "string" &&
    Number.isInteger(item.version) &&
    item.version >= 1 &&
    utc.test(item.created_at) &&
    utc.test(item.updated_at)
  );
}

export async function listAppointments(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: string;
    resourceId?: string;
    cursor?: string | null;
    limit?: number;
  } = {},
  signal: AbortSignal,
): Promise<AppointmentPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.resourceId) params.set("resource_id", options.resourceId);
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit) params.set("limit", String(options.limit));
  const query = params.toString();
  const { data } = await requestCatalog(
    query ? `/v1/appointments?${query}` : "/v1/appointments",
    locale,
    workspaceId,
    signal,
  );
  const body = data as {
    next?: unknown;
    previous?: unknown;
    results?: unknown;
  } | null;
  if (
    !body ||
    !Array.isArray(body.results) ||
    !body.results.every(isAppointmentItem)
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    next: cursorFromLink(body.next),
    previous: cursorFromLink(body.previous),
    results: body.results,
  };
}

export async function decideAppointment(
  locale: Locale,
  workspaceId: string,
  appointmentId: string,
  decision: AppointmentDecision,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<AppointmentItem> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const { data } = await requestCatalog(
    `/v1/appointments/${encodeURIComponent(appointmentId)}/${decision}`,
    locale,
    workspaceId,
    signal ?? new AbortController().signal,
    {
      method: "POST",
      headers,
    },
  );
  if (!isAppointmentItem(data) || data.id !== appointmentId) {
    throw new CatalogError("transport_error");
  }
  const expectedStatus = decision === "confirm" ? "confirmed" : "declined";
  if (data.status !== expectedStatus) {
    throw new CatalogError("transport_error");
  }
  return data;
}

export async function rescheduleAppointment(
  locale: Locale,
  workspaceId: string,
  appointmentId: string,
  startsAt: string,
  idempotencyKey?: string,
  signal?: AbortSignal,
  resourceIds?: string[],
): Promise<AppointmentItem> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const payload: { starts_at: string; resource_ids?: string[] } = {
    starts_at: startsAt,
    ...(resourceIds !== undefined
      ? { resource_ids: [...resourceIds].sort() }
      : {}),
  };
  const { data } = await requestCatalog(
    `/v1/appointments/${encodeURIComponent(appointmentId)}/reschedule`,
    locale,
    workspaceId,
    signal ?? new AbortController().signal,
    {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    },
  );
  if (!isAppointmentItem(data) || data.id !== appointmentId) {
    throw new CatalogError("transport_error");
  }
  return data;
}

export async function cancelAppointment(
  locale: Locale,
  workspaceId: string,
  appointmentId: string,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<AppointmentItem> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const { data } = await requestCatalog(
    `/v1/appointments/${encodeURIComponent(appointmentId)}/cancel`,
    locale,
    workspaceId,
    signal ?? new AbortController().signal,
    {
      method: "POST",
      headers,
    },
  );
  if (
    !isAppointmentItem(data) ||
    data.id !== appointmentId ||
    data.status !== "cancelled"
  ) {
    throw new CatalogError("transport_error");
  }
  return data;
}

export type AppointmentOutcome = "check_in" | "complete" | "no_show";

const outcomeStatus: Record<AppointmentOutcome, string> = {
  check_in: "checked_in",
  complete: "completed",
  no_show: "no_show",
};

export async function recordAppointmentOutcome(
  locale: Locale,
  workspaceId: string,
  appointmentId: string,
  action: AppointmentOutcome,
  idempotencyKey?: string,
  signal?: AbortSignal,
): Promise<AppointmentItem> {
  const csrf = await csrfToken(locale);
  const headers: Record<string, string> = {
    "X-CSRFToken": csrf,
  };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const { data } = await requestCatalog(
    `/v1/appointments/${encodeURIComponent(appointmentId)}/${action}`,
    locale,
    workspaceId,
    signal ?? new AbortController().signal,
    {
      method: "POST",
      headers,
    },
  );
  if (
    !isAppointmentItem(data) ||
    data.id !== appointmentId ||
    data.status !== outcomeStatus[action]
  ) {
    throw new CatalogError("transport_error");
  }
  return data;
}
