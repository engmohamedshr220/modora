import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog } from "./catalogApi";

export type AppointmentNotification = {
  id: string;
  appointment_id: string;
  kind: string;
  channel: string;
  locale: string;
  status: string;
  attempt_count: number;
  sent_at: string | null;
  last_attempt_at: string | null;
  next_retry_at: string | null;
  last_error_code: string | null;
  created_at: string;
  updated_at: string;
};

export type AppointmentNotificationPage = {
  next: string | null;
  previous: string | null;
  results: AppointmentNotification[];
};

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function cursorFromLink(link: unknown): string | null {
  if (link === null) return null;
  if (typeof link !== "string") throw new CatalogError("transport_error");
  try {
    return new URL(link, window.location.origin).searchParams.get("cursor");
  } catch {
    throw new CatalogError("transport_error");
  }
}

function isNotification(value: unknown): value is AppointmentNotification {
  if (!value || typeof value !== "object") return false;
  const item = value as AppointmentNotification;
  return (
    uuid.test(item.id) &&
    uuid.test(item.appointment_id) &&
    typeof item.kind === "string" &&
    typeof item.channel === "string" &&
    typeof item.locale === "string" &&
    typeof item.status === "string" &&
    Number.isInteger(item.attempt_count) &&
    item.attempt_count >= 0
  );
}

export async function listAppointmentNotifications(
  locale: Locale,
  workspaceId: string,
  appointmentId: string,
  options: { cursor?: string | null; limit?: number } = {},
  signal: AbortSignal,
): Promise<AppointmentNotificationPage> {
  const params = new URLSearchParams();
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit) params.set("limit", String(options.limit));
  const query = params.toString();
  const basePath = `/v1/appointments/${encodeURIComponent(appointmentId)}/notifications`;
  const { data } = await requestCatalog(
    query ? `${basePath}?${query}` : basePath,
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
    !body.results.every(isNotification)
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    next: cursorFromLink(body.next),
    previous: cursorFromLink(body.previous),
    results: body.results,
  };
}
