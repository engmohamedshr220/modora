import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog, type LocalizedText } from "./catalogApi";

export type CalendarResourceSummary = {
  id: string;
  code: string;
  resource_type: string;
  name: LocalizedText;
};

export type AppointmentCalendarItem = {
  id: string;
  service_id: string;
  service_name: LocalizedText;
  provider_id: string;
  provider_name: LocalizedText;
  location_id: string;
  location_name: LocalizedText;
  customer_id: string | null;
  customer_name: string | null;
  resource_ids?: string[];
  resources?: CalendarResourceSummary[];
  starts_at: string;
  ends_at: string;
  local_starts_at: string;
  local_ends_at: string;
  time_zone: string;
  status: string;
  approval_expires_at: string | null;
  source: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type AppointmentCalendarPage = {
  next: string | null;
  previous: string | null;
  results: AppointmentCalendarItem[];
};

export type CalendarQuery = {
  startsFrom: string;
  startsTo: string;
  status?: string;
  resourceId?: string;
  cursor?: string | null;
  limit?: number;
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

function isCalendarItem(value: unknown): value is AppointmentCalendarItem {
  if (!value || typeof value !== "object") return false;
  const item = value as AppointmentCalendarItem;
  return (
    uuid.test(item.id) &&
    uuid.test(item.service_id) &&
    uuid.test(item.provider_id) &&
    uuid.test(item.location_id) &&
    utc.test(item.starts_at) &&
    utc.test(item.ends_at) &&
    typeof item.local_starts_at === "string" &&
    typeof item.local_ends_at === "string" &&
    typeof item.time_zone === "string" &&
    typeof item.status === "string" &&
    Number.isInteger(item.version) &&
    item.version >= 1
  );
}

export async function getAppointmentCalendar(
  locale: Locale,
  workspaceId: string,
  query: CalendarQuery,
  signal: AbortSignal,
): Promise<AppointmentCalendarPage> {
  const params = new URLSearchParams({
    starts_from: query.startsFrom,
    starts_to: query.startsTo,
  });
  if (query.status) params.set("status", query.status);
  if (query.resourceId) params.set("resource_id", query.resourceId);
  if (query.cursor) params.set("cursor", query.cursor);
  if (query.limit) params.set("limit", String(query.limit));
  const { data } = await requestCatalog(
    `/v1/appointment_calendar?${params.toString()}`,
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
    !body.results.every(isCalendarItem)
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    next: cursorFromLink(body.next),
    previous: cursorFromLink(body.previous),
    results: body.results,
  };
}
