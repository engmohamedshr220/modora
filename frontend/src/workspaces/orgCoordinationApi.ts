import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type WaitlistEntry = {
  id: string;
  customer_id: string;
  service_id: string;
  location_id: string;
  preferred_start: string;
  preferred_end: string;
  priority: "normal" | "urgent";
  status: "waiting" | "promoted" | "cancelled" | "expired";
  version: number;
};
export type RoomCoordination = {
  location_name: Record<string, string>;
  time_zone: string;
  rooms: {
    resource_id: string;
    code: string;
    name: Record<string, string>;
    appointments: {
      id: string;
      local_starts_at: string;
      local_ends_at: string;
    }[];
  }[];
  opaque_partner_busy_intervals: {
    occupied_start: string;
    occupied_end: string;
    reason: "unavailable";
  }[];
};
export class OrgCoordinationError extends Error {
  constructor(public code: string) {
    super(code);
  }
}

async function request<T>(
  locale: Locale,
  workspace: string,
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      "Accept-Language": locale,
      "Modora-Workspace": workspace,
      ...options.headers,
    },
  });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = data as { code?: string } | null;
    throw new OrgCoordinationError(error?.code ?? "transport_error");
  }
  return data as T;
}
async function mutation<T>(
  locale: Locale,
  workspace: string,
  path: string,
  body: object,
  key: string,
  etag?: string,
): Promise<T> {
  const csrf = await csrfToken(locale);
  return request<T>(locale, workspace, path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrf,
      "Idempotency-Key": key,
      ...(etag ? { "If-Match": etag } : {}),
    },
    body: JSON.stringify(body),
  });
}
export async function getRoomCoordination(
  locale: Locale,
  workspace: string,
  query: URLSearchParams,
): Promise<RoomCoordination> {
  const data = await request<RoomCoordination>(
    locale,
    workspace,
    `/v1/room_coordination?${query}`,
  );
  if (
    !data ||
    !data.location_name ||
    !Array.isArray(data.rooms) ||
    !Array.isArray(data.opaque_partner_busy_intervals) ||
    data.rooms.some(
      (room) => !room || !room.name || !Array.isArray(room.appointments),
    ) ||
    data.opaque_partner_busy_intervals.some(
      (interval) =>
        !interval ||
        Object.keys(interval).length !== 3 ||
        interval.reason !== "unavailable" ||
        typeof interval.occupied_start !== "string" ||
        typeof interval.occupied_end !== "string",
    )
  ) {
    throw new OrgCoordinationError("transport_error");
  }
  return data;
}
export async function listWaitlistEntries(
  locale: Locale,
  workspace: string,
  query = new URLSearchParams(),
  signal?: AbortSignal,
): Promise<{
  results: WaitlistEntry[];
  next: string | null;
  previous: string | null;
}> {
  const data = await request<{
    results: WaitlistEntry[];
    next: string | null;
    previous: string | null;
  }>(locale, workspace, `/v1/appointment_waitlist?${query}`, { signal });
  if (
    !data ||
    !Array.isArray(data.results) ||
    data.results.some(
      (entry) =>
        !entry ||
        typeof entry.id !== "string" ||
        typeof entry.version !== "number" ||
        !["waiting", "promoted", "cancelled", "expired"].includes(
          entry.status,
        ) ||
        !["normal", "urgent"].includes(entry.priority),
    ) ||
    (data.next !== null && typeof data.next !== "string") ||
    (data.previous !== null && typeof data.previous !== "string")
  ) {
    throw new OrgCoordinationError("transport_error");
  }
  return data;
}
export function createWaitlistEntry(
  locale: Locale,
  workspace: string,
  body: object,
  key: string,
): Promise<WaitlistEntry> {
  return mutation(locale, workspace, "/v1/appointment_waitlist", body, key);
}
export function transferAppointment(
  locale: Locale,
  workspace: string,
  id: string,
  body: object,
  key: string,
): Promise<unknown> {
  return mutation(
    locale,
    workspace,
    `/v1/appointments/${encodeURIComponent(id)}/transfer`,
    body,
    key,
  );
}
export function promoteWaitlistEntry(
  locale: Locale,
  workspace: string,
  entry: WaitlistEntry,
  body: object,
  key: string,
): Promise<{ entry: WaitlistEntry }> {
  return mutation(
    locale,
    workspace,
    `/v1/appointment_waitlist/${encodeURIComponent(entry.id)}/promote`,
    body,
    key,
    `"v${entry.version}"`,
  );
}
export function cancelWaitlistEntry(
  locale: Locale,
  workspace: string,
  entry: WaitlistEntry,
  key: string,
): Promise<WaitlistEntry> {
  return mutation(
    locale,
    workspace,
    `/v1/appointment_waitlist/${encodeURIComponent(entry.id)}/cancel`,
    {},
    key,
    `"v${entry.version}"`,
  );
}
