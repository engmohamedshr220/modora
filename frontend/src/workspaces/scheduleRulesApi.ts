import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog } from "./catalogApi";
import {
  schedulePatchOptions,
  validDayInterval,
  validScheduleETag,
  validWeeklyInterval,
  type DayInterval,
  type WeeklyInterval,
} from "./scheduleApi";

export type DateMode = "inherit" | "closed" | "custom";
type DateRule = {
  location_id: string;
  provider_id: string | null;
  local_date: string;
  time_zone: string;
  mode: DateMode;
  hours: DayInterval[];
  version: number;
  effective_hours: DayInterval[] | null;
};
export type DateRuleSnapshot = { rule: DateRule; etag: string };

export async function requestBreaks(
  locale: Locale,
  workspace: string,
  provider: string,
  location: string,
  signal: AbortSignal,
  edit?: { etag: string; hours: WeeklyInterval[] },
) {
  const options = edit
    ? await schedulePatchOptions(locale, edit.etag, {
        weekly_breaks: edit.hours,
      })
    : {};
  const { data, etag } = await requestCatalog(
    `/v1/schedules/${encodeURIComponent(provider)}/${encodeURIComponent(location)}/breaks`,
    locale,
    workspace,
    signal,
    options,
  );
  const snapshot = data as {
    provider_id: string;
    location_id: string;
    time_zone: string;
    version: number;
    weekly_breaks: WeeklyInterval[];
  };
  if (
    snapshot?.provider_id !== provider ||
    snapshot.location_id !== location ||
    typeof snapshot.time_zone !== "string" ||
    !validScheduleETag(etag, snapshot.version) ||
    !Array.isArray(snapshot.weekly_breaks) ||
    snapshot.weekly_breaks.length > 56 ||
    !snapshot.weekly_breaks.every(validWeeklyInterval)
  )
    throw new CatalogError("transport_error");
  return {
    etag,
    timeZone: snapshot.time_zone,
    hours: snapshot.weekly_breaks,
  };
}

export async function requestDateRule(
  locale: Locale,
  workspace: string,
  provider: string | null,
  location: string,
  date: string,
  signal: AbortSignal,
  edit?: { etag: string; mode: DateMode; hours: DayInterval[] },
): Promise<DateRuleSnapshot> {
  const query = provider
    ? `?${new URLSearchParams({ provider_id: provider })}`
    : "";
  const options = edit
    ? await schedulePatchOptions(locale, edit.etag, {
        mode: edit.mode,
        hours: edit.hours,
      })
    : {};
  const { data, etag } = await requestCatalog(
    `/v1/schedule_exceptions/${encodeURIComponent(location)}/${encodeURIComponent(date)}${query}`,
    locale,
    workspace,
    signal,
    options,
  );
  const rule = data as DateRule;
  if (
    rule?.location_id !== location ||
    rule.provider_id !== provider ||
    rule.local_date !== date ||
    typeof rule.time_zone !== "string" ||
    !validScheduleETag(etag, rule.version) ||
    !["inherit", "closed", "custom"].includes(rule.mode) ||
    !validDayList(rule.hours) ||
    (provider === null
      ? rule.effective_hours !== null
      : !validDayList(rule.effective_hours))
  )
    throw new CatalogError("transport_error");
  return { rule, etag };
}

function validDayList(value: unknown): value is DayInterval[] {
  return Array.isArray(value) && value.every(validDayInterval);
}
