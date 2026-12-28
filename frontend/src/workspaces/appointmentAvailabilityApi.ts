import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog, type LocalizedText } from "./catalogApi";

export type AppointmentOffering = {
  service_id: string;
  provider_id: string;
  location_id: string;
  service_name: LocalizedText;
  provider_name: LocalizedText;
  location_name: LocalizedText;
  time_zone: string;
};
export type OfferingPage = {
  results: AppointmentOffering[];
  next: string | null;
  previous: string | null;
};
export type AvailableSlot = {
  starts_at: string;
  ends_at: string;
  local_starts_at: string;
  local_ends_at: string;
};
export type AppointmentAvailability = {
  service_id: string;
  provider_id: string;
  location_id: string;
  date: string;
  time_zone: string;
  duration_minutes: number;
  resource_ids?: string[];
  slots: AvailableSlot[];
};

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const utcInstant = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/;
const localInstant =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?[+-]\d{2}:\d{2}$/;

function localized(value: unknown): value is LocalizedText {
  return (
    !!value &&
    typeof value === "object" &&
    Object.values(value).every((text) => typeof text === "string")
  );
}
function offering(value: unknown): value is AppointmentOffering {
  const row = value as AppointmentOffering | null;
  return (
    !!row &&
    [row.service_id, row.provider_id, row.location_id].every(
      (id) => typeof id === "string" && uuid.test(id),
    ) &&
    [row.service_name, row.provider_name, row.location_name].every(localized) &&
    typeof row.time_zone === "string"
  );
}
function cursor(link: unknown): string | null {
  if (link === null) return null;
  if (typeof link !== "string") throw new CatalogError("transport_error");
  const url = new URL(link, window.location.origin);
  if (
    url.origin !== window.location.origin ||
    url.pathname !== "/v1/appointment_offerings" ||
    [...url.searchParams.keys()].some((key) => key !== "cursor") ||
    url.searchParams.getAll("cursor").length !== 1 ||
    !url.searchParams.get("cursor")
  )
    throw new CatalogError("transport_error");
  return url.searchParams.get("cursor");
}
export async function appointmentOfferings(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  pageCursor: string | null = null,
): Promise<OfferingPage> {
  const query = pageCursor
    ? "?" + new URLSearchParams({ cursor: pageCursor })
    : "";
  const { data } = await requestCatalog(
    "/v1/appointment_offerings" + query,
    locale,
    workspace,
    signal,
  );
  const page = data as OfferingPage;
  if (
    !Array.isArray(page?.results) ||
    page.results.length > 25 ||
    !page.results.every(offering)
  )
    throw new CatalogError("transport_error");
  return {
    results: page.results,
    next: cursor(page.next),
    previous: cursor(page.previous),
  };
}
export async function appointmentAvailability(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  selected: AppointmentOffering,
  date: string,
  resourceIds: string[] = [],
): Promise<AppointmentAvailability> {
  const params = new URLSearchParams({
    service_id: selected.service_id,
    provider_id: selected.provider_id,
    location_id: selected.location_id,
    date,
  });
  if (resourceIds.length > 0) {
    params.set("resource_ids", [...resourceIds].sort().join(","));
  }
  const { data } = await requestCatalog(
    "/v1/appointment_availability?" + params,
    locale,
    workspace,
    signal,
  );
  const row = data as AppointmentAvailability;
  if (
    !row ||
    row.service_id !== selected.service_id ||
    row.provider_id !== selected.provider_id ||
    row.location_id !== selected.location_id ||
    row.date !== date ||
    row.time_zone !== selected.time_zone ||
    !Number.isInteger(row.duration_minutes) ||
    row.duration_minutes < 1 ||
    !Array.isArray(row.slots) ||
    row.slots.length > 200
  )
    throw new CatalogError("transport_error");
  let previous = -Infinity;
  for (const slot of row.slots) {
    if (
      !slot ||
      !utcInstant.test(slot.starts_at) ||
      !utcInstant.test(slot.ends_at) ||
      !localInstant.test(slot.local_starts_at) ||
      !localInstant.test(slot.local_ends_at)
    )
      throw new CatalogError("transport_error");
    const start = Date.parse(slot.starts_at);
    const end = Date.parse(slot.ends_at);
    if (
      !Number.isFinite(start) ||
      !Number.isFinite(end) ||
      start <= previous ||
      end - start !== row.duration_minutes * 60000 ||
      Date.parse(slot.local_starts_at) !== start ||
      Date.parse(slot.local_ends_at) !== end ||
      !slot.local_starts_at.startsWith(date + "T")
    )
      throw new CatalogError("transport_error");
    previous = start;
  }
  return row;
}
