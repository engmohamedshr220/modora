import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog, type LocalizedText } from "./catalogApi";

export type DailySummaryCounts = {
  total: number;
  requested: number;
  confirmed: number;
  checked_in: number;
  completed: number;
  no_show: number;
  cancelled: number;
  declined: number;
  expired: number;
};

export type DailyNextActionKind =
  | "confirm_pending"
  | "check_in_due"
  | "complete_checked_in"
  | "mark_no_show"
  | "publish_profile"
  | "add_availability";

export type DailyNextAction = {
  kind: DailyNextActionKind;
  count: number;
  priority: number;
};

export type DailySummaryAppointment = {
  id: string;
  service_id: string;
  service_name: LocalizedText;
  provider_id: string;
  provider_name: LocalizedText;
  location_id: string;
  location_name: LocalizedText;
  customer_id: string | null;
  customer_name: string | null;
  starts_at: string;
  ends_at: string;
  local_starts_at: string;
  local_ends_at: string;
  time_zone: string;
  status: string;
  source: string;
  version: number;
};

export type DailySummaryResponse = {
  date: string;
  time_zone: string;
  range_start_utc: string;
  range_end_utc: string;
  counts: DailySummaryCounts;
  next_actions: DailyNextAction[];
  appointments: DailySummaryAppointment[];
  truncated: boolean;
};

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function isSummaryAppointment(
  value: unknown,
): value is DailySummaryAppointment {
  if (!value || typeof value !== "object") return false;
  const item = value as DailySummaryAppointment;
  return (
    uuid.test(item.id) &&
    uuid.test(item.service_id) &&
    uuid.test(item.provider_id) &&
    uuid.test(item.location_id) &&
    typeof item.status === "string" &&
    typeof item.local_starts_at === "string"
  );
}

export async function getDailySummary(
  locale: Locale,
  workspaceId: string,
  date: string,
  signal: AbortSignal,
): Promise<DailySummaryResponse> {
  const params = new URLSearchParams({ date });
  const { data } = await requestCatalog(
    `/v1/appointments/daily_summary?${params.toString()}`,
    locale,
    workspaceId,
    signal,
  );
  const body = data as Partial<DailySummaryResponse> | null;
  if (
    !body ||
    typeof body.date !== "string" ||
    !body.counts ||
    !Array.isArray(body.next_actions) ||
    !Array.isArray(body.appointments) ||
    !body.appointments.every(isSummaryAppointment)
  ) {
    throw new CatalogError("transport_error");
  }
  return body as DailySummaryResponse;
}
