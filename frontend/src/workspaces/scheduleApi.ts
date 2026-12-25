import type { Locale } from "../i18n/messages";
import { csrfToken, SessionError } from "../session/api";
import {
  CatalogError,
  listLocations,
  listProviderAssignments,
  listProviders,
  listServices,
  requestCatalog,
  type LocationRecord,
  type ProviderRecord,
} from "./catalogApi";

export type DayInterval = {
  start_minute: number;
  end_minute: number;
};

export type WeeklyInterval = DayInterval & { weekday: number };

type Schedule = {
  provider_id: string;
  location_id: string;
  time_zone: string;
  version: number;
  weekly_hours: WeeklyInterval[];
};

export type ScheduleSnapshot = { schedule: Schedule; etag: string };
export type ScheduleProvider = ProviderRecord & { locations: LocationRecord[] };

async function readAll<T>(
  fetchPage: (
    cursor: string | null,
  ) => Promise<{ results: T[]; next: string | null }>,
) {
  const results: T[] = [];
  const seen = new Set<string>();
  let cursor: string | null = null;
  do {
    const page = await fetchPage(cursor);
    results.push(...page.results);
    cursor = page.next;
    if (cursor && seen.has(cursor)) throw new CatalogError("transport_error");
    if (cursor) seen.add(cursor);
  } while (cursor);
  return results;
}

export async function listScheduleProviders(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
): Promise<{ providers: ScheduleProvider[]; locations: LocationRecord[] }> {
  const [providers, locations, services, assignments] = await Promise.all([
    readAll((cursor) =>
      listProviders(locale, workspace, { cursor, isActive: true }, signal),
    ),
    readAll((cursor) =>
      listLocations(locale, workspace, { cursor, isActive: true }, signal),
    ),
    readAll((cursor) =>
      listServices(locale, workspace, { cursor, isActive: true }, signal),
    ),
    readAll((cursor) =>
      listProviderAssignments(locale, workspace, { cursor }, signal),
    ),
  ]);
  const locationById = new Map(
    locations
      .filter((location) => location.is_active)
      .map((location) => [location.id, location]),
  );
  const serviceIds = new Set(
    services
      .filter((service) => service.is_active)
      .map((service) => service.id),
  );
  const providerLocations = new Map<string, Map<string, LocationRecord>>();
  for (const assignment of assignments) {
    const location = locationById.get(assignment.location_id);
    if (!location || !serviceIds.has(assignment.service_id)) continue;
    const assigned = providerLocations.get(assignment.provider_id) ?? new Map();
    assigned.set(location.id, location);
    providerLocations.set(assignment.provider_id, assigned);
  }
  const assignedProviders = providers.flatMap((provider) => {
    const assigned = providerLocations.get(provider.id);
    return provider.is_active && assigned
      ? [{ ...provider, locations: [...assigned.values()] }]
      : [];
  });
  return {
    providers: assignedProviders,
    locations: [...locationById.values()],
  };
}

export function validDayInterval(value: unknown): value is DayInterval {
  if (!value || typeof value !== "object") return false;
  const row = value as DayInterval;
  return (
    Number.isInteger(row.start_minute) &&
    row.start_minute >= 0 &&
    Number.isInteger(row.end_minute) &&
    row.end_minute <= 1440 &&
    row.start_minute < row.end_minute
  );
}

export function validWeeklyInterval(value: unknown): value is WeeklyInterval {
  if (!validDayInterval(value) || !("weekday" in value)) return false;
  const weekday = value.weekday;
  return (
    typeof weekday === "number" &&
    Number.isInteger(weekday) &&
    weekday >= 1 &&
    weekday <= 7
  );
}

export function validScheduleETag(
  etag: string | null,
  version: number,
): etag is string {
  return (
    Number.isSafeInteger(version) && version >= 0 && etag === `"v${version}"`
  );
}

export async function schedulePatchOptions(
  locale: Locale,
  etag: string,
  body: object,
): Promise<RequestInit> {
  return {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      "If-Match": etag,
      "X-CSRFToken": await csrfToken(locale),
    },
    body: JSON.stringify(body),
  };
}

export async function requestSchedule(
  locale: Locale,
  workspace: string,
  provider: string,
  location: string,
  signal: AbortSignal,
  edit?: { etag: string; hours: WeeklyInterval[] },
): Promise<ScheduleSnapshot> {
  const options = edit
    ? await schedulePatchOptions(locale, edit.etag, {
        weekly_hours: edit.hours,
      })
    : {};
  const { data, etag } = await requestCatalog(
    `/v1/schedules/${encodeURIComponent(provider)}/${encodeURIComponent(location)}`,
    locale,
    workspace,
    signal,
    options,
  );
  const schedule = data as Schedule;
  if (
    schedule?.provider_id !== provider ||
    schedule.location_id !== location ||
    typeof schedule.time_zone !== "string" ||
    !validScheduleETag(etag, schedule.version) ||
    !Array.isArray(schedule.weekly_hours) ||
    schedule.weekly_hours.length > 56 ||
    !schedule.weekly_hours.every(validWeeklyInterval)
  ) {
    throw new CatalogError("transport_error");
  }
  return { schedule, etag };
}

export type ScheduleFailure =
  "entitlement" | "stale" | "invalid" | "missing" | "limited" | "unavailable";

export function scheduleFailureFor(error: unknown): ScheduleFailure {
  if (
    (error instanceof CatalogError || error instanceof SessionError) &&
    (error.code === "authentication_required" ||
      error.code === "permission_denied")
  ) {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }
  if (error instanceof CatalogError) {
    switch (error.code) {
      case "precondition_failed":
        return "stale";
      case "entitlement_required":
        return "entitlement";
      case "validation_error":
        return "invalid";
      case "not_found":
        return "missing";
      case "rate_limited":
        return "limited";
    }
  }
  return "unavailable";
}
