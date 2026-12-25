import type { Locale } from "../i18n/messages";
import { CatalogError, requestCatalog } from "./catalogApi";
import { schedulePatchOptions, validScheduleETag } from "./scheduleApi";

export type PolicyValues = {
  buffer_before_minutes: number;
  buffer_after_minutes: number;
  public_booking_enabled: boolean;
  approval_required: boolean;
  approval_timeout_minutes: number | null;
  public_change_cutoff_minutes: number | null;
};

export type BufferValues = {
  buffer_before_minutes: number | null;
  buffer_after_minutes: number | null;
};

export type PolicySnapshot = PolicyValues & { version: number };
export type BufferSnapshot = BufferValues & {
  version: number;
  service_id: string;
  effective_buffer_before_minutes: number;
  effective_buffer_after_minutes: number;
};

export function minutesInRange(
  value: unknown,
  minimum: number,
  maximum: number,
): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= minimum &&
    value <= maximum
  );
}

type Edit<T> = { etag: string; body: T };

async function requestPolicy<T, Payload extends object>(
  url: string,
  parse: (value: unknown) => (T & { version: number }) | null,
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  edit?: Edit<Payload>,
) {
  const options = edit
    ? await schedulePatchOptions(locale, edit.etag, edit.body)
    : {};
  const { data, etag } = await requestCatalog(
    url,
    locale,
    workspace,
    signal,
    options,
  );
  const snapshot = parse(data);
  if (!snapshot || !validScheduleETag(etag, snapshot.version))
    throw new CatalogError("transport_error");
  return { snapshot, etag };
}

export function bookingPolicy(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  edit?: Edit<PolicyValues>,
) {
  return requestPolicy(
    "/v1/booking_policy",
    (value) => {
      const row = value as PolicySnapshot | null;
      if (
        !row ||
        !minutesInRange(row.buffer_before_minutes, 0, 1440) ||
        !minutesInRange(row.buffer_after_minutes, 0, 1440) ||
        typeof row.public_booking_enabled !== "boolean" ||
        typeof row.approval_required !== "boolean" ||
        !(
          row.approval_timeout_minutes === null ||
          minutesInRange(row.approval_timeout_minutes, 1, 10080)
        ) ||
        !(
          row.public_change_cutoff_minutes === null ||
          minutesInRange(row.public_change_cutoff_minutes, 0, 10080)
        )
      )
        return null;
      return row;
    },
    locale,
    workspace,
    signal,
    edit,
  );
}

export function serviceBuffers(
  locale: Locale,
  workspace: string,
  serviceId: string,
  signal: AbortSignal,
  edit?: Edit<BufferValues>,
) {
  return requestPolicy(
    `/v1/appointment_buffers/${encodeURIComponent(serviceId)}`,
    (value) => {
      const row = value as BufferSnapshot | null;
      if (
        !row ||
        row.service_id !== serviceId ||
        !minutesInRange(row.effective_buffer_before_minutes, 0, 1440) ||
        !minutesInRange(row.effective_buffer_after_minutes, 0, 1440)
      )
        return null;
      const inherited =
        row.buffer_before_minutes === null && row.buffer_after_minutes === null;
      return inherited ||
        (minutesInRange(row.buffer_before_minutes, 0, 1440) &&
          minutesInRange(row.buffer_after_minutes, 0, 1440))
        ? row
        : null;
    },
    locale,
    workspace,
    signal,
    edit,
  );
}
