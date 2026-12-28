import type { Locale } from "../i18n/messages";

export type LocalizedText = {
  en?: string;
  ar?: string;
};

export type CoordinatedDay = {
  local_date: string;
  effective_hours: Array<{ start: string; end: string }>;
  has_conflict: boolean;
};

export type CoordinatedAppointment = {
  id: string;
  service_id: string;
  status: string;
  starts_at: string;
  ends_at: string;
  occupied_start: string;
  occupied_end: string;
  local_starts_at: string;
  local_ends_at: string;
};

export type CoordinatedLocation = {
  location_id: string;
  location_name: LocalizedText;
  branch_id: string | null;
  department_id: string | null;
  time_zone: string;
  days: CoordinatedDay[];
  appointments: CoordinatedAppointment[];
};

export type OpaqueBusyInterval = {
  occupied_start: string;
  occupied_end: string;
  reason: "unavailable";
};

export type ScheduleCoordinationResponse = {
  provider_id: string;
  provider_display_name: LocalizedText;
  start_date: string;
  end_date: string;
  locations: CoordinatedLocation[];
  opaque_busy_intervals: OpaqueBusyInterval[];
};

const errorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "rate_limited",
  "service_unavailable",
] as const;

export type ScheduleCoordinationErrorCode =
  (typeof errorCodes)[number] | "transport_error";

export class ScheduleCoordinationError extends Error {
  constructor(
    public code: ScheduleCoordinationErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

export function coordinationLabel(name: LocalizedText, locale: Locale): string {
  const primary = name[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? name.en : name.ar)?.trim();
  return fallback || "";
}

export async function getScheduleCoordination(
  locale: Locale,
  workspaceId: string,
  params: {
    provider_id: string;
    start_date: string;
    end_date: string;
    location_id?: string;
  },
  signal?: AbortSignal,
): Promise<ScheduleCoordinationResponse> {
  const query = new URLSearchParams({
    provider_id: params.provider_id,
    start_date: params.start_date,
    end_date: params.end_date,
  });
  if (params.location_id) query.set("location_id", params.location_id);

  try {
    const response = await fetch(`/v1/schedule_coordination?${query}`, {
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        "Accept-Language": locale,
        "Modora-Workspace": workspaceId,
      },
    });
    const text = await response.text();
    const data = text ? (JSON.parse(text) as Record<string, unknown>) : null;
    if (!response.ok) {
      const code =
        errorCodes.find((candidate) => candidate === data?.code) ??
        "transport_error";
      throw new ScheduleCoordinationError(
        code,
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      provider_id:
        typeof data?.provider_id === "string"
          ? data.provider_id
          : params.provider_id,
      provider_display_name:
        data?.provider_display_name &&
        typeof data.provider_display_name === "object"
          ? (data.provider_display_name as LocalizedText)
          : {},
      start_date:
        typeof data?.start_date === "string"
          ? data.start_date
          : params.start_date,
      end_date:
        typeof data?.end_date === "string" ? data.end_date : params.end_date,
      locations: Array.isArray(data?.locations)
        ? (data.locations as CoordinatedLocation[])
        : [],
      opaque_busy_intervals: Array.isArray(data?.opaque_busy_intervals)
        ? (data.opaque_busy_intervals as OpaqueBusyInterval[])
        : [],
    };
  } catch (error) {
    if (
      error instanceof ScheduleCoordinationError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new ScheduleCoordinationError("transport_error");
  }
}
